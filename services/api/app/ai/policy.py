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
    # Komponentit ja pinnoitteet (docs/COMPONENTS.md): tuotteet valitaan vain list_components-haun tuloksista.
    "set_opening_product", "set_opening_trim", "add_fixture", "update_fixture", "remove_fixture",
    "set_wall_finish", "set_roof_material",
    # Saunan muokkaus (2026-12-13): lauteiden muoto ja ikkunan automaattinen sijoitus (myös laudeikkuna).
    "set_sauna_bench", "place_window",
    # Pohjamalli korvaa koko suunnitelman: AI saa kutsua sitä vain tyhjään suunnitelmaan (ks. APPROVAL_ARGS).
    "create_from_template",
    # Kantavat rakenteet (schema 1.4, docs/GEOMETRY_ENGINE.md "Kantavat rakenteet"): luonnos, ei rakennelaskentaa.
    "set_roof_structure", "add_column", "add_beam", "update_structural_member", "remove_structural_member",
    # Parvi, polviseinä ja terassikatos (schema 1.6, docs/GEOMETRY_ENGINE.md "Parvi ja 1,5-kerros"): luonnos.
    "set_loft", "remove_loft", "set_knee_wall", "set_terrace_roof",
    # Perustusvaihtoehto hinta-arvioon ja havainnekuvaan: luonnos, ei mitoitusta.
    "set_foundation",
    # Tontti (schema 1.5): AI saa ehdottaa sijoittelua ja muita rakennuksia (massamalleja), ei tontin tietoja.
    "place_building", "add_site_building", "update_site_building", "remove_site_building",
})
# Tontin sijoittelutyökalut (docs/GEOMETRY_ENGINE.md "Tontti"): eivät upotukseen eivätkä konfiguraattoriin tässä vaiheessa.
SITE_PLACEMENT_TOOLS = frozenset({"place_building", "add_site_building", "update_site_building", "remove_site_building"})
# Tontin lähtötiedot (raja, pohjoissuunta, rakennusala, kaavamääräykset/rakennusoikeus, maasto) syötetään vain
# käyttäjän omasta aineistosta käyttöliittymässä: AI ei keksi eikä syötä niitä (CLAUDE.md §8, §14, §18).
SITE_USER_TOOLS = frozenset({"set_site_boundary", "set_north", "set_building_area", "set_site_rules", "set_terrain"})
SITE_TOOLS = SITE_PLACEMENT_TOOLS | SITE_USER_TOOLS
# Vapaat rakenneosat (pilarit, palkit): eivät upotettuun suunnittelijaan eivätkä konfiguraattoriin (D-017). Upotus saa
# vain kattorakenteen järjestelmän valinnan (EMBED_ARG_ALLOWLIST).
STRUCTURE_MEMBER_TOOLS = frozenset({"add_column", "add_beam", "update_structural_member", "remove_structural_member"})
EMBED_ARG_ALLOWLIST: dict[str, frozenset[str]] = {"set_roof_structure": frozenset({"system"})}
# set_lock ei ole AI:n käytössä: lukitseminen ja avaaminen ovat käyttäjän omia toimia käyttöliittymässä.
CALC_TOOLS = frozenset({
    "regenerate_geometry", "generate_logs", "calculate_materials", "optimize_raw_material",
    "calculate_costs", "validate_design", "generate_drawings",
    # Luku-/hakutyökalut: eivät muuta suunnitelmaa eikä luo versiota.
    "list_components", "list_templates",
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
    "arkkitehti": DESIGN_TOOLS | frozenset({"validate_design", "generate_drawings", "regenerate_geometry",
                                           "list_components", "list_templates"}),
    "hirsisuunnittelu": frozenset({"set_log_profile", "generate_logs", "regenerate_geometry", "validate_design"}),
    "optimointi": frozenset({"calculate_materials", "optimize_raw_material"}),
    "tarjous": frozenset({"calculate_costs", "generate_quotation"}),
    "hankinta": PROCUREMENT_TOOLS,          # vain luonnos; lähetys aina ihmisen hyväksynnällä
    "tarkastus": frozenset({"validate_design"}),
    "tuotanto": PRODUCTION_TOOLS,           # ei chatissa MVP:ssä
    "logistiikka": frozenset(),             # ei työkaluja MVP:ssä
}

# Argumentit, joita AI ei saa koskaan asettaa itse: hyväksyntä kuuluu ihmiselle.
# confirm_replace: olemassa olevan suunnitelman korvaaminen pohjamallilla (create_from_template) vain käyttäjältä.
APPROVAL_ARGS = ("confirm_locked", "confirm_replace")

# Työkalukohtaiset argumentit, joita AI ei saa asettaa (D-010, CLAUDE.md §7): käsinrivit sisältävät
# yksikköhintoja (AI ei keksi hintoja), rivikohtaiset katteet ja revisiot ovat käyttöliittymän toimia.
# Nämä poistetaan mallille näytettävästä skeemasta ja kutsu hylätään (ARG_NOT_ALLOWED).
AI_DENIED_ARGS: dict[str, frozenset[str]] = {
    "generate_quotation": frozenset({"manual_lines", "line_margins", "supersedes_id"}),
    # Ulkoseinän poisto muuttaa rakennuksen muodon: vain käyttäjän vahvistuksella käyttöliittymässä.
    "remove_wall": frozenset({"allow_exterior"}),
    # Lumikuorma on rakennesuunnittelijan/viranomaisen antama tieto (CLAUDE.md §14, §18): AI ei keksi eikä aseta sitä.
    "set_roof_structure": frozenset({"snow_load_kn_m2", "snow_load_source", "snow_load_country",
                                     "wind_terrain"}),
    # Toisen projektin linkitys tontille on käyttäjän toimi (projektien valinta käyttöliittymässä).
    "add_site_building": frozenset({"linked_project_id"}),
}
# Lisäksi asiakkaan kanavassa: kate, ALV ja sisäiset huomautukset ovat myyjän päätöksiä (sisäinen vs. asiakashinta).
CHANNEL_DENIED_ARGS: dict[str, dict[str, frozenset[str]]] = {
    "customer": {"generate_quotation": frozenset({"margin_pct", "vat_pct", "internal_notes", "terms"})},
    "internal": {},
}


def allowed_tool_names(channel: str) -> frozenset[str]:
    return CHANNEL_TOOLS.get(channel, CHANNEL_TOOLS["customer"])


def denied_args(name: str, channel: str) -> frozenset[str]:
    ch = CHANNEL_DENIED_ARGS.get(channel, CHANNEL_DENIED_ARGS["customer"])
    return frozenset(APPROVAL_ARGS) | AI_DENIED_ARGS.get(name, frozenset()) | ch.get(name, frozenset())


def _strip_args(schema: dict, denied: frozenset[str]) -> dict:
    s = copy.deepcopy(schema) if isinstance(schema, dict) else {"type": "object"}
    props = s.get("properties")
    if isinstance(props, dict):
        for a in denied:
            props.pop(a, None)
    req = s.get("required")
    if isinstance(req, list):
        s["required"] = [r for r in req if r not in denied]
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
            "input_schema": _strip_args(t.get("input_schema") or {"type": "object"}, denied_args(name, channel)),
        })
    return out


def check_call(name: str, args: dict, channel: str) -> dict | None:
    """Palauttaa virheen ({code, message}), jos kutsu on politiikan vastainen, muuten None."""
    if name not in allowed_tool_names(channel):
        if name in SITE_USER_TOOLS:
            return {"code": "TOOL_NOT_ALLOWED",
                    "message": "Tontin rajat, pohjoissuunta, rakennusala, kaavamääräykset, rakennusoikeus ja maasto "
                               "syötetään käyttäjän omasta aineistosta Tontti-näkymässä; AI ei aseta niitä. AI voi "
                               "ehdottaa rakennusten sijoittelua."}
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
                    "message": "AI ei voi hyväksyä lukitun ominaisuuden muutosta tai suunnitelman korvaamista. "
                               "Kysy hyväksyntä käyttäjältä."}
    if isinstance(args, dict):
        bad = sorted(set(args) & (denied_args(name, channel) - frozenset(APPROVAL_ARGS)))
        if bad:
            return {"code": "ARG_NOT_ALLOWED",
                    "message": f"AI ei voi asettaa kenttiä {', '.join(bad)} tässä kanavassa; ne asetetaan "
                               "käyttöliittymässä (kate ja ALV myyjän päätöksiä, hinnat vain hinnastosta, lumikuorma "
                               "vain rakennesuunnittelijalta)."}
    return None
