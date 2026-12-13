"""AI-asetukset. Arvot ympäristömuuttujista; `settings`-sanakirja ohittaa ne (testit, palvelin).

API-avainta ei koskaan lueta tästä moduulista lokiin eikä tallenneta: anthropic-SDK lukee
ANTHROPIC_API_KEY-muuttujan itse.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

DEFAULT_MODEL = "claude-sonnet-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "on", "kyllä")


@dataclass
class AISettings:
    mode: str = "auto"                 # auto | claude | simulator
    model: str = DEFAULT_MODEL
    max_tokens: int = 16000            # vastauskohtainen katto (ei-striimattu pyyntö)
    max_tool_rounds: int = 8           # työkalukierrosten enimmäismäärä yhdessä chat-vuorossa
    effort: str = "medium"             # output_config.effort
    fallbacks: bool = True             # palvelinpuolen varamalli kieltäytymistilanteessa
    channel: str = "customer"          # customer | internal (ks. policy.py); palvelin päättää roolista (services/chat.py),
    #                                    ei ympäristömuuttujaa eikä viestiä (SEC-005)
    lang: str = "fi"                   # vaihe 5: käyttäjän kieli (fi/sv/en/de); palvelin asettaa (services/chat.py)
    country: Any = None                # vaihe 5: {"code","name","currency"} projektin sijaintimaasta (ei rakennusmääräyksiä)
    history_max_messages: int = 20
    history_max_chars: int = 24000
    message_max_chars: int = 4000
    client: Any = field(default=None, repr=False)   # testeille: valmis anthropic-asiakas tai mock

    @property
    def use_claude(self) -> bool:
        if self.mode == "simulator":
            return False
        if self.mode == "claude":
            return True
        return self.client is not None or bool(os.environ.get("ANTHROPIC_API_KEY"))


def load_settings(overrides: dict | None = None) -> AISettings:
    s = AISettings(
        mode=os.environ.get("AI_MODE", "auto").strip().lower() or "auto",
        model=os.environ.get("ANTHROPIC_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL,
        max_tokens=_env_int("AI_MAX_TOKENS", 16000),
        max_tool_rounds=_env_int("AI_MAX_TOOL_ROUNDS", 8),
        effort=os.environ.get("AI_EFFORT", "medium").strip() or "medium",
        fallbacks=_env_bool("AI_FALLBACKS", True),
    )
    for k, v in (overrides or {}).items():
        if hasattr(s, k) and v is not None:
            setattr(s, k, v)
    s.max_tool_rounds = max(1, min(int(s.max_tool_rounds), 20))
    return s
