"""T-002: kultainen tilannekuva testirakennuksen mallista.

Päivitys (kun muutos on tarkoituksellinen):
    LOGENGINE_UPDATE_GOLDEN=1 .venv/bin/pytest -q tests/test_generate_golden.py
Huom: kirjaston (manufacturers/vaara) muutos voi muuttaa tilannekuvaa (library_version, spec_hash).
"""
import json
import os
from pathlib import Path

from test_generate_helpers import model_of

GOLDEN = Path(__file__).parent / "golden" / "test_building_model.json"


def _dump() -> str:
    return json.dumps(model_of().model_dump(mode="json"), ensure_ascii=False, indent=1, sort_keys=False) + "\n"


def test_golden_snapshot():
    cur = _dump()
    if os.environ.get("LOGENGINE_UPDATE_GOLDEN") == "1" or not GOLDEN.exists():
        GOLDEN.parent.mkdir(parents=True, exist_ok=True)
        GOLDEN.write_text(cur, encoding="utf-8")
    assert GOLDEN.read_text(encoding="utf-8") == cur, (
        "Generoitu malli poikkeaa tilannekuvasta. Jos muutos on tarkoituksellinen: "
        "LOGENGINE_UPDATE_GOLDEN=1 .venv/bin/pytest -q tests/test_generate_golden.py")
