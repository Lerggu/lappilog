"""Simulaattorin komponentti- ja pohjamallilauseet (docs/COMPONENTS.md, docs/AI_AGENTS.md §6).

Tuotteet haetaan aina list_components-työkalulla (executorin kautta), eikä tuote-id:itä keksitä: jos haku ei
palauta sopivaa tuotetta, sanotaan se. Sijoitukset (kiuas huoneen nurkkaan, lauteet seinää vasten) ovat ehdotuksia;
moottori tarkistaa etäisyydet ja varoittaa.
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from .common import summarize_result

if TYPE_CHECKING:  # pragma: no cover
    from .simulator import Plan, Simulator, Step

VOL_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:m³|m3|kuutio\w*)")
POWER_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*kw\b")
TIERS_RE = re.compile(r"(\d)\s*(?:tasoa|tasoinen|tasolla|-tasoinen)")
TIERS_WORD_RE = re.compile(r"\b(yhden|yksi|kahden|kaksi|kolmen|kolme|neljän|neljä)\s*(?:tasoa|tasoinen|tasolla|-tasoinen)")
WORD_NUM = {"yhden": 1, "yksi": 1, "kahden": 2, "kaksi": 2, "kolmen": 3, "kolme": 3, "neljän": 4, "neljä": 4}
OPENING_ID = re.compile(r"\b([od]\d+)\b")
SIZE_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:x|\*)\s*(\d+(?:[.,]\d+)?)\s*(mm|cm|m)?(?![²2a-zäö])")
FINISH_WORDS = {"valkoinen": "valkoinen", "valkoiset": "valkoinen", "valkoisia": "valkoinen", "musta": "musta",
                "mustat": "musta", "mustia": "musta", "ruskea": "ruskea", "ruskeat": "ruskea",
                "harmaa": "harmaa", "harmaat": "harmaa"}
ITEM_LIMIT = 12
WALL_MARGIN_MM = 200.0
BENCH_DEPTH_MM = 600.0
CHIMNEY_GAP_MM = 700.0


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def _is_room_sauna(r: dict) -> bool:
    return "sauna" in f"{r.get('function') or ''} {r.get('name') or ''}".lower()


def describe(item: dict) -> str:
    bits = [f"{item.get('manufacturer') or '?'} {item.get('model') or item.get('id')}", f"id {item.get('id')}"]
    if item.get("power_kw") is not None:
        bits.append(f"{item['power_kw']:g} kW".replace(".", ","))
    if item.get("room_min_m3") is not None and item.get("room_max_m3") is not None:
        bits.append(f"saunan koko {item['room_min_m3']:g}–{item['room_max_m3']:g} m³".replace(".", ","))
    if item.get("width_mm") is not None and item.get("height_mm") is not None:
        bits.append(f"{item['width_mm']:g} × {item['height_mm']:g} mm")
    if item.get("status"):
        bits.append(f"tila: {item['status']}")
    price = item.get("price_eur")
    bits.append(f"julkinen vähittäishinta {price:.2f} €".replace(".", ",") if isinstance(price, (int, float))
                else "hintaa ei ole julkisesti tiedossa")
    return ", ".join(bits)


def search(sim: "Simulator", category: str, **filters: Any) -> tuple[list[dict], str | None]:
    """list_components työkalun kautta. Palauttaa (tuotteet, virheviesti). Kutsu kirjataan vuoron työkalukutsuihin."""
    from .simulator import Step
    args = {"category": category, **{k: v for k, v in filters.items() if v is not None}, "limit": ITEM_LIMIT}
    step = Step("list_components", args, f"komponenttihaku ({category})")
    res = sim.execute(step)
    sim.pre_calls.append({"name": step.name, "args": step.args, "ok": res["ok"],
                          "result_summary": summarize_result(res)})
    if not res["ok"]:
        return [], (res.get("error") or {}).get("message") or "haku epäonnistui"
    result = ((res.get("data") or {}).get("result")) or {}
    items = [i for i in (result.get("items") or []) if isinstance(i, dict) and i.get("id")]
    # varmennetut ensin, kirjaston järjestys muuten säilyy
    items.sort(key=lambda i: 0 if str(i.get("status") or "").startswith("verified") else 1)
    return items, None


def _alts(items: list[dict], chosen: dict, n: int = 3) -> str:
    rest = [i for i in items if i["id"] != chosen["id"]][:n]
    return ("Muita hakutuloksia: " + "; ".join(f"{i.get('manufacturer')} {i.get('model')} ({i['id']})" for i in rest)
            + ".") if rest else ""


def _no_match(what: str, err: str | None) -> "Plan":
    from .simulator import Plan
    if err:
        return Plan(reply=f"Komponenttihaku ei onnistunut: {err}")
    return Plan(reply=f"Komponenttikirjastosta ei löytynyt sopivaa tuotetta ({what}). Voin hakea uudelleen "
                      "toisilla rajauksilla, esimerkiksi ilman tehoa tai valmistajaa.")


def _find_sauna(sim: "Simulator") -> dict | None:
    rooms = sim.ctx.get("rooms") or []
    return next((r for r in rooms if _is_room_sauna(r)), None)


def _fixtures(sim: "Simulator", kind: str) -> list[dict]:
    return [f for f in sim.ctx.get("fixtures") or [] if f.get("kind") == kind]


def _need_room(sim: "Simulator") -> tuple[dict | None, "Plan | None"]:
    from .simulator import Plan
    room = _find_sauna(sim)
    if room is None or not room.get("bbox"):
        return None, Plan(reply="Suunnitelmassa ei ole saunahuonetta. Luo ensin huone, jonka käyttötarkoitus on "
                                "sauna (esim. \"suunnittele 40 m² mökki ja sauna\"), tai kerro sijainti.")
    return room, None


def handles(t: str) -> str | None:
    """Palauttaa lauseen tyypin tai None."""
    if re.search(r"\bpoist\w*", t) and re.search(r"kiuas|kiukaa|savupiip|laude|lauteit", t):
        return "remove_fixture"
    if re.search(r"\b(näytä|listaa|mitä|millaisia|haluan nähdä)\b", t) and re.search(r"ikkunamalli|ovimalli|"
                                                                                  r"ikkunat\b|ovet\b|kiukaat\b", t):
        return "browse"
    if TEMPLATE_BROWSE_RE.search(t) and not re.search(r"\b(poist|lisää)\w*", t):
        return "templates"
    if ROOF_MAT_RE.search(t):
        return "roof_material"
    if FINISH_RE.search(t) and re.search(r"sein|hirs|saunasuoja|valtti|supi|kuullot|petsa|tikkurila|pinta", t):
        return "finish"
    if re.search(r"vuorilauta|vuorilaudo|vuorilauda|peitelist|ikkunalauta|ikkunan puite", t):
        return "trim"
    if re.search(r"kiuas|kiukaa|kiukaan", t) and not re.search(r"savupiip", t):
        return "heater"
    if re.search(r"savupiip|piippu|piipun", t):
        return "chimney"
    if re.search(r"\blaude\w*|\blaut(?:e|ei)\w*", t):
        return "bench"
    if re.search(r"\b(vaihda|valitse|aseta|laita|vaihtaa)\b", t) and OPENING_ID.search(t) \
            and re.search(r"ikkun|\bov(i|en)\b|\bo\d|\bd\d", t) \
            and not re.search(r"leveys|leveyde|korkeu|kynnys|alareun|siirr", t):
        return "opening_product"
    return None


def plan(sim: "Simulator", t: str, kind: str) -> "Plan":
    return {"remove_fixture": _remove, "trim": _trim, "heater": _heater, "chimney": _chimney, "bench": _bench,
            "opening_product": _opening_product, "browse": _browse, "finish": _finish,
            "roof_material": _roof_material, "templates": browse_templates}[kind](sim, t)


# ------------------------------------------------------------------ kalusteet

def _remove(sim: "Simulator", t: str) -> "Plan":
    from .simulator import Plan, Step
    kind = "sauna_heater" if re.search(r"kiuas|kiukaa", t) else "chimney" if "piip" in t else "sauna_bench"
    name = {"sauna_heater": "kiuas", "chimney": "savupiippu", "sauna_bench": "laude"}[kind]
    fx = _fixtures(sim, kind)
    if not fx:
        return Plan(reply=f"Suunnitelmassa ei ole kalustetta tyyppiä {name}.")
    return Plan(steps=[Step("remove_fixture", {"fixture_id": f["id"]}, f"{name} {f['id']} poistettu") for f in fx],
                stop_on_error=False)


def _heater(sim: "Simulator", t: str) -> "Plan":
    from .simulator import Plan, Step
    if not sim.has("add_fixture"):
        return Plan(reply="Tätä en osaa vielä tehdä: kalustetyökalut eivät ole käytettävissä.")
    room, err_plan = _need_room(sim)
    vm = VOL_RE.search(t)
    volume = _num(vm.group(1)) if vm else (room or {}).get("volume_m3_approx")
    ktype = "wood" if re.search(r"puukiuas|puukäyttö|puulämmit|puu-?kiuas|puulla", t) else \
        "electric" if re.search(r"sähkökiuas|sähkö", t) else None
    pm = POWER_RE.search(t)
    items, err = search(sim, "sauna_heaters", type=ktype, room_volume_m3=volume,
                        min_power_kw=_num(pm.group(1)) if pm else None)
    if not items:
        what = ", ".join(x for x in (f"tyyppi {ktype}" if ktype else "", f"sauna {volume:g} m³".replace(".", ",")
                                     if volume else "") if x) or "kiuas"
        return _no_match(what, err)
    chosen = items[0]
    notes = [f"Valittu kiuas: {describe(chosen)}.", _alts(items, chosen)]
    if vm is None and volume is not None:
        notes.append(f"Saunan tilavuus on arvio (pinta-ala × seinäkorkeus): {volume:g} m³.".replace(".", ","))
    existing = _fixtures(sim, "sauna_heater")
    if existing:
        return Plan(steps=[Step("update_fixture", {"fixture_id": existing[0]["id"], "product_ref": chosen["id"]},
                                "kiukaan vaihto")], notes=[n for n in notes if n])
    if err_plan is not None:
        return err_plan
    x0, y0, x1, y1 = room["bbox"]
    w, d = chosen.get("width_mm"), chosen.get("depth_mm")
    if w is None or d is None:
        w, d = w or 600.0, d or 600.0
        notes.append("Kiukaan mitat puuttuvat kirjastosta (null); sijoituksessa käytettiin arvoa 600 mm.")
    if x1 - x0 < w + 2 * WALL_MARGIN_MM or y1 - y0 < d + 2 * WALL_MARGIN_MM:
        return Plan(reply=f"Kiuas ({w:.0f} × {d:.0f} mm) ei mahdu huoneeseen {room.get('name')} "
                          f"({x1 - x0:.0f} × {y1 - y0:.0f} mm) seinäväleineen.")
    args = {"kind": "sauna_heater", "product_ref": chosen["id"], "room_id": room.get("id"),
            "x_mm": round(x1 - WALL_MARGIN_MM - w / 2), "y_mm": round(y1 - WALL_MARGIN_MM - d / 2), "rotation_deg": 0}
    notes.append(f"Sijoitus: huoneen {room.get('name')} koillisnurkka, luukku etelään. Turvaetäisyydet tarkistaa "
                 "moottori; siirrä tai käännä tarvittaessa.")
    return Plan(steps=[Step("add_fixture", args, "kiuas")], notes=[n for n in notes if n])


def _chimney(sim: "Simulator", t: str) -> "Plan":
    from .simulator import Plan, Step
    if not sim.has("add_fixture"):
        return Plan(reply="Tätä en osaa vielä tehdä: kalustetyökalut eivät ole käytettävissä.")
    heaters = _fixtures(sim, "sauna_heater")
    room = _find_sauna(sim)
    items, err = search(sim, "chimneys")
    if not items:
        return _no_match("savupiippu", err)
    chosen = items[0]
    notes = [f"Valittu savupiippu: {describe(chosen)}.", _alts(items, chosen)]
    if not heaters:
        return Plan(reply=f"Suunnitelmassa ei ole kiuasta, jonka viereen savupiippu sijoitettaisiin. Lisää ensin "
                          f"kiuas (esim. \"lisää puukiuas saunaan\"). Hakutulos: {describe(chosen)}.")
    h = heaters[0]
    hx, hy = float(h.get("x_mm", 0)), float(h.get("y_mm", 0))
    dx = CHIMNEY_GAP_MM
    if room and room.get("bbox") and hx + dx > room["bbox"][2] - WALL_MARGIN_MM:
        dx = -CHIMNEY_GAP_MM
    args = {"kind": "chimney", "product_ref": chosen["id"], "x_mm": round(hx + dx), "y_mm": round(hy),
            "rotation_deg": 0}
    if h.get("room_id"):
        args["room_id"] = h["room_id"]
    notes.append(f"Sijoitus: {abs(dx):.0f} mm kiukaan {h['id']} {'itä' if dx > 0 else 'länsi'}puolelle (karkea ehdotus). "
                 "Savuhormin liitäntä ja palosuojaetäisyydet tarkistetaan moottorin varoituksista ja valmistajan "
                 "asennusohjeesta.")
    return Plan(steps=[Step("add_fixture", args, "savupiippu")], notes=[n for n in notes if n])


def _bench(sim: "Simulator", t: str) -> "Plan":
    from .simulator import Plan, Step
    if not sim.has("add_fixture"):
        return Plan(reply="Tätä en osaa vielä tehdä: kalustetyökalut eivät ole käytettävissä.")
    tm = TIERS_RE.search(t)
    wm = TIERS_WORD_RE.search(t)
    tiers = int(tm.group(1)) if tm else WORD_NUM[wm.group(1)] if wm else 2
    notes = [] if (tm or wm) else ["Tasojen määrää ei annettu; käytettiin oletusta 2."]
    existing = _fixtures(sim, "sauna_bench")
    if existing:
        return Plan(steps=[Step("update_fixture", {"fixture_id": existing[0]["id"], "params": {"tiers": tiers}},
                                "lauteiden tasot")], notes=notes)
    room, err_plan = _need_room(sim)
    if err_plan is not None:
        return err_plan
    x0, y0, x1, y1 = room["bbox"]
    length = min(2100.0, y1 - y0)
    if x1 - x0 < BENCH_DEPTH_MM or length < 800:
        return Plan(reply=f"Huone {room.get('name')} on liian pieni lauteille ({x1 - x0:.0f} × {y1 - y0:.0f} mm).")
    args = {"kind": "sauna_bench", "room_id": room.get("id"), "x_mm": round(x0 + BENCH_DEPTH_MM / 2),
            "y_mm": round(y0 + length / 2), "rotation_deg": 90,
            "params": {"length_mm": length, "depth_mm": BENCH_DEPTH_MM, "tiers": tiers}}
    notes.append(f"Parametriset lauteet (ei tuotetta): {tiers} tasoa, pituus {length:.0f} mm, syvyys "
                 f"{BENCH_DEPTH_MM:.0f} mm, länsiseinää vasten askelmat itään. Mitat ovat oletuksia; muokkaa niitä "
                 "pyynnöstä.")
    return Plan(steps=[Step("add_fixture", args, "lauteet")], notes=notes)


# ------------------------------------------------------------------ aukot

def _trim(sim: "Simulator", t: str) -> "Plan":
    from .simulator import Plan, Step
    if not sim.has("set_opening_trim"):
        return Plan(reply="Tätä en osaa vielä tehdä: työkalu set_opening_trim ei ole käytettävissä.")
    ops_ = sim.ctx.get("openings") or []
    if re.search(r"\bov\w*", t) and not re.search(r"ikkun|aukko|kaikki", t):
        sel = [o for o in ops_ if o.get("kind") == "door"]
    elif re.search(r"aukko|aukkoi|kaikkii", t):
        sel = list(ops_)
    else:
        sel = [o for o in ops_ if o.get("kind") == "window"]
    ids = [m.group(1).upper() for m in OPENING_ID.finditer(t)]
    if ids:
        sel = [o for o in ops_ if str(o.get("id", "")).upper() in ids]
    if not sel:
        return Plan(reply="Suunnitelmassa ei ole aukkoja, joille vuorilaudat voisi asettaa.")
    want_ext = not re.search(r"\bsisä\w*", t) or re.search(r"\bulko\w*", t)
    want_int = not re.search(r"\bulko\w*", t) or re.search(r"\bsisä\w*", t)
    finish = next((v for k, v in FINISH_WORDS.items() if re.search(rf"\b{k}", t)), None)
    ext = intr = None
    err = None
    if want_ext:
        its, err = search(sim, "trims", use="exterior")
        its = [i for i in its if not finish or finish in str(i.get("finish") or "").lower()] or (its if not finish else [])
        ext = its[0] if its else None
        if not ext:
            return _no_match("ulkovuorilauta" + (f", {finish}" if finish else ""), err)
    if want_int:
        its, err = search(sim, "trims", use="interior")
        its = [i for i in its if not finish or finish in str(i.get("finish") or "").lower()] or (its if not finish else [])
        intr = its[0] if its else None
        if not intr:
            return _no_match("sisävuorilauta" + (f", {finish}" if finish else ""), err)
    args_common = {k: v["id"] for k, v in (("exterior_ref", ext), ("interior_ref", intr)) if v}
    notes = [f"Ulkovuorilauta: {describe(ext)}." if ext else "", f"Sisävuorilauta: {describe(intr)}." if intr else ""]
    return Plan(steps=[Step("set_opening_trim", {"opening_id": o["id"], **args_common}, f"vuorilaudat {o['id']}")
                       for o in sel], notes=[n for n in notes if n], stop_on_error=False)


def _opening_product(sim: "Simulator", t: str) -> "Plan":
    from .simulator import Plan, Step
    if not sim.has("set_opening_product"):
        return Plan(reply="Tätä en osaa vielä tehdä: työkalu set_opening_product ei ole käytettävissä.")
    oid = OPENING_ID.search(t).group(1)
    op = sim.opening(oid)
    if op is None:
        return Plan(reply=f"Aukkoa {oid.upper()} ei löydy suunnitelmasta.")
    is_door = op.get("kind") == "door"
    category = "doors" if is_door else "windows"
    sm = SIZE_RE.search(t)
    width = height = None
    if sm:
        a, b, unit = _num(sm.group(1)), _num(sm.group(2)), sm.group(3)
        # 12x12 = moduulimitta (dm), 120x120 = cm, 1200x1200 = mm
        f = {"mm": 1, "cm": 10, "m": 1000}[unit] if unit else (100 if max(a, b) <= 30 else 10 if max(a, b) <= 300 else 1)
        width, height = a * f, b * f
    stop = {"vaihda", "valitse", "aseta", "laita", "ikkuna", "ikkunan", "ikkunaksi", "ikkunaa", "ovi", "oven", "oveksi",
            "mallia", "malliin", "tuote", "tuotteeseen", "kokoa", "koko", "ja", "sekä", "malli", "mallin"}
    words = [w for w in re.findall(r"[a-zäöå][\wäöå-]+", t) if w not in stop and not re.fullmatch(r"[od]\d+", w)
             and not re.fullmatch(r"\d.*", w)]
    manu_words = [w for w in words if len(w) >= 3]
    items: list[dict] = []
    err = None
    manu_used = None
    for w in manu_words or [None]:
        for cand in ([w, w[:-1], w[:-2]] if w else [None]):
            if cand is not None and len(cand) < 3:
                continue
            its, err = search(sim, category, manufacturer=cand, width_mm=width or op.get("width_mm"),
                              height_mm=height or op.get("height_mm"))
            if its:
                items, manu_used = its, cand
                break
        if items:
            break
    if not items:
        if manu_words and not err:
            # valmistajaa ei tunnistettu: kokohaku ilman valmistajaa
            items, err = search(sim, category, width_mm=width or op.get("width_mm"), height_mm=height or op.get("height_mm"))
            if items:
                return Plan(reply=f"Valmistajaa \"{manu_words[0]}\" ei löytynyt kirjastosta tälle koolle. Muita sopivia "
                                  "tuotteita: " + "; ".join(f"{i.get('manufacturer')} {i.get('model')} ({i['id']})"
                                                           for i in items[:4]) + ". Kerro, minkä valitaan.")
        return _no_match(f"{'ovi' if is_door else 'ikkuna'} "
                         f"{(width or op.get('width_mm') or 0):.0f} × {(height or op.get('height_mm') or 0):.0f} mm", err)
    chosen = items[0]
    notes = [f"Valittu tuote: {describe(chosen)}.", _alts(items, chosen)]
    args = {"opening_id": op["id"], "product_ref": chosen["id"], "resize": bool(sm)}
    return Plan(steps=[Step("set_opening_product", args, f"{'ovi' if is_door else 'ikkuna'} {op['id']}")],
                notes=[n for n in notes if n])


def _browse(sim: "Simulator", t: str) -> "Plan":
    from .simulator import Plan
    cat = "doors" if re.search(r"ovi|ovet", t) and "ikkun" not in t else "sauna_heaters" if "kiuas" in t or "kiukaat" in t \
        else "windows"
    items, err = search(sim, cat)
    if not items:
        return _no_match(cat, err)
    return Plan(reply="Kirjastosta löytyi: " + "; ".join(f"{i.get('manufacturer')} {i.get('model')} ({i['id']})"
                                                         for i in items[:8]) + ". Sano, minkä haluat käyttöön.")


# ------------------------------------------------------------------ pintakäsittely, kate ja pohjamallit

FINISH_RE = re.compile(r"maalaa|maalat\w*|kuullot\w*|valtti|tikkurila|petsa\w*|sävytä\w*|käsittele\w* \w*sein|"
                       r"supi\b|saunasuoja")
ROOF_MAT_RE = re.compile(r"peltikat|tiilikat|huopakat|kattohuopa|kattopelti|kattotiili|bitumikat|bitumihuopa|"
                         r"katemateri|kattomateriaal|konesaum|bitumilaatt|pellillä|tiilillä|huovalla|"
                         r"\b(?:pelti|tiili|huopa|huopa)kat")
TEMPLATE_BROWSE_RE = re.compile(r"pohjamall|saunamallit|mallipohj|mallikirjasto|piharakennusmall|"
                                r"(?<!ikkuna)(?<!ovi)(?<!kiuas)(?<!laude)(?<!ikkunan)(?<!oven)mallit\b|"
                                r"piharakennuksi|mitä malle\w*|millaisia malle\w*")
ROOF_TYPES = [(r"peltikat|kattopelti|pellillä|konesaum|\bpelti", "metal", "peltikate"),
              (r"tiilikat|kattotiili|tiilillä|\btiili", "tile", "tiilikate"),
              (r"huopakat|kattohuopa|huovalla|\bhuopa", "felt", "huopakate"),
              (r"bitumikat|bitumilaatt|bitumihuopa|kaarna", "shingle", "bitumikate")]
COLOR_STEMS = [(r"tiilenpun", "tiilenpun"), (r"tummanharm", "tummanharmaa"), (r"antrasiit", "antrasiitti"),
               (r"havunvihre", "havunvihre"), (r"tummanrusk", "tummanruskea"), (r"mustan?a?|musta[a-z]*", "musta"),
               (r"punai\w*|punaise\w*", "punai"), (r"harmaa\w*|harmaiks\w*", "harmaa"), (r"rusk\w*", "ruskea"),
               (r"vihre\w*|vihreä\w*", "vihre"), (r"valkoi\w*", "valkoinen"), (r"hopea\w*", "hopea"),
               (r"kupari\w*", "kupari")]


def color_in(t: str) -> str | None:
    for pat, stem in COLOR_STEMS:
        if re.search(pat, t):
            return stem
    return None


def _norm(s: str) -> str:
    return s.lower().replace("ä", "a").replace("ö", "o").replace("å", "a")


def _finish(sim: "Simulator", t: str) -> "Plan":
    from .simulator import Plan, Step
    if not sim.has("set_wall_finish"):
        return Plan(reply="Tätä en osaa vielä tehdä: työkalu set_wall_finish ei ole käytettävissä.")
    interior = bool(re.search(r"\bsisä\w*|saunasuoja|supi\b|löylyhuone", t)) and not re.search(r"\bulko\w*", t)
    cat = "interior_stain" if interior else "wall_stain"
    arg = "interior_stain_ref" if interior else "exterior_stain_ref"
    # sävy: "Valtti Color Mesi", "sävyllä Mesi", "Mesi-sävyllä"
    q = None
    m = re.search(r"(?:valtti(?:\s+(?:color|plus|extra|akvacolor))?|supi(?:\s+arctic)?(?:\s+saunasuoja)?|"
                  r"sävy(?:llä|n)?|värillä|väriksi|sävyksi)\s+([a-zäöå][\wäöå-]*)", t)
    if m and m.group(1) not in {"color", "sävyllä", "sävy", "seinät", "seinien", "seinä", "ulkoseinät", "sisäseinät"}:
        q = m.group(1)
    if q is None:
        m = re.search(r"([a-zäöå]+)[- ]sävy", t)
        q = m.group(1) if m else None
    manu = "Tikkurila" if re.search(r"valtti|tikkurila|supi", t) else None
    cands = [q] if q else []
    if q:
        cands += [q[:-1], q[:-2]]       # taivutus: Mesin → Mesi
    items: list[dict] = []
    err = None
    used = None
    for c in cands:
        if len(c) < 2:
            continue
        items, err = search(sim, "finishes", subcategory=cat, manufacturer=manu, color=c)
        if items:
            used = c
            break
    if not items and q is None:
        items, err = search(sim, "finishes", subcategory=cat, manufacturer=manu)
        names = ", ".join(f"{i.get('color_name')} ({i.get('model')})" for i in items[:10])
        return Plan(reply=("Mikä sävy? Kirjastosta löytyy esimerkiksi: " + names + ". Sano esim. \"maalaa seinät Valtti "
                           "Color Mesi\".") if items else "Kuullotteita ei löytynyt kirjastosta.")
    if not items:
        return _no_match(f"kuullote, sävy \"{q}\"", err)
    exact = [i for i in items if str(i.get("color_name") or "").lower() == (used or "")]
    models = [i for i in (exact or items) if str(i.get("model") or "").lower() in t]
    chosen = (models or exact or items)[0]
    notes = [f"Valittu kuullote: {chosen.get('manufacturer')} {chosen.get('model')} {chosen.get('color_code') or ''} "
             f"{chosen.get('color_name') or ''} (id {chosen['id']}, tila: {chosen.get('status')}). Näytön väri on "
             "suuntaa-antava: kuullote läpikuultaa, ja lopullinen sävy riippuu puusta ja pinnasta.".replace("  ", " ")]
    alts = _alts(items, chosen)
    if alts:
        notes.append(alts)
    return Plan(steps=[Step("set_wall_finish", {arg: chosen["id"]}, "sisäseinien kuullote" if interior
                            else "ulkoseinien kuullote")], notes=notes)


def _roof_material(sim: "Simulator", t: str) -> "Plan":
    from .simulator import Plan, Step
    if not sim.has("set_roof_material"):
        return Plan(reply="Tätä en osaa vielä tehdä: työkalu set_roof_material ei ole käytettävissä.")
    rtype, label = next(((ty, lb) for pat, ty, lb in ROOF_TYPES if re.search(pat, t)), (None, None))
    color = color_in(t)
    pitch = (sim.ctx.get("roof") or {}).get("pitch_deg")
    if (sim.ctx.get("roof") or {}).get("type") == "flat":
        pitch = 0
    notes: list[str] = []
    items, err = search(sim, "roofing", type=rtype, color=color, pitch_deg=pitch)
    if not items and pitch is not None:
        items, err = search(sim, "roofing", type=rtype, color=color)
        if items:
            notes.append(f"Yksikään haun tuote ei vahvasti sovi kattokaltevuuteen {pitch:g}° (kirjaston kaltevuusrajat "
                         "ovat tiedossa vain osalle); moottori tarkistaa kaltevuuden ja varoittaa.")
    if not items:
        return _no_match(f"{label or 'kate'}{', väri ' + color if color else ''}", err)
    chosen = items[0]
    args: dict[str, Any] = {"roof_material_ref": chosen["id"]}
    if color:
        cols = [c for c in chosen.get("colors") or [] if color in f"{c.get('code', '')} {c.get('name', '')}".lower()]
        if cols:
            args["color_code"] = cols[0]["code"]
            notes.append(f"Väri: {cols[0].get('name')} ({cols[0]['code']}); näyttöväri on likimääräinen"
                         + (" (hex-arvoa ei ole saatavilla)" if not cols[0].get("hex") else "") + ".")
        else:
            notes.append(f"Tuotteella ei ole väriä \"{color}\"; kate asetettiin ilman väriä.")
    notes.insert(0, f"Valittu kate: {describe(chosen)}.")
    alts = _alts(items, chosen)
    if alts:
        notes.append(alts)
    return Plan(steps=[Step("set_roof_material", args, label or "katemateriaali")], notes=notes)


def _templates(sim: "Simulator", category: str | None = None) -> tuple[list[dict], str | None]:
    from .simulator import Step
    args = {"category": category} if category else {}
    step = Step("list_templates", args, "pohjamallit")
    res = sim.execute(step)
    sim.pre_calls.append({"name": step.name, "args": step.args, "ok": res["ok"],
                          "result_summary": summarize_result(res)})
    if not res["ok"]:
        return [], (res.get("error") or {}).get("message") or "haku epäonnistui"
    return [i for i in ((res.get("data") or {}).get("result") or {}).get("items") or [] if i.get("id")], None


def _template_line(i: dict) -> str:
    pv = i.get("preview") or {}
    area = f", noin {pv['area_m2']:g} m²".replace(".", ",") if pv.get("area_m2") else ""
    return f"{i.get('name')} (id {i['id']}{area})"


def browse_templates(sim: "Simulator", t: str) -> "Plan":
    from .simulator import Plan
    if not sim.has("create_from_template") and "list_templates" not in sim.tools:
        return Plan(reply="Tätä en osaa vielä tehdä: pohjamallityökalut eivät ole käytettävissä.")
    cat = "sauna" if re.search(r"sauna", t) else "outbuilding" if re.search(r"piharakennu|aitta|vaja", t) else None
    items, err = _templates(sim, cat)
    if not items and cat:
        items, err = _templates(sim, None)
    if not items:
        return Plan(reply="Pohjamalleja ei löytynyt." if not err else f"Pohjamallien haku ei onnistunut: {err}")
    return Plan(reply="Pohjamallit: " + "; ".join(_template_line(i) for i in items) + ". Sano esim. \"aloita "
                      f"{items[0]['id']}-mallista\"; mallia voi muokata jälkeenpäin (mitat, aukot, katto, tuotteet).")


# Esisuodatin: list_templates-kutsu (ja sen tapahtumakirjaus) tehdään vain, jos lause vihjaa pohjamalliin.
# Varsinainen vastaavuus haetaan aina list_templates-tuloksesta, joten uudet mallit löytyvät sanalla "malli".
TEMPLATE_HINT_RE = re.compile(r"\bmalli\w*|mallista|rantasauna|pihasauna|saunamökki|saunamokki|saunarakennu|\baitta|"
                              r"vierasmaja|puuvaja|\bvaja\b|autotalli|työhuonemaja|toimistomaja|piharakennu")


def try_template(sim: "Simulator", t: str, min_score: int = 1) -> "Plan | None":
    """Palauttaa suunnitelman, jos lause pyytää pohjamallia nimeltä (tee/aloita/luo … <malli>); muuten None."""
    from .simulator import Plan, Step
    if "list_templates" not in sim.tools or not TEMPLATE_HINT_RE.search(t) \
            or not re.search(r"\b(tee|aloita|luo|rakenna|valitse|haluan|ota|tarvitsen|suunnittele|lisää)\b", t):
        return None
    before = len(sim.pre_calls)
    items, err = _templates(sim)
    nt = _norm(t)
    words = [w for w in re.findall(r"[a-z]{4,}", nt)]
    scored: list[tuple[int, dict]] = []
    for it in items:
        parts = {p for p in it["id"].split("-") if len(p) >= 4}
        nm = {w for w in re.findall(r"[a-z]{5,}", _norm(str(it.get("name") or ""))) if w not in
              {"pieni", "muotoinen", "pulpettikatolla", "toimisto"}}
        score = 0
        for p in parts | nm:
            stem = p[:-1] if len(p) >= 6 else p
            if any(w.startswith(stem) or (len(w) >= 4 and p.startswith(w)) for w in words):
                score += 2 if p in parts else 1
        if _norm(it["id"]) in nt:
            score += 3
        if score:
            scored.append((score, it))
    scored = [x for x in scored if x[0] >= min_score]
    if not scored:
        del sim.pre_calls[before:]     # ei pohjamallipyyntö: haku ei kuulu vuoron työkalukutsuihin
        return None
    scored.sort(key=lambda x: -x[0])
    top = [it for s, it in scored if s == scored[0][0]]
    if len(top) > 1:
        return Plan(reply="Tarkoititko jotain näistä pohjamalleista: " + "; ".join(_template_line(i) for i in top[:5])
                          + "? Sano mallin nimi tarkemmin.")
    tpl = top[0]
    if sim.ctx.get("has_building"):
        return Plan(reply=f"Suunnitelmassa on jo rakennus, ja pohjamalli ({_template_line(tpl)}) korvaisi sen kokonaan. "
                          "En korvaa olemassa olevaa suunnitelmaa chatissa: luo uusi projekti pohjamallista "
                          "(Uusi projekti → pohjamalli) tai vahvista korvaus käyttöliittymässä. Muokkaukset voi aina kumota.")
    args: dict[str, Any] = {"template_id": tpl["id"]}
    notes = []
    pn = set(tpl.get("param_names") or [])
    pm = PAIR_RE_LOCAL.search(t)
    if pm and {"width_mm", "depth_mm"} <= pn:
        a, b, unit = _num(pm.group(1)), _num(pm.group(2)), pm.group(3)
        f = {"mm": 1, "cm": 10, "m": 1000}[unit] if unit else (1000 if max(a, b) < 100 else 1)
        args["width_mm"], args["depth_mm"] = a * f, b * f
    elif pm:
        notes.append("Mallin mittoja ei voi antaa tällä tavalla; käytettiin mallin oletusmittoja.")
    if "heater_type" in pn:
        if re.search(r"sähkökiuas|sähkö", t):
            args["heater_type"] = "electric"
        elif re.search(r"puukiuas|puu(?:lla|kiuas)", t):
            args["heater_type"] = "wood"
    notes.append(f"Pohjamalli: {_template_line(tpl)}. Malli on muokattava luonnos; kiuas ja savupiippu valitaan "
                 "komponenttikirjastosta, ja mitat, aukot, katto ja tuotteet voi vaihtaa jälkeenpäin.")
    return Plan(steps=[Step("create_from_template", args, f"pohjamalli {tpl['id']}")], notes=notes)


PAIR_RE_LOCAL = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:x|\*)\s*(\d+(?:[.,]\d+)?)\s*(mm|cm|m)?(?![²2a-zäö])")
