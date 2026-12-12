"""Asetukset ympäristömuuttujista (ei salaisuuksia lähdekoodissa, CLAUDE.md §22)."""
from __future__ import annotations

from functools import lru_cache
from typing import Literal, Optional

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_JWT_SECRET = "dev-only-insecure-secret-change-me-0000"
DEV_DATABASE_URL = "postgresql+psycopg://postgres@localhost:5432/lappilog"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore", case_sensitive=True)

    APP_ENV: Literal["dev", "test", "staging", "production"] = "dev"
    DATABASE_URL: str = ""
    JWT_SECRET: str = ""
    JWT_TTL_MINUTES: int = 12 * 60
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = ""
    CORS_ORIGINS: str = ""                     # pilkuin eroteltu lista
    MATERIALS_TIME_LIMIT_S: float = 2.0        # CP-SAT:n deterministinen aikaraja (s); FFD-varaus aina
    API_DOCS: Optional[bool] = None            # /api/docs + /api/openapi.json; oletus: pois tuotannossa (SEC-014)

    # Kovennus (docs/SECURITY.md "Sovellustason rajat"). Rajoittimet ovat prosessikohtaisia (muistissa).
    MAX_BODY_BYTES: int = 1_048_576            # pyynnön rungon enimmäiskoko (SEC-006) → 413
    LOGIN_MAX_FAILURES: int = 5                # epäonnistumisia per sähköposti ikkunassa → tilapäinen lukitus (SEC-004)
    LOGIN_IP_MAX_FAILURES: int = 50            # epäonnistumisia per IP ikkunassa → 429
    LOGIN_WINDOW_S: int = 900
    LOGIN_LOCKOUT_S: int = 900
    AI_DAILY_MESSAGES_PER_ORG: int = 200       # AI-chat-viestit per organisaatio per UTC-vuorokausi (SEC-008), 0 = ei rajaa
    AI_MESSAGES_PER_MINUTE_PER_USER: int = 10  # AI-chat per käyttäjä per minuutti (SEC-008), 0 = ei rajaa
    HEAVY_COMPUTE_CONCURRENCY: int = 2         # samanaikaiset raskaat laskennat (katkaisu, PDF) per prosessi (SEC-007)
    HEAVY_COMPUTE_WAIT_S: float = 20.0         # odotus vapaaseen laskentapaikkaan, sitten 503 BUSY

    @model_validator(mode="after")
    def _defaults(self):
        dev = self.APP_ENV in ("dev", "test")
        if not self.DATABASE_URL:
            if not dev:
                raise ValueError("DATABASE_URL puuttuu")
            self.DATABASE_URL = DEV_DATABASE_URL
        if not self.JWT_SECRET:
            if not dev:
                raise ValueError("JWT_SECRET puuttuu")
            self.JWT_SECRET = DEV_JWT_SECRET
        elif not dev and (len(self.JWT_SECRET) < 32 or self.JWT_SECRET == DEV_JWT_SECRET):
            raise ValueError("JWT_SECRET on liian lyhyt tai kehitysarvo")
        if not self.CORS_ORIGINS and dev:
            self.CORS_ORIGINS = "http://localhost:3000,http://127.0.0.1:3000"
        return self

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def is_dev(self) -> bool:
        return self.APP_ENV in ("dev", "test")

    @property
    def docs_enabled(self) -> bool:
        return self.API_DOCS if self.API_DOCS is not None else self.APP_ENV != "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
