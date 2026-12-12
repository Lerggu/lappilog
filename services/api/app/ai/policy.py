"""Tuotantoagenttien roolit ja työkalujen käyttöoikeudet (CLAUDE.md §11, docs/AI_AGENTS.md).

MVP:ssä roolit ovat saman pääagentin kehoterooleja saman työkalurekisterin päällä. Kanava
(`customer` = asiakkaan chat, `internal` = yrityksen oma käyttäjä) rajaa työkalut, jotka mallille
ylipäätään näytetään. Tuotanto- ja CNC-työkaluja ei anneta chatille missään kanavassa.
"""
from __future__ import annotations

import copy

# Työkaluryhmät (docs/API.md). Tuntemattomat (uudet) työkalut eivät ole sallittuja ennen kuin ne
# lisätään johonkin ryhmään – turvallinen oletus.
DESIGN_TOOLS = frozenset({
    "create_project", "create_building", "update_building_dimensions", "create_room", "update_room",
    "add_wall", "update_wall", "set_log_profile", "add_window", "add_door", "move_opening",
    "update_opening", "remove_opening", "set_roof_type", "set_roof_pitch", "add_terrace", "set_corner_type",
    "add_interior_wall", "remove_wall", "set_roof_overhang", "update_terrace", "remove_terrace",
})
# set_lock ei ole AI:n käytössä: lukitseminen ja avaaminen ovat käyttäjän omia toimia käyttöliittymässä.
CALC_TOOLS = frozenset({
    "regenerate_geometry", "generate_logs", "calculate_materials", "optimize_raw_material",
    "calculate_costs", "validate_design", "generate_drawings",
})
QUOTE_TOOLS = frozenset({"generate_quotation"})
PROCUREMENT_TOOLS = frozenset({"create_purchase_order_draft"})
PRODUCTION_TOOLS = frozenset({"generate_production_plan", "export_manufacturing_data"})

CHANNEL_TOOLS: dict[str, frozenset[str]] = {
    "customer": DESIGN_TOOLS | CALC_TOOLS | QUOTE_TOOLS,
    "internal": DESIGN_TOOLS | CALC_TOOLS | QUOTE_TOOLS | PROCUREMENT_TOOLS,
}

# Roolit (CLAUDE.md §11) ja niiden työkalut. Pääagentti käyttää roolin työkaluja vain, jos kanava sallii.
ROLE_TOOLS: dict[str, frozenset[str]] = {
    "asiakaspalvelu": CALC_TOOLS | QUOTE_TOOLS,
    "arkkitehti": DESIGN_TOOLS | frozenset({"validate_design", "generate_drawings", "regenerate_geometry"}),
    "hirsisuunnittelu": frozenset({"set_log_profile", "generate_logs", "regenerate_geometry", "validate_design"}),
    "optimointi": frozenset({"calculate_materials", "optimize_raw_material"}),
    "tarjous": frozenset({"calculate_costs", "generate_quotation"}),
    "hankinta": PROCUREMENT_TOOLS,          # vain luonnos; lähetys aina ihmisen hyväksynnällä
    "tarkastus": frozenset({"validate_design"}),
    "tuotanto": PRODUCTION_TOOLS,           # ei chatissa MVP:ssä
    "logistiikka": frozenset(),             # ei työkaluja MVP:ssä
}

# Argumentit, joita AI ei saa koskaan asettaa itse: hyväksyntä kuuluu ihmiselle.
APPROVAL_ARGS = ("confirm_locked",)


def allowed_tool_names(channel: str) -> frozenset[str]:
    return CHANNEL_TOOLS.get(channel, CHANNEL_TOOLS["customer"])


def _strip_approval_args(schema: dict) -> dict:
    s = copy.deepcopy(schema) if isinstance(schema, dict) else {"type": "object"}
    props = s.get("properties")
    if isinstance(props, dict):
        for a in APPROVAL_ARGS:
            props.pop(a, None)
    req = s.get("required")
    if isinstance(req, list):
        s["required"] = [r for r in req if r not in APPROVAL_ARGS]
    return s


def filter_tools(tools: list[dict], channel: str) -> list[dict]:
    """Palauttaa mallille näytettävät työkalut deterministisessä järjestyksessä (välimuisti)."""
    allowed = allowed_tool_names(channel)
    out = []
    for t in sorted(tools or [], key=lambda t: str(t.get("name", ""))):
        name = t.get("name")
        if name not in allowed:
            continue
        out.append({
            "name": name,
            "description": str(t.get("description") or name),
            "input_schema": _strip_approval_args(t.get("input_schema") or {"type": "object"}),
        })
    return out


def check_call(name: str, args: dict, channel: str) -> dict | None:
    """Palauttaa virheen ({code, message}), jos kutsu on politiikan vastainen, muuten None."""
    if name not in allowed_tool_names(channel):
        if name in PRODUCTION_TOOLS:
            msg = "Tuotanto- ja valmistustietojen työkalut eivät ole AI-chatin käytössä."
        elif name in PROCUREMENT_TOOLS:
            msg = "Tilausluonnoksen voi tehdä vain yrityksen käyttäjä, ei asiakkaan chat."
        else:
            msg = f"Työkalu {name} ei ole sallittu tässä kanavassa."
        return {"code": "TOOL_NOT_ALLOWED", "message": msg}
    for a in APPROVAL_ARGS:
        if isinstance(args, dict) and a in args:
            return {"code": "APPROVAL_REQUIRED",
                    "message": "AI ei voi hyväksyä lukitun ominaisuuden muutosta. Kysy hyväksyntä käyttäjältä."}
    return None
