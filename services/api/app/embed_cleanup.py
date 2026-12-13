"""Siivoaa vanhentuneet upotus- ja konfiguraattorisessiot ja niiden luonnosprojektit, vanhentuneet jaetut linkit sekä anonymisoi säilytysajan ylittäneet liidit:
`python -m app.embed_cleanup` (ajastettu Container Apps Job, infra/apps.bicep; BUG-051, SEC-049).

Ajaa erissä kunnes ei ole enää poistettavaa (tai erämääräkatto täyttyy), joten kertymä ei jää jälkeen.
"""
from __future__ import annotations

from .db import SessionLocal
from .services.configurator import purge_expired_shares
from .services.embed import purge_expired, purge_leads

MAX_BATCHES = 200       # turvaraja: enintään 200 x 500 riviä / ajo


def run(db) -> tuple[int, int]:
    sessions = leads = 0
    for _ in range(MAX_BATCHES):
        n = purge_expired(db)
        sessions += n
        if n == 0:
            break
    for _ in range(MAX_BATCHES):
        n = purge_leads(db)
        leads += n
        if n == 0:
            break
    return sessions, leads


def main() -> int:
    db = SessionLocal()
    try:
        sessions, leads = run(db)
        shares = 0
        for _ in range(MAX_BATCHES):
            n = purge_expired_shares(db)
            shares += n
            if n == 0:
                break
        print(f"Poistettu {sessions} vanhentunutta upotus-/konfiguraattorisessiota; anonymisoitu {leads} liidiä (säilytysaika); "
              f"poistettu {shares} vanhentunutta jaettua linkkiä.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
