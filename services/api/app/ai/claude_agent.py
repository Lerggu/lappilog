"""Claude API -agenttisilmukka (Messages API + tool use, virallinen `anthropic`-SDK).

- Järjestelmäkehote ja työkalut ovat vakioita ja välimuistissa (cache_control).
- Silmukka lisää viestejä vain loppuun (append-only), joten vuoron sisäiset ajattelulohkot
  pysyvät kelvollisina. Aiemmat vuorot annetaan pelkkänä tekstinä (common.sanitize_history).
- Jokainen työkalukutsu tarkistetaan politiikkaa (policy.py) ja JSON Schemaa vasten ennen
  kuin se annetaan executorille. Virheet palautetaan mallille tool_result-lohkona is_error=True.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from . import policy
from .common import (compact_result_json, error_result, is_locked, normalize_result, sanitize_history,
                     stored_history, summarize_result, tool_index, validate_args)
from .config import FALLBACK_BETA, AISettings
from .prompts import SYSTEM_PROMPT, language_block, render_user_turn

log = logging.getLogger("app.ai.claude")

ROUND_LIMIT_NOTE = ("Työkalukierrosten enimmäismäärä tälle vuorolle on käytetty. Älä kutsu enää työkaluja; "
                    "kokoa vastaus käyttäjälle tähänastisten tulosten perusteella ja kerro, mitä jäi tekemättä.")


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _text_of(content: list) -> str:
    return "\n".join(str(_get(b, "text", "")) for b in content or [] if _get(b, "type") == "text").strip()


def _create(client: Any, cfg: AISettings, **kw: Any) -> Any:
    kw.update(model=cfg.model, max_tokens=cfg.max_tokens, output_config={"effort": cfg.effort},
              cache_control={"type": "ephemeral"})
    if cfg.fallbacks:
        # Palvelinpuolen varamalli, jos malli kieltäytyy (stop_reason "refusal").
        return client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **kw)
    return client.messages.create(**kw)


def _error_reply(exc: Exception) -> tuple[str, str]:
    import anthropic

    if isinstance(exc, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
        return "AI_AUTH", "AI-palvelun tunnistautuminen epäonnistui. Ylläpidon pitää tarkistaa API-avain."
    if isinstance(exc, anthropic.RateLimitError):
        return "AI_RATE_LIMIT", "AI-palvelu on juuri nyt kuormittunut. Yritä hetken päästä uudelleen."
    if isinstance(exc, anthropic.BadRequestError):
        return "AI_BAD_REQUEST", "AI-pyyntö hylättiin. Yritä muotoilla viesti uudelleen tai lyhyemmin."
    if isinstance(exc, anthropic.APIStatusError):
        return "AI_API_ERROR", "AI-palvelussa tapahtui virhe. Yritä hetken päästä uudelleen."
    if isinstance(exc, anthropic.APIConnectionError):
        return "AI_CONNECTION", "AI-palveluun ei saatu yhteyttä. Yritä hetken päästä uudelleen."
    return "AI_ERROR", "AI-palvelussa tapahtui odottamaton virhe."


def run_claude(message: str, history: list[dict], context: dict, executor: Any, cfg: AISettings) -> dict:
    import anthropic

    client = cfg.client if cfg.client is not None else anthropic.Anthropic()  # avain: ANTHROPIC_API_KEY
    api_tools = policy.filter_tools(executor.list_tools(), cfg.channel)
    tools_by_name = tool_index(api_tools)
    system = [{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}},
              {"type": "text", "text": language_block(cfg.lang, cfg.country), "cache_control": {"type": "ephemeral"}}]

    prior = sanitize_history(history, cfg.history_max_messages, cfg.history_max_chars, cfg.message_max_chars)
    messages: list[dict] = prior + [{"role": "user", "content": render_user_turn(message, context)}]

    tool_calls: list[dict] = []
    pending: list[dict] = []
    rounds = 0
    reply = ""
    error: dict | None = None
    usage_total = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0,
                   "cache_creation_input_tokens": 0}
    tools_off = False

    while True:
        kw: dict[str, Any] = {"system": system, "messages": messages}
        if api_tools:
            kw["tools"] = api_tools
            if tools_off:
                kw["tool_choice"] = {"type": "none"}
        try:
            resp = _create(client, cfg, **kw)
        except Exception as exc:  # noqa: BLE001 – muunnetaan käyttäjälle ymmärrettäväksi
            code, text = _error_reply(exc)
            log.warning("Claude-kutsu epäonnistui: %s (%s)", code, type(exc).__name__)
            error = {"code": code, "message": text}
            reply = text
            break

        u = _get(resp, "usage")
        for k in usage_total:
            usage_total[k] += int(_get(u, k, 0) or 0)

        content = list(_get(resp, "content", []) or [])
        stop = _get(resp, "stop_reason")
        messages.append({"role": "assistant", "content": content})

        if stop == "refusal":
            reply = ("En voi auttaa tämän pyynnön kanssa. Voin auttaa rakennuksen suunnittelussa, "
                     "materiaaleissa ja kustannuksissa.")
            break
        if stop == "pause_turn":
            rounds += 1
            if rounds >= cfg.max_tool_rounds:
                tools_off = True
            continue

        uses = [b for b in content if _get(b, "type") == "tool_use"]
        if stop != "tool_use" or not uses or tools_off:
            reply = _text_of(content)
            if stop == "max_tokens":
                reply = (reply + "\n\n(Vastaus katkesi pituusrajaan.)").strip()
            break

        rounds += 1
        results = []
        for b in uses:
            name = str(_get(b, "name"))
            args = _get(b, "input") or {}
            if not isinstance(args, dict):
                try:
                    args = json.loads(args)
                except (TypeError, ValueError):
                    args = {}
            res = _execute(name, args, executor, tools_by_name, cfg)
            summary = summarize_result(res)
            tool_calls.append({"name": name, "args": args, "ok": res["ok"], "result_summary": summary})
            payload = compact_result_json(res)
            if is_locked(res):
                pending.append({"name": name, "args": args, "reason": res["error"].get("message", "")})
                payload = json.dumps({**json.loads(payload), "instruction":
                                      "Lukittu ominaisuus. Älä yritä uudelleen. Kysy käyttäjältä hyväksyntä."},
                                     ensure_ascii=False)
            block = {"type": "tool_result", "tool_use_id": _get(b, "id"), "content": payload}
            if not res["ok"]:
                block["is_error"] = True
            results.append(block)
            log.info("AI-työkalukutsu %s ok=%s", name, res["ok"])

        if rounds >= cfg.max_tool_rounds:
            tools_off = True
            results.append({"type": "text", "text": ROUND_LIMIT_NOTE})
        messages.append({"role": "user", "content": results})

    if not reply:
        reply = "\n".join(f"- {c['name']}: {c['result_summary']}" for c in tool_calls) or "Valmis."
    log.info("AI-vuoro valmis: malli=%s kierroksia=%d työkaluja=%d tokenit=%s",
             cfg.model, rounds, len(tool_calls), usage_total)
    out = {
        "reply": reply,
        "tool_calls": tool_calls,
        "messages": stored_history(history, message, reply, tool_calls, cfg.history_max_messages,
                                   cfg.history_max_chars, cfg.message_max_chars),
        "mode": "claude",
        "pending_approvals": pending,
        "usage": usage_total,
    }
    if error:
        out["error"] = error
    return out


def _execute(name: str, args: dict, executor: Any, tools_by_name: dict, cfg: AISettings) -> dict:
    blocked = policy.check_call(name, args, cfg.channel)
    if blocked:
        return error_result(blocked["code"], blocked["message"])
    tool = tools_by_name.get(name)
    if tool is None:
        return error_result("UNKNOWN_TOOL", f"Työkalua {name} ei ole.")
    errs = validate_args(tool.get("input_schema"), args)
    if errs:
        return error_result("INVALID_ARGS", "Virheelliset argumentit: " + "; ".join(errs))
    try:
        return normalize_result(executor.call(name, args))
    except Exception as exc:  # noqa: BLE001
        log.exception("Työkalu %s kaatui", name)
        return error_result("TOOL_FAILED", f"Työkalun suoritus epäonnistui ({type(exc).__name__}).")
