/** Komponenttikirjaston (docs/COMPONENTS.md, FINISHES_ROOFING.md) apufunktiot: puhtaita ja testattuja. Arvoja ei keksitä: puuttuva tieto näytetään puuttuvana. */
import { fmtNumber } from "@/i18n";

export type ComponentCategory =
  | "windows" | "doors" | "trims" | "chimneys" | "sauna_heaters" | "sauna_benches" | "finishes" | "roofing"
  | "wall_stain" | "interior_stain";

export const CATEGORY_LABEL: Record<string, string> = {
  windows: "Ikkunat", doors: "Ovet", trims: "Vuorilaudat", chimneys: "Savupiiput", sauna_heaters: "Kiukaat",
  sauna_benches: "Lauteet", finishes: "Kuullotteet", wall_stain: "Ulkokuullotteet", interior_stain: "Sisäkuullotteet", roofing: "Katteet",
};

/** Kirjaston rivi sellaisenaan (kentät vaihtelevat kategorioittain; puuttuva = null/undefined). */
export interface ComponentItem {
  id: string; manufacturer?: string | null; model?: string | null; category?: string | null; library_category?: string;
  source?: string | null; status?: string | null; price_eur?: number | null; price_status?: string | null; price_unit?: string | null;
  type?: string | null; use?: string | null; checked?: string | null;
  colors?: RoofColor[];
  /** BUG-031: status ei kata näitä puuttuvia kenttiä. */
  fields_missing?: string[];
  [k: string]: unknown;
}
export interface RoofColor { code: string; name?: string | null; hex?: string | null; hex_status?: string | null; color_family?: string | null }

export interface ComponentQuery {
  category?: ComponentCategory; type?: string; manufacturer?: string; status?: string; use?: string;
  min_power_kw?: number; max_power_kw?: number; room_volume_m3?: number; width_mm?: number; height_mm?: number;
  pitch_deg?: number; color?: string; limit?: number; offset?: number;
}
export interface ComponentPage {
  library: { version: string; digest: string };
  total: number; limit: number; offset: number; items: ComponentItem[];
}

/** Hakuparametrit URL:ksi: tyhjät/virheelliset pudotetaan, limit rajataan 1–200 ja offset ≥ 0 (docs/API.md). */
export function buildComponentQuery(q: ComponentQuery): string {
  const p = new URLSearchParams();
  const put = (k: string, v: unknown) => { if (v !== undefined && v !== null && v !== "" && !(typeof v === "number" && !Number.isFinite(v))) p.set(k, String(v)); };
  put("category", q.category);
  for (const k of ["type", "manufacturer", "status", "use", "color"] as const) { const v = q[k]; if (typeof v === "string" && v.trim()) put(k, v.trim()); }
  for (const k of ["min_power_kw", "max_power_kw", "room_volume_m3", "width_mm", "height_mm", "pitch_deg"] as const) {
    const v = q[k]; if (typeof v === "number" && v > 0) put(k, v);
  }
  put("limit", Math.min(200, Math.max(1, Math.floor(q.limit ?? 50))));
  put("offset", Math.max(0, Math.floor(q.offset ?? 0)));
  return p.toString();
}

/** Tuotteen statuksen suomenkielinen luokka (docs/COMPONENTS.md "Status-arvot"). */
export type StatusKind = "verified" | "guideline" | "unverified" | "missing";
export function statusKind(status: string | null | undefined): StatusKind {
  if (status === "verified" || status === "verified_from_source") return "verified";
  if (status === "guideline") return "guideline";
  if (status === "unverified") return "unverified";
  return "missing";
}
export const STATUS_LABEL: Record<StatusKind, string> = {
  verified: "vahvistettu", guideline: "ohjearvo", unverified: "vahvistamaton", missing: "puuttuu",
};
export const STATUS_HINT: Record<StatusKind, string> = {
  verified: "Arvo esiintyy julkisessa lähteessä; ihmisen tarkistus ennen tuotanto- tai tarjouskäyttöä.",
  guideline: "Yleinen mitoitusohje, ei tuotekohtainen valmistajatieto.",
  unverified: "Päätelty tuotenimestä tai osoitteesta; tuotesivua ei ole luettu.",
  missing: "Lähdettä ei löytynyt: mitat tulevat käyttäjältä.",
};

const nf = (n: number, d = 2) => fmtNumber(n, { maximumFractionDigits: d });

/** Julkinen vähittäishinta tai "hinta puuttuu". price_unit on lähteen yksikkö (l, m2, kpl, jm). */
export function priceLabel(it: Pick<ComponentItem, "price_eur" | "price_unit">): string {
  if (it.price_eur == null || !Number.isFinite(it.price_eur)) return "hinta puuttuu";
  const u = it.price_unit ? it.price_unit.replace("m2", "m²") : "kpl";
  return `${nf(it.price_eur)} €/${u}`;
}

const NO_VALUE = "–";
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const dims = (w: unknown, h: unknown, d?: unknown): string => {
  const a = [num(w), num(h), d === undefined ? null : num(d)];
  return a.every((x) => x === null) ? NO_VALUE : a.filter((x) => x !== null).map((x) => nf(x as number, 0)).join(" × ") + " mm";
};
const range = (r: unknown, unit: string): string | null =>
  Array.isArray(r) && r.length === 2 && r.every((x) => typeof x === "number") ? `${nf(r[0])}–${nf(r[1])} ${unit}` : null;

/** Keskeiset mitat ja ominaisuudet yhtenä rivinä (puuttuva arvo = "–", ei keksitä). */
export function keyDims(it: ComponentItem): string {
  const c = it.library_category ?? it.category ?? "";
  switch (c) {
    case "windows": case "window": case "doors": case "door": {
      const sr = it.size_range as { min_w?: number; max_w?: number; min_h?: number; max_h?: number } | null | undefined;
      if (num(it.width_mm) === null && sr) return `mittasarja ${nf(sr.min_w ?? 0, 0)}–${nf(sr.max_w ?? 0, 0)} × ${nf(sr.min_h ?? 0, 0)}–${nf(sr.max_h ?? 0, 0)} mm`;
      const u = num(it.u_value);
      return `${dims(it.width_mm, it.height_mm)}${u !== null ? ` · U ${nf(u)}` : ""}`;
    }
    case "trims": case "trim": return `${num(it.width_mm) !== null ? nf(it.width_mm as number, 0) : NO_VALUE} × ${num(it.thickness_mm) !== null ? nf(it.thickness_mm as number, 0) : NO_VALUE} mm${it.use ? ` · ${it.use === "exterior" ? "ulko" : it.use === "interior" ? "sisä" : "ulko/sisä"}` : ""}`;
    case "chimneys": case "chimney": {
      const dia = num(it.flue_diameter_mm), cl = num(it.clearance_combustible_mm);
      return `${dia !== null ? `Ø${nf(dia, 0)} mm hormi` : "hormi –"} · suojaetäisyys ${cl !== null ? `${nf(cl, 0)} mm` : NO_VALUE}`;
    }
    case "sauna_heaters": case "sauna_heater": {
      const kw = num(it.power_kw), lo = num(it.room_min_m3), hi = num(it.room_max_m3);
      const vol = lo !== null && hi !== null ? `${nf(lo, 0)}–${nf(hi, 0)} m³` : "tilavuus –";
      return `${it.type === "wood" ? "puu" : it.type === "electric" ? "sähkö" : "–"} · ${kw !== null ? `${nf(kw)} kW` : "kW –"} · ${vol} · ${dims(it.width_mm, it.depth_mm, it.height_mm)}`;
    }
    case "sauna_benches": case "sauna_bench": {
      const t = num(it.tiers);
      return `${it.parametric ? "parametrinen" : "elementti"} · ${t !== null ? `${t} tasoa` : "tasot –"} · syvyys ${num(it.depth_mm) !== null ? `${nf(it.depth_mm as number, 0)} mm` : NO_VALUE}`;
    }
    case "finishes": case "wall_stain": case "interior_stain": {
      const cov = range(it.coverage_range_m2_per_l, "m²/l") ?? (num(it.coverage_m2_per_l) !== null ? `${nf(it.coverage_m2_per_l as number)} m²/l` : null);
      return `${it.color_code ?? NO_VALUE} ${it.color_name ?? ""}`.trim() + ` · riittoisuus ${cov ?? NO_VALUE}`;
    }
    case "roofing": {
      const lo = num(it.min_pitch_deg), hi = num(it.max_pitch_deg);
      const pitch = lo === null ? "kaltevuus –" : `kaltevuus ${nf(lo, 1)}°${hi !== null ? `–${nf(hi, 1)}°` : "–"}`;
      return `${ROOF_TYPE_LABEL[String(it.type)] ?? "–"} · ${pitch}${num(it.weight_kg_m2) !== null ? ` · ${nf(it.weight_kg_m2 as number)} kg/m²` : ""}`;
    }
    default: return NO_VALUE;
  }
}

export const ROOF_TYPE_LABEL: Record<string, string> = { felt: "huopa", metal: "pelti", tile: "tiili", shingle: "bitumilaatta", other: "muu" };

// ---- Värit ----

export const HEX_RE = /^#[0-9a-fA-F]{6}$/;
/** Näyttöväripaletti, kun valmistaja ilmoittaa vain värinimen (color_family; docs/FINISHES_ROOFING.md). Neutraali, ei valmistajan arvo. */
export const FAMILY_PALETTE: Record<string, string> = {
  black: "#2b2d2f", grey: "#7c8287", red: "#8f3b2f", brown: "#5e4636", green: "#3f5a45", white: "#ecebe6", copper: "#a9643b", silver: "#aeb4b8",
};
export interface DisplayColor {
  /** CSS-väri laattaan; null = ei väriä (harmaa laatta + teksti). */
  color: string | null;
  /** from_hex = valmistajan hex; family = sovelluksen neutraali paletti; none = ei tietoa. */
  source: "hex" | "family" | "none";
  approximate: boolean;
  label: string;
}
/** Valitsee laatan värin: hex → color_family-paletti → ei väriä. approximate-merkintä näytetään erikseen. */
export function displayColor(c: { hex?: string | null; hex_status?: string | null; color_family?: string | null }): DisplayColor {
  if (c.hex && HEX_RE.test(c.hex)) {
    const approx = c.hex_status === "approximate";
    return { color: c.hex.toUpperCase(), source: "hex", approximate: approx, label: approx ? "likimääräinen väri (RR→RAL-muunnos)" : "valmistajan väriarvo" };
  }
  const fam = c.color_family ? FAMILY_PALETTE[c.color_family] : undefined;
  if (fam) return { color: fam, source: "family", approximate: true, label: `suuntaa-antava väri (${FAMILY_LABEL[c.color_family as string] ?? c.color_family}); valmistaja ei ilmoita väriarvoa` };
  return { color: null, source: "none", approximate: false, label: "väriarvoa ei ole" };
}
export const FAMILY_LABEL: Record<string, string> = { black: "musta", grey: "harmaa", red: "punainen", brown: "ruskea", green: "vihreä", white: "valkoinen", copper: "kupari", silver: "hopea" };

const hexToRgb = (h: string): [number, number, number] => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)) as [number, number, number];
const rgbToHex = (r: number[]) => "#" + r.map((v) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, "0")).join("");
/**
 * Kuullote puun päällä: läpikuultava sävytys, ei peittävä väri (puun oma väri näkyy läpi; sävy riippuu puun pinnasta).
 * Tulos = puu × (1−a) + keskiarvo(puu × sävy-kerroin, sävy) × a, a = 0,55. Havainnollinen likiarvo, ei fysikaalinen malli.
 */
export function stainBlend(baseHex: string, stainHex: string | null | undefined, alpha = 0.55): string {
  if (!stainHex || !HEX_RE.test(stainHex) || !HEX_RE.test(baseHex)) return baseHex;
  const b = hexToRgb(baseHex), s = hexToRgb(stainHex);
  // multiplikatiivinen osa (kuultava pigmentti) + lineaarinen osa, jotta vaalea sävy ei tummenna kohtuuttomasti
  const mult = b.map((v, i) => (v * s[i]) / 255 * 1.35);
  const mixed = b.map((v, i) => v * (1 - alpha) + (mult[i] * 0.5 + s[i] * 0.5) * alpha);
  return rgbToHex(mixed);
}

// ---- Pakkaukset ----
export function packsLabel(packs: { [k: string]: number }[] | undefined): string {
  if (!packs?.length) return "ei pakkausehdotusta";
  return packs.map((p) => `${nf(p.count ?? 0, 0)} × ${nf(p.size_l ?? 0, 3)} l`).join(" + ");
}

// ---- Suojaetäisyysalueet (2D) ----
export interface Pt { x: number; y: number }
export interface HeaterClearance { side: number | null; front: number | null; back: number | null }
/**
 * Kiukaan suojaetäisyysalue pohjassa: kalusteen paikallinen kehys (etu −y, kierto vastapäivään; docs/GEOMETRY_ENGINE.md).
 * w × d = pohjan paikalliset mitat. Palauttaa null, jos jokin etäisyys puuttuu (ei keksitä).
 */
export function clearanceZone(center: Pt, rotationDeg: number, w: number, d: number, c: HeaterClearance): Pt[] | null {
  if (c.side == null || c.front == null || c.back == null) return null;
  const loc: Pt[] = [
    { x: -w / 2 - c.side, y: -d / 2 - c.front }, { x: w / 2 + c.side, y: -d / 2 - c.front },
    { x: w / 2 + c.side, y: d / 2 + c.back }, { x: -w / 2 - c.side, y: d / 2 + c.back },
  ];
  const a = (rotationDeg * Math.PI) / 180, cs = Math.round(Math.cos(a)), sn = Math.round(Math.sin(a));
  return loc.map((p) => ({ x: center.x + p.x * cs - p.y * sn, y: center.y + p.x * sn + p.y * cs }));
}
/** Paikalliset mitat (w, d) pohjan ääriviivasta ja kierrosta. */
export function localSize(footprint: Pt[], rotationDeg: number): { w: number; d: number } {
  const xs = footprint.map((p) => p.x), ys = footprint.map((p) => p.y);
  const bw = Math.max(...xs) - Math.min(...xs), bh = Math.max(...ys) - Math.min(...ys);
  return rotationDeg % 180 === 0 ? { w: bw, d: bh } : { w: bh, d: bw };
}

// ---- Mallilomake ----
export interface TemplateParam {
  name: string; label: string; kind: "number" | "choice" | "profile"; default: number | string;
  min?: number; max?: number; unit?: string; choices?: string[] | string;
}
export interface TemplateInfo {
  id: string; name: string; description: string; category: string; defaults: Record<string, unknown>;
  params: TemplateParam[];
  preview: { area_m2: number; area_basis?: string; rooms: string[]; width_mm: number; depth_mm: number; shape: string; features: string[]; terrace_m2?: number };
}
export interface TemplatesResponse { total: number; items: TemplateInfo[]; unsupported: { id: string; name: string; reason: string }[] }

export const CHOICE_LABEL: Record<string, string> = {
  gable: "Harjakatto", shed: "Pulpettikatto", flat: "Tasakatto", wood: "Puukiuas", electric: "Sähkökiuas",
};
export const TEMPLATE_CATEGORY_LABEL: Record<string, string> = {
  sauna: "Sauna", outbuilding: "Piharakennus", cottage: "Mökki", garage: "Autotalli", storage: "Varasto", office: "Toimisto",
};

/** Yhden parametrin tarkistus ennen lähetystä (palvelin tarkistaa lopullisesti). Palauttaa virheviestin tai null. */
export function validateTemplateParam(p: TemplateParam, raw: string | number | undefined): string | null {
  if (p.kind !== "number") return null;
  if (raw === undefined || raw === "") return `${p.label}: anna arvo.`;
  const v = typeof raw === "number" ? raw : Number(String(raw).replace(",", "."));
  if (!Number.isFinite(v)) return `${p.label}: arvon on oltava luku.`;
  if (p.min !== undefined && v < p.min) return `${p.label}: vähintään ${nf(p.min, 1)} ${p.unit ?? ""}`.trim() + ".";
  if (p.max !== undefined && v > p.max) return `${p.label}: enintään ${nf(p.max, 1)} ${p.unit ?? ""}`.trim() + ".";
  return null;
}
export function validateTemplateForm(params: TemplateParam[], values: Record<string, string | number>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const p of params) { const e = validateTemplateParam(p, values[p.name]); if (e) out[p.name] = e; }
  return out;
}
/** template_params: vain oletuksesta poikkeavat arvot (luvut numeroina). */
export function buildTemplateParams(params: TemplateParam[], values: Record<string, string | number>): Record<string, number | string> {
  const out: Record<string, number | string> = {};
  for (const p of params) {
    const raw = values[p.name];
    if (raw === undefined || raw === "") continue;
    const v = p.kind === "number" ? Number(String(raw).replace(",", ".")) : String(raw);
    if (v !== p.default) out[p.name] = v;
  }
  return out;
}
export function defaultTemplateValues(t: TemplateInfo): Record<string, string | number> {
  return Object.fromEntries(t.params.map((p) => [p.name, p.default]));
}

/** Puuttuvien kenttien teksti (BUG-031): status ei kata näitä. Tyhjä lista → null. */
export function fieldsMissingText(item: Pick<ComponentItem, "fields_missing">): string | null {
  const f = item.fields_missing;
  return Array.isArray(f) && f.length ? `Puuttuu: ${f.join(", ")}` : null;
}
