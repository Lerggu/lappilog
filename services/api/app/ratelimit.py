"""Prosessikohtaiset nopeusrajoittimet ja raskaan laskennan samanaikaisuusraja (SEC-004, SEC-007, SEC-008).

MVP-rajaus: tila on muistissa ja koskee yhtä prosessia (uvicorn-työntekijää / Container App -replikaa). Usean replikan
kokonaisraja on siis enintään `replikat × raja`; päiväkohtainen AI-kiintiö lasketaan sen sijaan tietokannasta
(audit_logs), joten se on yhteinen. Ks. docs/SECURITY.md "Sovellustason rajat".
"""
from __future__ import annotations

import threading
import time
from collections import deque
from contextlib import contextmanager
from typing import Iterator, Optional

from .config import get_settings
from .errors import ApiError


def too_many(message: str, retry_after: float, code: str = "RATE_LIMITED") -> ApiError:
    e = ApiError(429, code, message, retry_after_s=int(max(1, round(retry_after))))
    e.headers = {"Retry-After": str(int(max(1, round(retry_after))))}
    return e


class SlidingWindow:
    """Tapahtumat avaimittain liukuvassa ikkunassa."""

    def __init__(self) -> None:
        self._d: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, window: float, now: float) -> deque[float]:
        q = self._d.setdefault(key, deque())
        while q and q[0] <= now - window:
            q.popleft()
        return q

    def count(self, key: str, window: float) -> int:
        with self._lock:
            q = self._prune(key, window, time.monotonic())
            if not q:
                self._d.pop(key, None)
            return len(q)

    def hit(self, key: str, window: float) -> int:
        with self._lock:
            now = time.monotonic()
            q = self._prune(key, window, now)
            q.append(now)
            if len(self._d) > 100_000:          # muistisuoja: unohda vanhimmat avaimet
                for k in list(self._d)[:10_000]:
                    self._d.pop(k, None)
            return len(q)

    def retry_after(self, key: str, window: float) -> float:
        with self._lock:
            q = self._d.get(key)
            return (q[0] + window - time.monotonic()) if q else 0.0

    def clear(self, key: Optional[str] = None) -> None:
        with self._lock:
            if key is None:
                self._d.clear()
            else:
                self._d.pop(key, None)


class LoginLimiter:
    """Epäonnistuneet kirjautumiset: sähköpostikohtainen tilapäinen lukitus + IP-kohtainen raja."""

    def __init__(self) -> None:
        self.failures = SlidingWindow()
        self._locked: dict[str, float] = {}
        self._lock = threading.Lock()

    def check(self, email: str, ip: str) -> None:
        s = get_settings()
        with self._lock:
            until = self._locked.get(email)
            if until is not None and until <= time.monotonic():
                self._locked.pop(email, None)
                until = None
        if until is not None:
            raise too_many("Liian monta epäonnistunutta kirjautumista. Tili on tilapäisesti lukittu; yritä myöhemmin.",
                           until - time.monotonic(), code="LOGIN_LOCKED")
        if self.failures.count("ip:" + ip, s.LOGIN_WINDOW_S) >= s.LOGIN_IP_MAX_FAILURES:
            raise too_many("Liian monta epäonnistunutta kirjautumista tästä osoitteesta. Yritä myöhemmin.",
                           self.failures.retry_after("ip:" + ip, s.LOGIN_WINDOW_S), code="LOGIN_LOCKED")

    def failed(self, email: str, ip: str) -> bool:
        """Kirjaa epäonnistumisen. Palauttaa True, jos tili lukittiin nyt."""
        s = get_settings()
        self.failures.hit("ip:" + ip, s.LOGIN_WINDOW_S)
        n = self.failures.hit("email:" + email, s.LOGIN_WINDOW_S)
        if n >= s.LOGIN_MAX_FAILURES:
            with self._lock:
                self._locked[email] = time.monotonic() + s.LOGIN_LOCKOUT_S
            self.failures.clear("email:" + email)
            return True
        return False

    def succeeded(self, email: str) -> None:
        self.failures.clear("email:" + email)

    def reset(self) -> None:
        self.failures.clear()
        with self._lock:
            self._locked.clear()


login_limiter = LoginLimiter()
ai_user_window = SlidingWindow()


def check_ai_user_rate(user_id: str) -> None:
    lim = get_settings().AI_MESSAGES_PER_MINUTE_PER_USER
    if lim <= 0:
        return
    key = "ai:" + user_id
    if ai_user_window.count(key, 60) >= lim:
        raise too_many(f"AI-chat: enintään {lim} viestiä minuutissa. Odota hetki.", ai_user_window.retry_after(key, 60))
    ai_user_window.hit(key, 60)


# ------------------------------------------------------------------ raskas laskenta

_heavy_sem: Optional[threading.BoundedSemaphore] = None
_heavy_n = 0
_heavy_lock = threading.Lock()


def _sem() -> threading.BoundedSemaphore:
    global _heavy_sem, _heavy_n
    n = max(1, get_settings().HEAVY_COMPUTE_CONCURRENCY)
    with _heavy_lock:
        if _heavy_sem is None or _heavy_n != n:
            _heavy_sem, _heavy_n = threading.BoundedSemaphore(n), n
        return _heavy_sem


@contextmanager
def heavy_compute() -> Iterator[None]:
    """Rajoittaa samanaikaiset raskaat laskennat (CP-SAT-katkaisu, PDF). Täynnä → 503 BUSY odotusajan jälkeen."""
    sem = _sem()
    if not sem.acquire(timeout=get_settings().HEAVY_COMPUTE_WAIT_S):
        e = ApiError(503, "BUSY", "Laskentapalvelu on varattu. Yritä hetken kuluttua uudelleen.")
        e.headers = {"Retry-After": "5"}
        raise e
    try:
        yield
    finally:
        sem.release()


invite_window = SlidingWindow()
quote_request_window = SlidingWindow()
invite_accept_failures = SlidingWindow()


def check_invitation_rate(org_id: str) -> None:
    """Kutsujen luonti per organisaatio per tunti (vaihe 3). Kirjaa osuman, jos raja ei ylity."""
    lim = get_settings().INVITATIONS_PER_HOUR_PER_ORG
    if lim <= 0:
        return
    key = "inv:" + org_id
    if invite_window.count(key, 3600) >= lim:
        raise too_many(f"Kutsuja voi luoda enintään {lim} tunnissa.", invite_window.retry_after(key, 3600))
    invite_window.hit(key, 3600)


def check_quote_request_rate(user_id: str) -> None:
    lim = get_settings().QUOTE_REQUESTS_PER_HOUR_PER_USER
    if lim <= 0:
        return
    key = "qr:" + user_id
    if quote_request_window.count(key, 3600) >= lim:
        raise too_many(f"Tarjouspyyntöjä voi lähettää enintään {lim} tunnissa.",
                       quote_request_window.retry_after(key, 3600))
    quote_request_window.hit(key, 3600)


def check_invite_accept(ip: str) -> None:
    lim = get_settings().INVITE_ACCEPT_MAX_FAILURES_PER_IP
    if lim > 0 and invite_accept_failures.count("ip:" + ip, 900) >= lim:
        raise too_many("Liian monta virheellistä kutsuyritystä. Yritä myöhemmin.",
                       invite_accept_failures.retry_after("ip:" + ip, 900), code="INVITE_LOCKED")


def invite_accept_failed(ip: str) -> None:
    invite_accept_failures.hit("ip:" + ip, 900)


comment_window = SlidingWindow()


def check_comment_rate(user_id: str, thread_key: str) -> None:
    """BUG-027: kommentit per käyttäjä ja erikseen per ketju (projekti + asiakasorganisaatio) minuutissa."""
    s = get_settings()
    checks = ((f"cu:{user_id}", s.COMMENTS_PER_MINUTE_PER_USER, "Kommentteja voi lähettää enintään {n} minuutissa."),
              (f"ct:{thread_key}", s.COMMENTS_PER_MINUTE_PER_THREAD, "Tässä keskusteluketjussa on liian paljon kommentteja "
                                                                   "(enintään {n} minuutissa)."))
    for key, lim, msg in checks:
        if lim > 0 and comment_window.count(key, 60) >= lim:
            raise too_many(msg.format(n=lim), comment_window.retry_after(key, 60))
    for key, lim, _ in checks:
        if lim > 0:
            comment_window.hit(key, 60)


public_window = SlidingWindow()
embed_session_window = SlidingWindow()
embed_tool_window = SlidingWindow()
embed_lead_window = SlidingWindow()
embed_api_window = SlidingWindow()
embed_org_ip_window = SlidingWindow()
embed_lead_day_window = SlidingWindow()
configurator_share_window = SlidingWindow()


def _check(window: SlidingWindow, key: str, lim: int, secs: int, message: str, code: str = "RATE_LIMITED") -> None:
    if lim <= 0:
        return
    if window.count(key, secs) >= lim:
        raise too_many(message, window.retry_after(key, secs), code=code)
    window.hit(key, secs)


def check_public_rate(ip: str) -> None:
    """Julkiset (kirjautumattomat) GET-reitit per IP (vaihe 5)."""
    _check(public_window, "pub:" + ip, get_settings().PUBLIC_REQUESTS_PER_MINUTE_PER_IP, 60,
           "Liian monta pyyntöä. Yritä hetken kuluttua uudelleen.")


def check_embed_session_rate(ip: str) -> None:
    lim = get_settings().EMBED_SESSIONS_PER_HOUR_PER_IP
    _check(embed_session_window, "es:" + ip, lim, 3600, f"Sessioita voi luoda enintään {lim} tunnissa.")


def check_embed_tool_rate(session_id: str) -> None:
    lim = get_settings().EMBED_TOOL_CALLS_PER_MINUTE_PER_SESSION
    _check(embed_tool_window, "et:" + session_id, lim, 60, f"Enintään {lim} muutosta minuutissa.")


def check_embed_lead_rate(ip: str) -> None:
    lim = get_settings().EMBED_LEADS_PER_HOUR_PER_IP
    _check(embed_lead_window, "el:" + ip, lim, 3600, f"Tarjouspyyntöjä voi lähettää enintään {lim} tunnissa.")


def check_embed_api_rate(ip: str) -> None:
    """BUG-053: upotussession reitit (token vaaditaan) omalla ämpärillään, ei julkisella sivulatausrajalla."""
    _check(embed_api_window, "ea:" + ip, get_settings().EMBED_API_REQUESTS_PER_MINUTE_PER_IP, 60,
           "Liian monta pyyntöä. Yritä hetken kuluttua uudelleen.")


def check_embed_org_ip_rate(org_id: str, ip: str) -> None:
    """SEC-046: yksi IP (IPv6 /64) ei voi käyttää organisaation päiväkiintiötä loppuun: sessiot per IP per org per vrk."""
    lim = get_settings().EMBED_SESSIONS_PER_DAY_PER_IP_PER_ORG
    _check(embed_org_ip_window, f"eo:{org_id}:{ip}", lim, 86400, f"Sessioita voi luoda tästä osoitteesta enintään {lim} vuorokaudessa.",
           code="EMBED_LIMIT")


def check_embed_lead_day_rate(org_id: str, ip: str) -> None:
    lim = get_settings().EMBED_LEADS_PER_DAY_PER_IP
    _check(embed_lead_day_window, f"ed:{org_id}:{ip}", lim, 86400, f"Tarjouspyyntöjä voi lähettää tästä osoitteesta enintään {lim} vuorokaudessa.",
           code="EMBED_LIMIT")


def check_configurator_share_rate(ip: str) -> None:
    lim = get_settings().CONFIGURATOR_SHARES_PER_HOUR_PER_IP
    _check(configurator_share_window, "cs:" + ip, lim, 3600, f"Jaettavia linkkejä voi luoda enintään {lim} tunnissa.",
           code="EMBED_LIMIT")


demo_login_window = SlidingWindow()


def check_demo_login(ip: str) -> None:
    """SEC-050: staging-demokirjautuminen (DEMO_AUTOLOGIN) enintään DEMO_LOGINS_PER_HOUR_PER_IP kertaa tunnissa per IP."""
    lim = get_settings().DEMO_LOGINS_PER_HOUR_PER_IP
    if lim <= 0:
        return
    key = "ip:" + ip
    if demo_login_window.count(key, 3600) >= lim:
        raise too_many("Liian monta demokirjautumista. Yritä myöhemmin.", demo_login_window.retry_after(key, 3600))
    demo_login_window.hit(key, 3600)


def reset_all() -> None:
    """Testeille: tyhjentää rajoittimien tilan."""
    login_limiter.reset()
    demo_login_window.clear()
    ai_user_window.clear()
    invite_window.clear()
    quote_request_window.clear()
    invite_accept_failures.clear()
    comment_window.clear()
    public_window.clear()
    embed_session_window.clear()
    embed_tool_window.clear()
    embed_lead_window.clear()
    embed_api_window.clear()
    embed_org_ip_window.clear()
    embed_lead_day_window.clear()
    configurator_share_window.clear()
