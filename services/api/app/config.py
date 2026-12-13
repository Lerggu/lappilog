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

    # Vaihe 3 (portaali, kutsut, tarjouspyynnöt). Rajoittimet ovat prosessikohtaisia (muistissa).
    PUBLIC_BASE_URL: str = "http://localhost:3000"   # kutsulinkin juuri (linkin toimittaa valmistaja itse)
    INVITATIONS_PER_HOUR_PER_ORG: int = 30           # kutsut per organisaatio per tunti, 0 = ei rajaa
    QUOTE_REQUESTS_PER_HOUR_PER_USER: int = 10       # tarjouspyynnöt per käyttäjä per tunti, 0 = ei rajaa
    INVITE_ACCEPT_MAX_FAILURES_PER_IP: int = 20      # virheelliset kutsutokenit per IP / 15 min → 429
    COMMENTS_PER_MINUTE_PER_USER: int = 20           # kommentit per käyttäjä per minuutti (BUG-027), 0 = ei rajaa
    COMMENTS_PER_MINUTE_PER_THREAD: int = 60         # kommentit per asiakasorganisaation ketju per minuutti, 0 = ei rajaa
    MAX_CUSTOMER_COMMENTS_PER_THREAD: int = 200      # asiakkaan kommentit / ketju (henkilökunnan kiintiö erillinen)
    # SEC-036: luotettujen proxy-hyppyjen määrä X-Forwarded-For-ketjun lopussa (Azure Container Apps -ingress = 1).
    # 0 = ei luoteta otsakkeeseen lainkaan (käytetään suoran yhteyden osoitetta).
    TRUSTED_PROXY_HOPS: int = 1

    # Vaihe 4 (kuormasuunnittelun oletusrajat; ESIMERKKIARVOJA – omistaja/logistiikka vahvistaa, ks. OPEN_QUESTIONS.md).
    # Pyyntö voi aina antaa omat rajat; vastaus kertoo `limits_source`: "request" | "default_example".
    LOAD_MAX_LENGTH_MM: float = 13600.0
    LOAD_MAX_WEIGHT_KG: float = 24000.0
    LOAD_MAX_VOLUME_M3: float = 80.0

    # Vaihe 4 QA-korjaukset: DoS-rajat (BUG-040, SEC-040, SEC-041). Kaikki konfiguroitavia ympäristömuuttujilla.
    INVENTORY_MAX_QTY_PER_RECEIPT: int = 10_000      # yksittäisen vastaanoton määrä (kpl)
    INVENTORY_MAX_PIECES_PER_ORG: int = 100_000      # varastossa olevien pätkien kokonaismäärä / organisaatio
    INVENTORY_MAX_ITEMS_PER_ORG: int = 5_000         # varastoerärivien määrä / organisaatio
    INVENTORY_PLAN_MAX_PIECES: int = 2_000           # katkaisulaskennassa huomioitavat varastopätkät / profiiliryhmä
    LABELS_PDF_MAX_PER_REQUEST: int = 2_000          # labels.pdf: tarroja / pyyntö (sivutus offset/limit)
    MAX_INSPECTIONS_PER_JOB: int = 5_000             # tarkastusrivit / työ
    MAX_DEVIATIONS_PER_JOB: int = 500                # poikkeamarivit / työ

    # Vaihe 5 (julkiset rajapinnat, upotettu suunnittelija). Rajoittimet ovat prosessikohtaisia (muistissa), kiintiöt kannasta.
    PUBLIC_REQUESTS_PER_MINUTE_PER_IP: int = 120      # julkiset GET-reitit (brändäys, hakemisto) per IP, 0 = ei rajaa
    EMBED_SESSION_TTL_MINUTES: int = 240              # anonyymin luonnossession voimassaolo
    EMBED_SESSIONS_PER_HOUR_PER_IP: int = 10          # uudet sessiot per IP per tunti, 0 = ei rajaa
    EMBED_SESSIONS_PER_DAY_PER_ORG: int = 500         # uudet sessiot per organisaatio / UTC-vuorokausi (kannasta), 0 = ei rajaa
    EMBED_TOOL_CALLS_PER_SESSION: int = 300           # työkalukutsut / sessio, 0 = ei rajaa
    EMBED_TOOL_CALLS_PER_MINUTE_PER_SESSION: int = 60
    EMBED_LEADS_PER_HOUR_PER_IP: int = 5              # liidit (tarjouspyynnöt) per IP per tunti
    EMBED_MAX_LEADS_PER_DAY_PER_ORG: int = 200        # liidit per organisaatio / vuorokausi, 0 = ei rajaa
    LOGO_MAX_BYTES: int = 200_000                     # ladatun logon enimmäiskoko (purettuna)
    PUBLIC_LIST_MAX_LIMIT: int = 100                  # valmistajahakemiston sivukoko enintään

    # Vaihe 5 QA-korjaukset (docs/QA_PHASE5.md): kaikki rajat konfiguroitavia ympäristömuuttujilla, 0 = ei rajaa.
    # BUG-053: upotusreitit (tila, työkalut, työkalukutsu) eivät kuluta julkista sivulatausrajaa vaan omaa ämpäriään.
    EMBED_API_REQUESTS_PER_MINUTE_PER_IP: int = 600   # upotussession reitit (token vaaditaan) per IP per minuutti
    EMBED_SESSIONS_PER_DAY_PER_IP_PER_ORG: int = 30   # SEC-046: yksi IP (IPv6 /64) voi käyttää enintään tämän verran org:n päiväkiintiöstä
    EMBED_SESSIONS_PER_DAY_PER_ORIGIN: int = 250      # SEC-046: yksi upottava origin (kannasta) enintään tämän verran org:n päiväkiintiöstä
    EMBED_LEADS_PER_DAY_PER_IP: int = 10              # SEC-046: liidit per IP per vuorokausi
    EMBED_LEADS_PER_DAY_PER_ORIGIN: int = 100         # SEC-046: liidit per upottava origin / UTC-vuorokausi (kannasta)
    # SEC-045: jaettu salaisuus Next-proxyn sisäiselle frame-ancestors-haulle (otsake X-Internal-Token). Tyhjä = ei
    # allowlist-reittiä (kaikki kutsut kuluttavat normaalia IP-rajaa). Arvo vain ympäristöstä / Key Vaultista.
    INTERNAL_API_TOKEN: str = ""
    # SEC-043: vapautuneen slugin karenssi (vrk); slugin vaihtanut organisaatio saa sen takaisin karenssin aikana.
    SLUG_QUARANTINE_DAYS: int = 90
    # SEC-049: liidin henkilötietojen säilytysaika (kk) → anonymisointi siivousajossa; 0 = ei automaattista. ESIMERKKIARVO,
    # omistaja vahvistaa (OPEN_QUESTIONS.md OQ-I-005).
    LEAD_RETENTION_MONTHS: int = 24
    # SEC-049: suola/avain ip_hashille (HMAC-SHA256). Vain ympäristöstä / Key Vaultista, ei repoon. Tyhjä: ei-tuotannossa
    # kiinteä kehityssuola, tuotannossa ip_hash jätetään tallentamatta (null).
    EMBED_IP_HASH_SALT: str = ""
    # SEC-042: DNS TXT -vahvistuksen nimi- ja arvoetuliite.
    DOMAIN_VERIFY_PREFIX: str = "_lappilog-verify"

    # Kuluttajakonfiguraattori (docs/CONFIGURATOR.md). Kiintiöt kannasta (kind = configurator), 0 = ei rajaa.
    CONFIGURATOR_DEFAULT_SLUG: str = ""               # pääsivun (/rakenna) valmistaja; tyhjä: ei-tuotannossa bootstrap-organisaatio
    CONFIGURATOR_SESSIONS_PER_DAY_PER_ORG: int = 3000   # uudet konfiguraattorisessiot / org / UTC-vuorokausi
    CONFIGURATOR_SESSIONS_PER_DAY_PER_ORIGIN: int = 3000
    CONFIGURATOR_SHARE_TTL_DAYS: int = 180            # jaetun linkin voimassaolo
    CONFIGURATOR_SHARES_PER_SESSION: int = 10         # jaettuja linkkejä / sessio
    CONFIGURATOR_SHARES_PER_HOUR_PER_IP: int = 20     # jaetut linkit per IP per tunti
    CONFIGURATOR_SHARES_PER_DAY_PER_ORG: int = 2000   # jaetut linkit / org / UTC-vuorokausi (kannasta)
    CONFIGURATOR_DELTA_MAX_CANDIDATES: int = 40       # hintavaikutuslaskennan ehdokkaiden enimmäismäärä / pyyntö
    CONFIGURATOR_CUTTING_TIME_LIMIT_S: float = 0.1    # katkaisuoptimoinnin deterministinen aikaraja hinta-arviossa (nopeus; tarjouksessa MATERIALS_TIME_LIMIT_S)
    CONFIGURATOR_PREWARM: bool = False                # laske pohjamallien lähtöhinnat käynnistyksessä taustasäikeessä
    # Staging-demo: kirjautuminen ilman salasanaa (omistajan päätös 2026-12-13). Kielletty tuotannossa (validaattori).
    DEMO_AUTOLOGIN: bool = False
    DEMO_AUTOLOGIN_EMAIL: str = ""
    DEMO_LOGINS_PER_HOUR_PER_IP: int = 30            # SEC-050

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
        if self.DEMO_AUTOLOGIN and self.APP_ENV == "production":
            raise ValueError("DEMO_AUTOLOGIN on kielletty tuotannossa")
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
