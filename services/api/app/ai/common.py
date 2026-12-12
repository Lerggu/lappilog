"""Yhteiset apurit: argumenttien validointi, työkalutulosten normalisointi ja tiivistys, historia."""
from __future__ import annotations

import json
from typing import Any

import jsonschema

LOCKED_FIELD = "LOCKED_FIELD"


def clip(text: Any, limit: int) -> str:
    s = "" if text is None else str(text)
    s = s.replace("\x00", "").strip()
    return s if len(s) <= limit else s[: limit - 1] + "…"


def tool_index(tools: list[dict]) -> dict[str, dict]:
    return {t["name"]: t for t in tools or [] if isinstance(t, dict) and t.get("name")}


def validate_args(schema: dict | None, args: dict) -> list[str]:
    """JSON Schema -validointi. Palauttaa virheviestit (tyhjä = ok)."""
    if not isinstance(args, dict):
        return ["argumenttien pitää olla JSON-objekti"]
    if not schema:
        return []
    try:
        cls = jsonschema.validators.validator_for(schema)
        cls.check_schema(schema)
    except jsonschema.SchemaError:
        return []  # rekisterin skeema rikki → palvelin validoi joka tapauksessa
    errs = sorted(cls(schema).iter_errors(args), key=lambda e: list(e.path))
    out = []
    for e in errs[:5]:
        where = ".".join(str(p) for p in e.path) or "(juuri)"
        out.append(f"{where}: {e.message}")
    return out


def schema_props(schema: dict | None) -> dict:
    p = (schema or {}).get("properties")
    return p if isinstance(p, dict) else {}


def normalize_result(raw: Any) -> dict:
    r = raw if isinstance(raw, dict) else {}
    err = r.get("error")
    if err is not None and not isinstance(err, dict):
        err = {"code": "ERROR", "message": str(err)}
    return {
        "ok": bool(r.get("ok")) and err is None,
        "summary": str(r.get("summary") or ""),
        "issues": [i for i in (r.get("issues") or []) if isinstance(i, dict)],
        "error": err,
        "data": r.get("data") if isinstance(r.get("data"), dict) else None,
    }


def error_result(code: str, message: str) -> dict:
    return {"ok": False, "summary": "", "issues": [], "error": {"code": code, "message": message}, "data": None}


def is_locked(result: dict) -> bool:
    return bool(result.get("error")) and result["error"].get("code") == LOCKED_FIELD


def issue_counts(issues: list[dict]) -> dict[str, int]:
    c: dict[str, int] = {}
    for i in issues:
        sev = str(i.get("severity", "info"))
        c[sev] = c.get(sev, 0) + 1
    return c


def summarize_result(result: dict) -> str:
    """Lyhyt suomenkielinen tiivistelmä käyttöliittymälle ja historiaan."""
    if result.get("error"):
        e = result["error"]
        return f"Virhe {e.get('code', 'ERROR')}: {e.get('message', '')}".strip()
    s = result.get("summary") or "Tehty."
    c = issue_counts(result.get("issues") or [])
    parts = []
    if c.get("error"):
        parts.append(f"{c['error']} virhettä")
    if c.get("blocks_production"):
        parts.append(f"{c['blocks_production']} tuotannon estävää huomiota")
    if c.get("warning"):
        parts.append(f"{c['warning']} varoitusta")
    return f"{s} ({', '.join(parts)})" if parts else s


def compact_result_json(result: dict, max_issues: int = 20, max_data_chars: int = 4000) -> str:
    """Työkalun tulos mallille. Rajataan koko, jotta konteksti ei kasva hallitsemattomasti."""
    issues = [
        {k: i.get(k) for k in ("code", "severity", "message", "entity_id") if i.get(k) is not None}
        for i in (result.get("issues") or [])[:max_issues]
    ]
    out: dict[str, Any] = {"ok": result["ok"], "summary": result.get("summary", ""), "issues": issues}
    if len(result.get("issues") or []) > max_issues:
        out["issues_truncated"] = len(result["issues"]) - max_issues
    if result.get("error"):
        out["error"] = result["error"]
    if result.get("data") is not None:
        d = json.dumps(result["data"], ensure_ascii=False, default=str)
        out["data"] = result["data"] if len(d) <= max_data_chars else {"truncated": True, "preview": d[:max_data_chars]}
    return json.dumps(out, ensure_ascii=False, default=str)


# ---------------------------------------------------------------- historia

def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for b in content:
            if isinstance(b, dict) and b.get("type") == "text":
                parts.append(str(b.get("text", "")))
            elif isinstance(b, str):
                parts.append(b)
        return "\n".join(p for p in parts if p)
    return ""


def tool_note(tool_calls: list[dict]) -> str:
    if not tool_calls:
        return ""
    items = [f"{c.get('name')}({'ok' if c.get('ok') else 'virhe'})" for c in tool_calls[:12]]
    return "[Tällä vuorolla kutsutut työkalut: " + ", ".join(items) + "]"


def sanitize_history(history: list[dict] | None, max_messages: int, max_chars: int, msg_chars: int,
                     with_tool_notes: bool = True) -> list[dict]:
    """Muuntaa historian pelkiksi tekstiviesteiksi (user/assistant vuorotellen) ja rajaa sen.

    Aiempien vuorojen työkalu- ja ajatteluviestejä ei toisteta mallille: kunkin vuoron oma
    työkalusilmukka on erillinen ja lisää vain viestien loppuun (append-only).
    """
    cleaned: list[dict] = []
    for m in history or []:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
            continue
        text = clip(_content_text(m.get("content")), msg_chars)
        if with_tool_notes and m.get("role") == "assistant" and m.get("tool_calls"):
            text = (text + "\n" + tool_note(m["tool_calls"])).strip()
        if not text:
            continue
        if cleaned and cleaned[-1]["role"] == m["role"]:
            cleaned[-1]["content"] = clip(cleaned[-1]["content"] + "\n\n" + text, msg_chars)
        else:
            cleaned.append({"role": m["role"], "content": text})
    # uusimmat ensin, kunnes viesti- tai merkkiraja täyttyy
    out: list[dict] = []
    total = 0
    for m in reversed(cleaned):
        if len(out) >= max_messages or total + len(m["content"]) > max_chars:
            break
        out.append(m)
        total += len(m["content"])
    out.reverse()
    while out and out[0]["role"] != "user":
        out.pop(0)
    # seuraava viesti on aina uusi käyttäjäviesti → historia ei saa päättyä käyttäjään
    if out and out[-1]["role"] == "user":
        out.pop()
    return out


def stored_history(history: list[dict] | None, message: str, reply: str, tool_calls: list[dict],
                   max_messages: int, max_chars: int, msg_chars: int) -> list[dict]:
    """Palvelimelle tallennettava historia (`messages`): pelkkää tekstiä + työkalukutsujen nimet."""
    prior = []
    for m in history or []:
        if isinstance(m, dict) and m.get("role") in ("user", "assistant"):
            e = {"role": m["role"], "content": clip(_content_text(m.get("content")), msg_chars)}
            if m["role"] == "assistant" and m.get("tool_calls"):
                e["tool_calls"] = [{"name": c.get("name"), "ok": bool(c.get("ok"))} for c in m["tool_calls"]][:12]
            prior.append(e)
    prior = prior[-max(0, max_messages * 2):]
    prior.append({"role": "user", "content": clip(message, msg_chars)})
    a = {"role": "assistant", "content": reply}
    if tool_calls:
        a["tool_calls"] = [{"name": c["name"], "ok": c["ok"]} for c in tool_calls]
    prior.append(a)
    return prior
