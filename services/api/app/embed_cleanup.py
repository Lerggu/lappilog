"""Siivoaa vanhentuneet upotussessiot ja niiden luonnosprojektit: `python -m app.embed_cleanup` (ajastettu työ)."""
from __future__ import annotations

from .db import SessionLocal
from .services.embed import purge_expired


def main() -> int:
    db = SessionLocal()
    try:
        n = purge_expired(db)
        print(f"Poistettu {n} vanhentunutta upotussessiota.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
