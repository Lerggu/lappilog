"""Upotettava suunnittelija (vaihe 5): anonyymi luonnossessio, rajatut työkalut ja liidit (docs/PHASE5.md).

Oikeudet: sessio-token (vain SHA-256-tiiviste kannassa) antaa pääsyn VAIN omaan luonnosprojektiinsa; ei muuta
organisaation dataa, ei tarjouksia, hintoja eikä kustannuksia (D-011). Työkalut = suunnittelutyökalut ilman
create_project/set_lock/laskenta/tarjous/tuotanto. Kaikki rajat palvelimella: sessiokohtainen kutsumäärä ja minuuttiraja,
IP-kohtainen sessiorajoitus, organisaatiokohtainen päiväkiintiö, sessio vanhenee, liidin jälkeen lukittu.
"""
from __future__ import annotations

import copy
import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from logengine.ops import TOOLS, ToolError
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from ..ai import policy
from ..auth import Ctx
from ..config import get_settings
from ..db.models import (EmbedLead, EmbedSession, MarketplaceReferral, Organization, Project, User)
from ..errors import ApiError
from ..ratelimit import too_many
from . import projects as svc
from .audit import audit

TOKEN_PREFIX = "es_"
# Sallitut työkalut: suunnittelu + luku/validointi. EI: create_project, set_lock, laskenta (materiaalit/kustannukset/
# katkaisu), tarjous, hankinta, tuotanto, vienti.
# Kantavista rakenteista vain kattorakenteen järjestelmän valinta (set_roof_structure, argumentti system); ei vapaita
# pilareita/palkkeja (policy.STRUCTURE_MEMBER_TOOLS).
# Tontin sijoittelu (schema 1.5) ei kuulu upotukseen tässä vaiheessa (policy.SITE_TOOLS).
EMBED_TOOLS = (policy.DESIGN_TOOLS - {"create_project"} - policy.STRUCTURE_MEMBER_TOOLS - policy.SITE_TOOLS) | {
    "validate_design", "regenerate_geometry", "list_components", "list_templates"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


DEV_IP_SALT = "dev-only-embed-ip-salt"


def hash_ip(ip: str) -> Optional[str]:
    """SEC-049: IP vain suolattuna HMAC-tiivisteenä (väärinkäytön selvittelyyn; osoiteavaruus ei ole läpikäytävissä ilman
    suolaa). Suola ympäristömuuttujasta `EMBED_IP_HASH_SALT` (Key Vault). Ilman suolaa: ei-tuotannossa kehityssuola,
    tuotannossa ei tallenneta mitään (null)."""
    st = get_settings()
    salt = st.EMBED_IP_HASH_SALT or (DEV_IP_SALT if st.is_dev else "")
    if not salt:
        return None
    return hmac.new(salt.encode(), ("embed-ip:" + ip).encode(), hashlib.sha256).hexdigest()


def embed_ctx(org: Organization, lang: str) -> Ctx:
    """Anonyymi toimija valmistajan organisaation kontekstissa: ei käyttäjää (user_id null), rooli `customer`
    (ei muokkaus- eikä sisäisiä oikeuksia)."""
    return Ctx(user=User(id=None, email="", password_hash=""), org=org, role="customer", lang=lang)


def _embed_schema(name: str, schema: dict[str, Any]) -> dict[str, Any]:
    allow = policy.EMBED_ARG_ALLOWLIST.get(name)
    if allow is None:
        return schema
    s = copy.deepcopy(schema)
    s["properties"] = {k: v for k, v in (s.get("properties") or {}).items() if k in allow}
    s["required"] = [r for r in s.get("required") or [] if r in allow]
    return s


def allowed_tools() -> list[dict[str, Any]]:
    return [{"name": t.name, "description": t.description, "input_schema": _embed_schema(t.name, t.input_schema),
             "kind": t.kind} for t in TOOLS.values() if t.name in EMBED_TOOLS]


def _limits(sess: EmbedSession) -> dict[str, Any]:
    s = get_settings()
    return {"expires_at": sess.expires_at.isoformat(), "locked": sess.locked_at is not None,
            "tool_calls_used": sess.tool_calls, "tool_calls_max": s.EMBED_TOOL_CALLS_PER_SESSION or None,
            "tool_calls_per_minute": s.EMBED_TOOL_CALLS_PER_MINUTE_PER_SESSION or None}


def _day_start() -> datetime:
    return _now().replace(hour=0, minute=0, second=0, microsecond=0)


def create_session(db: Session, org: Organization, *, ip: str, origin: str, lang: str,
                   from_template: Optional[str]) -> tuple[EmbedSession, str, Project]:
    from ..ratelimit import check_embed_org_ip_rate
    s = get_settings()
    # SEC-046: yksi origin tai yksi IP ei voi tyhjentää koko organisaation päiväkiintiötä
    if s.EMBED_SESSIONS_PER_DAY_PER_ORIGIN > 0:
        start = _day_start()
        n = db.scalar(select(func.count()).select_from(EmbedSession).where(
            EmbedSession.organization_id == org.id, EmbedSession.origin == origin, EmbedSession.created_at >= start)) or 0
        if n >= s.EMBED_SESSIONS_PER_DAY_PER_ORIGIN:
            raise too_many("Tämän sivuston päiväkiintiö upotetulle suunnittelijalle on täynnä. Yritä huomenna uudelleen.",
                           (start + timedelta(days=1) - _now()).total_seconds(), code="EMBED_LIMIT")
    check_embed_org_ip_rate(str(org.id), ip)
    if s.EMBED_SESSIONS_PER_DAY_PER_ORG > 0:
        start = _day_start()
        n = db.scalar(select(func.count()).select_from(EmbedSession).where(
            EmbedSession.organization_id == org.id, EmbedSession.created_at >= start)) or 0
        if n >= s.EMBED_SESSIONS_PER_DAY_PER_ORG:
            raise too_many("Upotetun suunnittelijan päiväkiintiö on täynnä. Yritä huomenna uudelleen.",
                           (start + timedelta(days=1) - _now()).total_seconds(), code="EMBED_LIMIT")
    ctx = embed_ctx(org, lang)
    p, _ = svc.create_project(db, ctx, "Upotettu luonnos", "empty", None)
    p.source = "embed"
    if from_template is not None:
        svc.run_tool(db, ctx, str(p.id), "create_from_template", {"template_id": from_template, "name": p.name},
                     source="ui")
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    sess = EmbedSession(organization_id=org.id, project_id=p.id, token_hash=hash_token(token), origin=origin,
                        ip_hash=hash_ip(ip), language=lang, expires_at=_now() + timedelta(minutes=s.EMBED_SESSION_TTL_MINUTES))
    db.add(sess)
    db.flush()
    audit(db, ctx, "embed.session_create", "embed_session", str(sess.id), {"project_id": str(p.id), "lang": lang})
    return sess, token, p


def load_session(db: Session, org: Organization, token: Optional[str], *, lock: bool = False) -> EmbedSession:
    """Sessio tokenista; väärä/puuttuva/vieraan organisaation → 401 EMBED_SESSION_INVALID; vanhentunut → 401
    EMBED_SESSION_EXPIRED. Tokenin muoto tarkistetaan ennen kantahakua."""
    if not token or not token.startswith(TOKEN_PREFIX) or len(token) > 100:
        raise ApiError(401, "EMBED_SESSION_INVALID", "Upotussessio puuttuu tai on virheellinen.")
    q = select(EmbedSession).where(EmbedSession.token_hash == hash_token(token), EmbedSession.organization_id == org.id)
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    sess = db.scalar(q)
    if sess is None:
        raise ApiError(401, "EMBED_SESSION_INVALID", "Upotussessio puuttuu tai on virheellinen.")
    if sess.expires_at <= _now():
        raise ApiError(401, "EMBED_SESSION_EXPIRED", "Upotussessio on vanhentunut. Aloita uusi sessio.")
    return sess


def _scrub_model(model: dict[str, Any]) -> dict[str, Any]:
    """Poistaa mahdolliset kustannuskentät mallista (D-011; moottori ei täytä niitä, mutta varmistetaan)."""
    for l in model.get("logs", []) or []:
        l.pop("cost_eur", None)
    return model


def state(db: Session, org: Organization, sess: EmbedSession) -> dict[str, Any]:
    ctx = embed_ctx(org, sess.language)
    p = svc.get_project(db, ctx, str(sess.project_id))
    pv = svc.version_row(db, p)
    spec = svc.spec_of(pv)
    from . import engine as eng
    model = eng.model_for(spec)
    st = svc.state_json(db, p, spec, model)
    return {"version": st["version"], "spec": st["spec"], "model": _scrub_model(st["model"]), "issues": st["issues"],
            "limits": _limits(sess)}


def run_tool(db: Session, org: Organization, sess: EmbedSession, name: str, args: Optional[dict]) -> dict[str, Any]:
    """Suorittaa sallitun työkalun session projektille. Sessio on lukittu riville (kutsut sarjoittuvat)."""
    from ..ratelimit import check_embed_tool_rate
    if name not in EMBED_TOOLS:
        raise ApiError(403, "FORBIDDEN", f"Työkalu {name} ei ole käytettävissä upotetussa suunnittelijassa.")
    if sess.locked_at is not None:
        raise ApiError(409, "EMBED_SESSION_LOCKED", "Sessio on lukittu, koska tarjouspyyntö on jo lähetetty.")
    # BUG-046: hyväksyntäargumentit (confirm_replace, confirm_locked) ovat kirjautuneen käyttäjän toimia, ei anonyymin
    if isinstance(args, dict):
        # BUG-055: anonyymi upotus noudattaa samoja argumenttirajauksia kuin AI (esim. remove_wall.allow_exterior, D-011)
        bad = sorted(set(args) & (set(policy.APPROVAL_ARGS) | set(policy.AI_DENIED_ARGS.get(name, frozenset()))))
        allow = policy.EMBED_ARG_ALLOWLIST.get(name)
        if allow is not None:
            bad = sorted(set(bad) | (set(args) - allow))
        if bad:
            raise ApiError(403, "ARG_NOT_ALLOWED", f"Kenttiä {', '.join(bad)} ei voi asettaa upotetussa suunnittelijassa.")
    cap = get_settings().EMBED_TOOL_CALLS_PER_SESSION
    if cap > 0 and sess.tool_calls >= cap:
        raise ApiError(429, "EMBED_LIMIT", f"Session työkalukutsuraja ({cap}) on täynnä.")
    check_embed_tool_rate(str(sess.id))
    sess.tool_calls += 1
    ctx = embed_ctx(org, sess.language)
    res = svc.run_tool(db, ctx, str(sess.project_id), name, args, source="ui")
    res.pop("event_id", None)
    if isinstance(res.get("model"), dict):
        _scrub_model(res["model"])
    res["limits"] = _limits(sess)
    return res


def count_failed_call(db: Session, session_id: uuid.UUID) -> None:
    """BUG-047: epäonnistunut työkalukutsu kuluttaa session kutsukattoa. Kutsutaan rollbackin jälkeen omassa
    transaktiossaan (atomaarinen kasvatus; ei lukkoa)."""
    db.execute(update(EmbedSession).where(EmbedSession.id == session_id).values(tool_calls=EmbedSession.tool_calls + 1))
    db.commit()


def submit_lead(db: Session, org: Organization, sess: EmbedSession, *, name: str, email: str, phone: Optional[str],
                message: Optional[str], country: Optional[str], language: Optional[str], ip: str) -> EmbedLead:
    from ..ratelimit import check_embed_lead_day_rate, check_embed_lead_rate
    if sess.locked_at is not None:
        raise ApiError(409, "EMBED_SESSION_LOCKED", "Tästä sessiosta on jo lähetetty tarjouspyyntö.")
    s = get_settings()
    if s.EMBED_LEADS_PER_DAY_PER_ORIGIN > 0:       # SEC-046: yksi upottava sivusto ei täytä koko liidikiintiötä
        start = _day_start()
        n = db.scalar(select(func.count()).select_from(EmbedLead).join(EmbedSession, EmbedSession.id == EmbedLead.session_id)
                      .where(EmbedLead.organization_id == org.id, EmbedSession.origin == sess.origin,
                             EmbedLead.created_at >= start)) or 0
        if n >= s.EMBED_LEADS_PER_DAY_PER_ORIGIN:
            raise too_many("Tämän sivuston tarjouspyyntöjen päiväkiintiö on täynnä.", 3600, code="EMBED_LIMIT")
    check_embed_lead_day_rate(str(org.id), ip)
    if s.EMBED_MAX_LEADS_PER_DAY_PER_ORG > 0:
        start = _now().replace(hour=0, minute=0, second=0, microsecond=0)
        n = db.scalar(select(func.count()).select_from(EmbedLead).where(
            EmbedLead.organization_id == org.id, EmbedLead.created_at >= start)) or 0
        if n >= s.EMBED_MAX_LEADS_PER_DAY_PER_ORG:
            raise too_many("Tarjouspyyntöjen päiväkiintiö on täynnä.", 3600, code="EMBED_LIMIT")
    check_embed_lead_rate(ip)
    ctx = embed_ctx(org, sess.language)
    p = svc.get_project(db, ctx, str(sess.project_id), for_update=True)
    pv = svc.version_row(db, p)
    now = _now()
    lead = EmbedLead(organization_id=org.id, session_id=sess.id, project_id=p.id, version=pv.version,
                     spec_hash=pv.spec_hash, contact_name=name, contact_email=email, contact_phone=phone,
                     message=message, country=country or p.country or org.country, language=language or sess.language,
                     consent_at=now, status="new")
    db.add(lead)
    db.flush()
    sess.locked_at = now
    db.add(MarketplaceReferral(manufacturer_org_id=org.id, requester_org_id=None, lead_id=lead.id, source="embed",
                               country=lead.country))
    # audit: ei yhteystietoja (henkilötiedot vain liiditaulussa)
    audit(db, ctx, "embed.lead_create", "embed_lead", str(lead.id),
          {"project_id": str(p.id), "version": pv.version, "session_id": str(sess.id)})
    return lead


def purge_expired(db: Session, *, limit: int = 500) -> int:
    """Siivoaa vanhentuneet sessiot, joista ei tullut liidiä, ja niiden luonnosprojektit (kutsutaan ajastetusti,
    esim. `python -m app.embed_cleanup`; ei sivun latauksessa). Liidin sisältävien sessioiden projektit säilyvät."""
    ids = db.scalars(select(EmbedSession.id).where(
        EmbedSession.expires_at < _now() - timedelta(hours=1),
        ~select(EmbedLead.id).where(EmbedLead.session_id == EmbedSession.id).exists()).limit(limit)).all()
    if not ids:
        return 0
    pids = db.scalars(select(EmbedSession.project_id).where(EmbedSession.id.in_(ids))).all()
    db.execute(delete(Project).where(Project.id.in_(pids), Project.source == "embed"))   # CASCADE poistaa sessiot
    db.commit()
    return len(ids)


ANON_NAME = "[poistettu]"
ANON_EMAIL = "poistettu@invalid.example"


def anonymize_lead(db: Session, lead: EmbedLead) -> None:
    """SEC-049: poistaa liidin henkilötiedot (nimi, sähköposti, puhelin, viesti) ja session ip_hash-arvon. Rivi säilyy
    (välityskirjaus, audit-viittaukset); korjaus ei muokkaa audit-tauluja."""
    lead.contact_name, lead.contact_email = ANON_NAME, ANON_EMAIL
    lead.contact_phone = lead.message = lead.site_municipality = None
    lead.anonymized_at = _now()
    if lead.session_id is not None:
        db.execute(update(EmbedSession).where(EmbedSession.id == lead.session_id).values(ip_hash=None))


def purge_leads(db: Session, *, limit: int = 500) -> int:
    """SEC-049: anonymisoi liidit, jotka ovat vanhempia kuin `LEAD_RETENTION_MONTHS` (0 = ei tee mitään)."""
    months = get_settings().LEAD_RETENTION_MONTHS
    if months <= 0:
        return 0
    cutoff = _now() - timedelta(days=int(months * 30.4375))
    rows = db.scalars(select(EmbedLead).where(EmbedLead.created_at < cutoff, EmbedLead.anonymized_at.is_(None))
                      .order_by(EmbedLead.created_at).limit(limit).with_for_update(skip_locked=True)).all()
    for l in rows:
        anonymize_lead(db, l)
    db.commit()
    return len(rows)
