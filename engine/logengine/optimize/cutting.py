"""Katkaisuoptimointi: yksiulotteinen cutting stock -ongelma (OR-Tools CP-SAT + FFD-varmistus).

Determinismi: kiinteä siemen, yksi säie, aikaraja `max_deterministic_time` (ei seinäkelloa),
kaikki tasatilanteet ratkaistaan hirren id:llä. Sama syöte -> sama JSON.

Mittayksiköt: mm. Sisäinen laskenta kokonaislukuina yksikössä 0,01 mm (SCALE).
"""
from __future__ import annotations

from dataclasses import dataclass

from ortools.sat.python import cp_model

from ..library import profile as _profile, raw_material as _raw
from ..model import (
    CutPiece, CuttingParams, CuttingPlan, Issue, Library, Log, Severity, StockBar,
)
from .capacity import SCALE, bar_capacity_units, piece_units, stock_length_mm

PROJECT_SEP = "/"      # yhteisoptimoinnissa CutPiece.log_id = "<project_id>/<log_id>"
MM3_TO_M3 = 1e-9


@dataclass
class _Piece:
    id: str
    length: float
    number: int


# Kapasiteettilaskenta on yhteinen hirsien jatkoslogiikan kanssa (optimize/capacity.py, BUG-002).
_w = piece_units
_cap = bar_capacity_units


# ------------------------------------------------------------------ heuristiikat

def _ffd(pieces: list[_Piece], kerf: float, cap: int) -> list[list[_Piece]]:
    order = sorted(pieces, key=lambda p: (-p.length, p.id))
    bins: list[list[_Piece]] = []
    loads: list[int] = []
    for p in order:
        w = _w(p.length, kerf)
        for i, load in enumerate(loads):
            if load + w <= cap:
                bins[i].append(p)
                loads[i] += w
                break
        else:
            bins.append([p])
            loads.append(w)
    return bins


def _next_fit(pieces: list[_Piece], kerf: float, cap: int) -> int:
    """Baseline: naiivi peräkkäinen next-fit hirsinumerojärjestyksessä."""
    n, load = 0, None
    for p in sorted(pieces, key=lambda p: (p.number, p.id)):
        w = _w(p.length, kerf)
        if load is None or load + w > cap:
            n += 1
            load = w
        else:
            load += w
    return n


def _cpsat(pieces: list[_Piece], kerf: float, cap: int, ffd_bins: list[list[_Piece]],
           det_time: float) -> list[list[_Piece]] | None:
    """Pituusluokittain aggregoitu bin packing. Palauttaa parhaan löydetyn jaon tai None."""
    classes: dict[int, list[_Piece]] = {}
    for p in sorted(pieces, key=lambda p: (-p.length, p.id)):
        classes.setdefault(_w(p.length, kerf), []).append(p)
    ws = sorted(classes, reverse=True)
    total = sum(w * len(classes[w]) for w in ws)
    lb = -(-total // cap)
    nb = len(ffd_bins)
    if nb <= lb:
        return None
    m = cp_model.CpModel()
    n = {(k, b): m.NewIntVar(0, len(classes[w]), f"n{k}_{b}")
         for k, w in enumerate(ws) for b in range(nb)}
    used = [m.NewBoolVar(f"u{b}") for b in range(nb)]
    loads = [m.NewIntVar(0, cap, f"l{b}") for b in range(nb)]
    for k, w in enumerate(ws):
        m.Add(sum(n[k, b] for b in range(nb)) == len(classes[w]))
    for b in range(nb):
        m.Add(loads[b] == sum(ws[k] * n[k, b] for k in range(len(ws))))
        m.Add(loads[b] <= cap * used[b])
        if b + 1 < nb:
            m.Add(loads[b] >= loads[b + 1])   # symmetrian katkaisu
    m.Add(sum(used) >= lb)
    m.Minimize(sum(used))
    # vihje: FFD-ratkaisu
    for b in range(nb):
        cnt: dict[int, int] = {}
        for p in ffd_bins[b]:
            cnt[_w(p.length, kerf)] = cnt.get(_w(p.length, kerf), 0) + 1
        for k, w in enumerate(ws):
            m.AddHint(n[k, b], cnt.get(w, 0))
    s = cp_model.CpSolver()
    s.parameters.num_workers = 1
    s.parameters.random_seed = 1
    s.parameters.max_deterministic_time = det_time
    s.parameters.max_time_in_seconds = max(60.0, det_time * 20)   # vain turvaverkko
    s.parameters.cp_model_presolve = True
    st = s.Solve(m)
    if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    queues = {w: list(classes[w]) for w in ws}
    bins: list[list[_Piece]] = []
    for b in range(nb):
        cur: list[_Piece] = []
        for k, w in enumerate(ws):
            for _ in range(s.Value(n[k, b])):
                cur.append(queues[w].pop(0))
        if cur:
            bins.append(cur)
    if any(queues[w] for w in ws) or len(bins) >= nb:
        return None
    return bins


def _solve_group(pieces: list[_Piece], kerf: float, cap: int, time_limit_s: float) -> list[list[_Piece]]:
    ffd = _ffd(pieces, kerf, cap)
    res = _cpsat(pieces, kerf, cap, ffd, max(0.1, time_limit_s)) if len(ffd) > 1 else None
    return res if res is not None else ffd


# ------------------------------------------------------------------ pääfunktio

def _stock_length(params: CuttingParams, raw) -> float | None:
    return stock_length_mm(raw, params)


def optimize_cutting(
    logs: list[Log],
    library: Library,
    params: CuttingParams = CuttingParams(),
    bar_price_eur: dict[str, float] | None = None,
    time_limit_s: float = 5.0,
) -> CuttingPlan:
    """Katso docs/MATERIAL_OPTIMIZATION.md. `bar_price_eur`: raw_material_id -> hinta / aihio (tankko)."""
    issues: list[Issue] = []
    groups: dict[str, list[Log]] = {}
    for lg in sorted(logs, key=lambda l: (l.number, l.id)):
        groups.setdefault(lg.profile_id, []).append(lg)

    bars: list[StockBar] = []
    baseline_by_raw: dict[str, int] = {}
    bars_by_raw: dict[str, int] = {}
    nominal = 0.0
    placed_ids: set[str] = set()
    lengths_by_id: dict[str, float] = {}

    for prof_id in sorted(groups):
        glogs = groups[prof_id]
        try:
            prof = _profile(library, prof_id)
            raw = _raw(library, prof.raw_material_id)
        except KeyError as e:
            for lg in glogs:
                issues.append(Issue(code="UNKNOWN_PROFILE", severity=Severity.error,
                                    message=f"Tuntematon profiili tai aihio hirrelle {lg.id}: {e}", entity_id=lg.id))
            continue
        stock = _stock_length(params, raw)
        if not stock:
            issues.append(Issue(code="NO_STOCK_LENGTH", severity=Severity.error,
                                message=f"Aihiolle {raw.id} ei ole vakiopituutta.", entity_id=raw.id))
            continue
        cap = _cap(stock, params.end_allowance_mm)
        pieces: list[_Piece] = []
        for lg in glogs:
            if _w(lg.length_mm, params.kerf_mm) > cap:
                issues.append(Issue(
                    code="PIECE_TOO_LONG", severity=Severity.error,
                    message=(f"Hirsi {lg.id} ({lg.length_mm:.1f} mm) ei mahdu aihioon: suurin kappale "
                             f"{cap / SCALE - params.kerf_mm:.1f} mm (aihio {stock:.0f} − 2 × päätyvara "
                             f"{params.end_allowance_mm:g} − terä {params.kerf_mm:g} mm). Jatkos puuttuu; generoi malli "
                             "samoilla katkaisuparametreilla (generate_model(..., cutting=params)). "
                             "Hirsi puuttuu suunnitelmasta, ostomäärä on vajaa."),
                    entity_id=lg.id))
                continue
            pieces.append(_Piece(lg.id, lg.length_mm, lg.number))
            nominal += lg.volume_m3
            lengths_by_id[lg.id] = lg.length_mm
        if not pieces:
            continue
        area = raw.width_mm * raw.height_mm  # mm²
        bins = _solve_group(pieces, params.kerf_mm, cap, time_limit_s)
        # deterministinen järjestys
        bins = [sorted(b, key=lambda p: (-p.length, p.id)) for b in bins]
        bins.sort(key=lambda b: (-sum(_w(p.length, params.kerf_mm) for p in b), b[0].id))
        for i, b in enumerate(bins, 1):
            off = params.end_allowance_mm
            cps = []
            for p in b:
                cps.append(CutPiece(log_id=p.id, length_mm=p.length, offset_mm=off))
                off += p.length + params.kerf_mm
                placed_ids.add(p.id)
            waste = 2 * params.end_allowance_mm + len(b) * params.kerf_mm
            offcut = stock - waste - sum(p.length for p in b)
            offcut = max(offcut, 0.0)
            bars.append(StockBar(
                id=f"{raw.id}-{prof_id}-B{i:03d}", raw_material_id=raw.id, profile_id=prof_id,
                stock_length_mm=stock, pieces=cps, waste_mm=waste, offcut_mm=offcut,
                offcut_reusable=offcut >= params.min_reusable_offcut_mm))
        baseline_by_raw[raw.id] = baseline_by_raw.get(raw.id, 0) + _next_fit(pieces, params.kerf_mm, cap)
        bars_by_raw[raw.id] = bars_by_raw.get(raw.id, 0) + len(bins)

    purchased = reusable = nonreusable = kerf_allow = 0.0
    for b in bars:
        raw = _raw(library, b.raw_material_id)
        a = raw.width_mm * raw.height_mm * MM3_TO_M3
        purchased += a * b.stock_length_mm
        kerf_allow += a * b.waste_mm
        if b.offcut_reusable:
            reusable += a * b.offcut_mm
        else:
            nonreusable += a * b.offcut_mm
    waste_vol = kerf_allow + nonreusable

    baseline = sum(baseline_by_raw.values())
    savings_eur = savings_pct = None
    prices = bar_price_eur or {}
    if bars_by_raw and all(r in prices for r in bars_by_raw):
        base_cost = sum(baseline_by_raw[r] * prices[r] for r in bars_by_raw)
        savings_eur = sum((baseline_by_raw[r] - bars_by_raw[r]) * prices[r] for r in bars_by_raw)
        savings_pct = (100.0 * savings_eur / base_cost) if base_cost > 0 else None

    plan = CuttingPlan(
        params=params, bars=bars, purchased_volume_m3=purchased, nominal_volume_m3=nominal,
        actual_volume_m3=nominal, waste_volume_m3=waste_vol, reusable_offcut_volume_m3=reusable,
        baseline_bars=baseline, savings_eur=savings_eur, savings_pct=savings_pct, issues=issues)
    bal = material_balance(plan, logs, library)
    plan.issues.append(Issue(
        code="PLANING_LOSS", severity=Severity.info,
        message=(f"Höyläys-/muotoiluhukka {bal['planing_loss_m3']:.3f} m³ (aihion poikkileikkaus − valmis profiili) "
                 f"EI sisälly hukkaan waste_volume_m3 = {waste_vol:.3f} m³ (terä, päätyvarat, ei-hyödynnettävät "
                 f"jäännökset). Kokonaishukka = {bal['total_loss_m3']:.3f} m³ "
                 f"(ostettu {bal['purchased_m3']:.3f} − valmis {bal['nominal_m3']:.3f} − hyödynnettävä ylijäämä "
                 f"{bal['reusable_offcuts_m3']:.3f} m³).")))
    return plan


# ------------------------------------------------------------------ materiaalitase

def material_balance(plan: CuttingPlan, logs: list[Log], library: Library) -> dict[str, float]:
    """Materiaalitase (m³):
        purchased = pieces_raw + kerf_and_allowances + reusable_offcuts + non_reusable_offcuts
    sekä erikseen planing_loss = pieces_raw − nominal (höyläys/muotoilu, ei lisähukka tasevastaavuuteen) ja
    total_loss = kerf_and_allowances + non_reusable_offcuts + planing_loss = purchased − nominal − reusable.
    HUOM: CuttingPlan.waste_volume_m3 = kerf_and_allowances + non_reusable_offcuts (EI höyläystä).
    `logs` annetaan nimellistilavuuden hakua varten (id -> volume_m3; monessa projektissa avain prefiksoituna)."""
    vol = {l.id: l.volume_m3 for l in logs}
    pieces_raw = kerf = reus = nonre = purchased = nominal_placed = 0.0
    for b in plan.bars:
        raw = _raw(library, b.raw_material_id)
        a = raw.width_mm * raw.height_mm * MM3_TO_M3
        purchased += a * b.stock_length_mm
        pieces_raw += a * sum(p.length_mm for p in b.pieces)
        kerf += a * b.waste_mm
        if b.offcut_reusable:
            reus += a * b.offcut_mm
        else:
            nonre += a * b.offcut_mm
        nominal_placed += sum(vol.get(p.log_id, 0.0) for p in b.pieces)
    return {
        "purchased_m3": purchased, "pieces_raw_m3": pieces_raw, "kerf_and_allowances_m3": kerf,
        "reusable_offcuts_m3": reus, "non_reusable_offcuts_m3": nonre,
        "balance_residual_m3": purchased - (pieces_raw + kerf + reus + nonre),
        "nominal_m3": nominal_placed, "planing_loss_m3": pieces_raw - nominal_placed,
        # kokonaishukka = terä/päätyvarat + ei-hyödynnettävät jäännökset + höyläys
        #               = ostettu − valmis nimellinen − hyödynnettävä ylijäämä
        "total_loss_m3": kerf + nonre + (pieces_raw - nominal_placed),
    }


# ------------------------------------------------------------------ usean projektin yhteisoptimointi

def optimize_multi(
    projects: dict[str, list[Log]], library: Library, params: CuttingParams = CuttingParams(),
    bar_price_eur: dict[str, float] | None = None, time_limit_s: float = 5.0,
) -> tuple[CuttingPlan, dict[str, dict]]:
    """Yhteisoptimointi. Hirren id muutetaan muotoon '<project_id>/<log_id>'; hirsinumerojärjestys
    baselinessa: (number, project_id). Palauttaa (plan, allocation[project_id])."""
    combined: list[Log] = []
    for pid in sorted(projects):
        for lg in projects[pid]:
            combined.append(lg.model_copy(update={"id": f"{pid}{PROJECT_SEP}{lg.id}"}))
    plan = optimize_cutting(combined, library, params, bar_price_eur, time_limit_s)

    alloc: dict[str, dict] = {pid: {"pieces": 0, "bars_touched": 0, "purchased_share_m3": 0.0,
                                    "pieces_raw_m3": 0.0, "standalone_bars": 0} for pid in projects}
    for b in plan.bars:
        raw = _raw(library, b.raw_material_id)
        a = raw.width_mm * raw.height_mm * MM3_TO_M3
        used: dict[str, float] = {}
        for p in b.pieces:
            pid = p.log_id.split(PROJECT_SEP, 1)[0]
            used[pid] = used.get(pid, 0.0) + p.length_mm + params.kerf_mm
            alloc[pid]["pieces"] += 1
            alloc[pid]["pieces_raw_m3"] += a * p.length_mm
        tot = sum(used.values())
        for pid, u in used.items():
            alloc[pid]["bars_touched"] += 1
            alloc[pid]["purchased_share_m3"] += a * b.stock_length_mm * u / tot  # ylijäämä jaetaan käytön suhteessa
    for pid in sorted(projects):
        alone = optimize_cutting(projects[pid], library, params, None, time_limit_s)
        alloc[pid]["standalone_bars"] = len(alone.bars)
    return plan, alloc


# ------------------------------------------------------------------ ehdotukset

def suggest_adjustments(plan: CuttingPlan, logs: list[Log], library: Library,
                        params: CuttingParams = CuttingParams(), max_shorten_mm: float = 100.0,
                        step_mm: float = 10.0, max_suggestions: int = 20) -> list[dict]:
    """Ehdottaa hirsien lyhentämistä, jolla aihioita säästyy. Vain ehdotuksia: mitään ei toteuteta."""
    out: list[dict] = []
    groups: dict[str, list[Log]] = {}
    for lg in sorted(logs, key=lambda l: (l.number, l.id)):
        groups.setdefault(lg.profile_id, []).append(lg)
    cur_by_prof: dict[str, int] = {}
    for b in plan.bars:
        cur_by_prof[b.profile_id] = cur_by_prof.get(b.profile_id, 0) + 1
    for prof_id in sorted(groups):
        try:
            raw = _raw(library, _profile(library, prof_id).raw_material_id)
        except KeyError:
            continue
        stock = _stock_length(params, raw)
        if not stock or prof_id not in cur_by_prof:
            continue
        cap = _cap(stock, params.end_allowance_mm)
        base = [_Piece(l.id, l.length_mm, l.number) for l in groups[prof_id]
                if _w(l.length_mm, params.kerf_mm) <= cap]
        cur = cur_by_prof[prof_id]
        for i, p in enumerate(base):
            d = step_mm
            while d <= max_shorten_mm and p.length - d > 0:
                trial = base[:i] + [_Piece(p.id, p.length - d, p.number)] + base[i + 1:]
                if len(_ffd(trial, params.kerf_mm, cap)) < cur:
                    out.append({
                        "type": "shorten_log", "log_id": p.id, "profile_id": prof_id,
                        "current_length_mm": p.length, "new_length_mm": p.length - d,
                        "shorten_mm": d, "bars_saved": cur - len(_ffd(trial, params.kerf_mm, cap)),
                        "message": f"Hirren {p.id} lyhentäminen {d:.0f} mm säästäisi {cur - len(_ffd(trial, params.kerf_mm, cap))} aihion.",
                        "requires_approval": True})
                    break
                d += step_mm
    out.sort(key=lambda s: (s["shorten_mm"], -s["bars_saved"], s["log_id"]))
    return out[:max_suggestions]
