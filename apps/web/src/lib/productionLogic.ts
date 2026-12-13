/** Vaiheen 4 puhtaat apufunktiot (testattu): syyt, roolit, skannauksen tulkinta, tilanapit. */
import type { ClaimStatus, DeviationStatus, InspectionStatus, JobStatus, MachineKind, MemberRole, OrgKind, ReleaseReason, ScanResult, StepKind, StepStatus, CheckStatus } from "@/types";
import { ApiError } from "./api";

export const STAMP = "LUONNOS – ei valmistukseen";

/** Vapautusportin syykoodit suomeksi (docs/PRODUCTION.md). Portti on sama vapautukselle ja valmistustiedostoille; ei ohitusta. */
export const RELEASE_REASON_FI: Record<string, { title: string; help: string }> = {
  ORDER_NOT_CONFIRMED: { title: "Tilausta ei ole vahvistettu", help: "Vahvista tilaus Tilaukset-näkymässä (omistaja). Vahvistus vaatii hyväksytyn tarjouksen." },
  STALE: { title: "Suunnitelma on muuttunut tilauksen jälkeen", help: "Projektin nykyinen versio poikkeaa työn versiosta. Luo uusi tarjous, tilaus ja työ nykyisestä versiosta." },
  PRODUCTION_BLOCKED: { title: "Malli on tuotantoon estetty", help: "Nousukorkeudet, hirsisäännöt tai profiilitiedot ovat simuloituja tai vahvistamattomia. Esto poistuu vasta, kun valmistajan tiedot on vahvistettu; sitä ei voi ohittaa." },
  VALIDATION_NOT_APPROVED: { title: "Valmistusvalidointia ei ole ajettu ja hyväksytty", help: "Aja validointi Hyväksynnät-näkymässä; tuloksen statuksen on oltava läpäisty ja omistajan on hyväksyttävä se tälle versiolle." },
  APPROVAL_MISSING_STRUCTURAL: { title: "Rakennesuunnittelijan hyväksyntä puuttuu", help: "Pätevän rakennesuunnittelijan hyväksyntä kirjataan käsin (nimi ja pätevyys). Muutos suunnitelmaan mitätöi hyväksynnän." },
  APPROVAL_MISSING_MANUFACTURING: { title: "Valmistusteknisen hyväksyntä puuttuu", help: "Valmistusteknisen hyväksyntä kirjataan käsin. Muutos suunnitelmaan mitätöi hyväksynnän." },
  VALIDATION_MACHINE_CHANGED: { title: "Validoinnissa käytettyä konetta on muutettu", help: "Kone on muuttunut tai vahvistamaton validoinnin jälkeen (rajat, toiminnot, tila tai passiivinen). Aja validointi uudelleen Hyväksynnät-näkymässä ja hyväksy se." },
  SPECIES_MISSING: { title: "Puulajia ei ole valittu", help: "Valitse työlle puulaji (mänty, kuusi tai mikä tahansa) vapautuksen yhteydessä tai työn luonnissa. Ilman valintaa työ käyttäisi huomaamatta kaikkia puulajeja." },
  CUSTOMER_APPROVAL_MISSING: { title: "Asiakkaan hyväksymää tarjousta ei ole tälle versiolle", help: "Tarjouksen on oltava hyväksytty (accepted) samalle suunnitelman versiolle." },
};
export function releaseReasonText(r: ReleaseReason): { code: string; title: string; help: string; message: string } {
  const f = RELEASE_REASON_FI[r.code];
  return { code: r.code, title: f?.title ?? r.code, help: f?.help ?? "", message: r.message ?? "" };
}
/** PRODUCTION_BLOCKED-syyn sisäiset estosyyt (details.reasons[]). */
export function nestedBlockers(r: ReleaseReason): { code: string; message: string }[] {
  const d = r.details && typeof r.details === "object" ? (r.details as { reasons?: unknown }).reasons : undefined;
  if (!Array.isArray(d)) return [];
  return d.map((x) => (typeof x === "string" ? { code: "", message: x } : { code: String((x as { code?: string }).code ?? ""), message: String((x as { message?: string }).message ?? "") }));
}
/** Vapautuksen / viennin virhe → syylista (details.reasons[]). */
export function reasonsFromError(e: unknown): ReleaseReason[] {
  if (!(e instanceof ApiError)) return [];
  const d = e.detail && typeof e.detail === "object" ? (e.detail as { details?: { reasons?: unknown } }).details : undefined;
  const r = d?.reasons;
  if (!Array.isArray(r)) return [];
  return r.filter((x): x is ReleaseReason => !!x && typeof x === "object" && typeof (x as ReleaseReason).code === "string");
}

/** Valmistustiedostojen virhe → selkeä tilanne. */
export function manufacturingFilesOutcome(e: unknown): { kind: "not_implemented" | "gate" | "other"; text: string; reasons: ReleaseReason[] } {
  if (e instanceof ApiError && e.status === 501) return { kind: "not_implemented", text: "Konekohtaista vientiä ei ole vielä toteutettu. Portti on auki, mutta adapteria ei ole (konerajapintoja ei ole varmistettu).", reasons: [] };
  if (e instanceof ApiError && (e.code === "PRODUCTION_BLOCKED" || e.code === "RELEASE_BLOCKED" || e.code === "JOB_NOT_RELEASED")) {
    const reasons = reasonsFromError(e);
    const text = e.code === "JOB_NOT_RELEASED" ? "Työtä ei ole vapautettu, joten valmistustiedostoja ei voi muodostaa." : "Valmistustiedostojen vienti on estetty: vapautusportti on kiinni.";
    return { kind: "gate", text, reasons };
  }
  return { kind: "other", text: e instanceof Error ? e.message : "Tuntematon virhe", reasons: [] };
}

export const JOB_STATUS_FI: Record<JobStatus, string> = { draft: "Luonnos", released: "Vapautettu", in_progress: "Käynnissä", on_hold: "Pysäytetty", completed: "Valmis", cancelled: "Peruttu" };
export const STEP_STATUS_FI: Record<StepStatus, string> = { pending: "Odottaa", in_progress: "Käynnissä", done: "Valmis", skipped: "Ohitettu" };
export const STEP_FI: Record<StepKind, string> = { cutting: "Katkaisu", planing: "Höyläys", machining: "Työstö", quality: "Laadunvalvonta", packing: "Pakkaus", loading: "Lastaus" };
export const MACHINE_KIND_FI: Record<MachineKind, string> = { saw: "Katkaisusaha", planer: "Höylä", joinery_cnc: "Työstökeskus (CNC)", packing: "Pakkaus", other: "Muu" };
export const DEVIATION_STATUS_FI: Record<DeviationStatus, string> = { open: "Avoin", rework: "Uusintatyö", rejected: "Hylätty", resolved: "Ratkaistu" };
export const SEVERITY_FI = { minor: "Vähäinen", major: "Merkittävä", critical: "Kriittinen" } as const;
export const INSPECTION_FI: Record<InspectionStatus, string> = { passed: "Hyväksytty", failed: "Hylätty", tolerance_missing: "Toleranssi puuttuu", incomplete: "Keskeneräinen" };
export const CHECK_STATUS_FI: Record<CheckStatus, string> = { ok: "OK", failed: "Epäonnistui", unverified: "Vahvistamaton", manual: "Käsin kuitattava" };
export const CLAIM_STATUS_FI: Record<ClaimStatus, string> = { open: "Avoin", in_progress: "Käsittelyssä", resolved: "Ratkaistu", rejected: "Hylätty" };
export const MOVEMENT_FI: Record<string, string> = { receipt: "Vastaanotto", reserve: "Varaus", unreserve: "Varauksen purku", issue: "Otto", scrap: "Hylky", return_offcut: "Ylijäämän palautus" };
export const APPROVAL_KIND_FI = { structural: "Rakennesuunnittelijan hyväksyntä", manufacturing: "Valmistusteknisen hyväksyntä" } as const;
export const SPECIES_FI = { pine: "Mänty", spruce: "Kuusi", any: "Mikä tahansa" } as const;
export type JobSpecies = "pine" | "spruce" | "any";
export const JOB_SPECIES_OPTIONS: [JobSpecies, string][] = [["pine", "Mänty"], ["spruce", "Kuusi"], ["any", "Mikä tahansa (mänty tai kuusi)"]];
export const isJobSpecies = (v: string): v is JobSpecies => v === "pine" || v === "spruce" || v === "any";

export const TOLERANCE_MISSING_TEXT =
  "Toleranssit puuttuvat: Vaara ei ole vahvistanut mittatoleransseja (OQ-V-006). Mittaukset kirjataan ja poikkeamat lasketaan, mutta mittauksen hyväksymistä tai hylkäämistä ei voida päätellä automaattisesti. Päätös on tarkastajan.";

/** Rooli → oikeudet (docs/PRODUCTION.md "Luottamusrajat"). Tuotanto vain valmistajaorganisaatiolle. */
export interface ProdRights { read: boolean; field: boolean; edit: boolean; owner: boolean }
export function productionRights(kind: OrgKind | undefined, role: MemberRole | undefined): ProdRights {
  if (kind !== "manufacturer" || !role) return { read: false, field: false, edit: false, owner: false };
  const owner = role === "owner";
  const edit = owner || role === "designer";
  const field = edit || role === "production";
  return { read: field, field, edit, owner };
}

export type JobAction = "release" | "hold" | "cancel" | "complete";
export const JOB_ACTION_FI: Record<JobAction, string> = { release: "Vapauta työ", hold: "Pysäytä", cancel: "Peru työ", complete: "Merkitse valmiiksi" };
/** Työn siirtymät (tilakone): vain omistaja. */
export function jobActions(status: JobStatus, rights: ProdRights): JobAction[] {
  if (!rights.owner) return [];
  switch (status) {
    case "draft": return ["release", "cancel"];
    case "released": return ["hold", "cancel"];
    case "in_progress": return ["hold", "complete", "cancel"];
    case "on_hold": return ["release", "cancel"];
    default: return [];
  }
}
export const ACTION_NEEDS_NOTE: Record<JobAction, boolean> = { release: false, hold: true, cancel: true, complete: false };

/** Skannaus: vaiheet, joihin hirren voi kirjata edistymistä (kaikki vaiheet). Syöte: URL tai token → token. */
export function tokenFromCode(code: string): string {
  const t = code.trim();
  const m = t.match(/\/q\/([A-Za-z0-9_-]+)\/?(?:[?#].*)?$/);
  return m ? m[1] : t;
}
export const TOKEN_RE = /^[A-Za-z0-9_-]{6,64}$/;

/** Skannausvirheet suomeksi (409-koodit docs/API.md). */
export function scanErrorText(e: unknown): string {
  if (!(e instanceof ApiError)) return e instanceof Error ? e.message : "Tuntematon virhe";
  switch (e.code) {
    case "JOB_NOT_ACTIVE": return "Työtä ei ole vapautettu tai se ei ole käynnissä. Skannaus on mahdollista vasta, kun työ on vapautettu (vapautusportti).";
    case "STALE": return "Suunnitelma on muuttunut työn luonnin jälkeen. Työ on tarkistettava ennen skannausta.";
    case "PREVIOUS_STEP_MISSING": {
      const d = e.detail && typeof e.detail === "object" ? (e.detail as { details?: { missing_steps?: unknown } }).details : undefined;
      const miss = Array.isArray(d?.missing_steps) ? (d.missing_steps as string[]).map((s) => STEP_FI[s as StepKind] ?? s).join(", ") : "";
      return `Hirttä ei ole skannattu aiemmissa vaiheissa${miss ? `: ${miss}` : ""}.`;
    }
    case "OPEN_DEVIATION": return "Hirrellä on ratkaisematon poikkeama. Käsittele poikkeama ennen jatkamista.";
    case "INSPECTION_REQUIRED": return "Laadunvalvontavaihe vaatii kirjatun, ei-hylätyn tarkastuksen tälle hirrelle.";
    case "STEP_SKIPPED": return "Vaihe on ohitettu tässä työssä.";
    default: return e.status === 404 ? "Tunnistetta ei löydy. Tarkista tarra." : e.message;
  }
}
/** Skannauksen tulos → yhteenveto. */
export function scanSummary(r: ScanResult): { text: string; tone: "ok" | "dup" | "done" } {
  const where = `${STEP_FI[r.step] ?? r.step}: ${r.progress.done}/${r.progress.total}`;
  if (r.duplicate) return { text: `Jo skannattu (ei uutta kirjausta). ${where}`, tone: "dup" };
  if (r.step_status === "done") return { text: `Kirjattu. Vaihe valmis. ${where}`, tone: "done" };
  return { text: `Kirjattu. ${where}`, tone: "ok" };
}
export const pct = (done: number, total: number) => (total > 0 ? Math.round((done / total) * 100) : 0);

/** Arvioitu kesto tunteina ja minuutteina ("simuloitu"). */
export function fmtMinutes(m: number | null | undefined): string {
  if (m == null) return "–";
  const h = Math.floor(m / 60), r = Math.round(m % 60);
  return h ? `${h} h ${r} min` : `${r} min`;
}
export const fmtMm = (n: number | null | undefined) => (n == null ? "–" : `${n.toLocaleString("fi-FI")} mm`);
export const fmtKg = (n: number | null | undefined) => (n == null ? "puuttuu (tiheys tuntematon)" : `${n.toLocaleString("fi-FI")} kg`);

/** Hylkäysten ja ohitusten perustelu (≥ 3 merkkiä). */
export const noteOk = (s: string) => s.trim().length >= 3;

/** Varaston vastaanotto: validointi ennen lähetystä. */
export function receiveError(f: { id: string; length: string; qty: string }): string | null {
  if (!f.id.trim()) return "Anna aihion tai profiilin tunniste.";
  const l = Number(f.length), q = Number(f.qty);
  if (!Number.isInteger(l) || l < 100 || l > 30000) return "Pituuden on oltava kokonaisluku 100–30 000 mm.";
  if (!Number.isInteger(q) || q < 1 || q > 10000) return "Määrän on oltava kokonaisluku 1–10 000.";
  return null;
}
/** Sama lähetys → sama avain (estää tuplan, kun nappia painetaan uudelleen); uusi lomakeversio → uusi avain. */
export function newIdempotencyKey(): string {
  const c = typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  return `fe-${c}`;
}

/** Tarkastuslomake → API-rivit: tyhjät mittaukset jätetään pois (not_measured). */
export function inspectionItems(vals: Record<string, { expected?: string; measured?: string; ok?: boolean }>): { code: string; expected_mm?: number; measured_mm?: number; ok?: boolean }[] {
  const out: { code: string; expected_mm?: number; measured_mm?: number; ok?: boolean }[] = [];
  for (const [code, v] of Object.entries(vals)) {
    const row: { code: string; expected_mm?: number; measured_mm?: number; ok?: boolean } = { code };
    const nz = (s?: string) => (s != null && s.trim() !== "" && Number.isFinite(Number(s.replace(",", "."))) ? Number(s.replace(",", ".")) : undefined);
    const e = nz(v.expected), m = nz(v.measured);
    if (e !== undefined) row.expected_mm = e;
    if (m !== undefined) row.measured_mm = m;
    if (v.ok !== undefined) row.ok = v.ok;
    if (Object.keys(row).length > 1) out.push(row);
  }
  return out;
}

/** complete-toiminnon 409 TOLERANCES_UNACKNOWLEDGED → tarvitaan kuittaus (SEC-039). */
export const TOLERANCES_ACK_TEXT = "Valmistajan toleranssit puuttuvat; tarkastukset tehty ilman vahvistettuja toleransseja";
export const isTolerancesUnacknowledged = (e: unknown) => e instanceof ApiError && e.status === 409 && e.code === "TOLERANCES_UNACKNOWLEDGED";

/** start_step 409 PREVIOUS_STEP_MISSING suomeksi (BUG-045). */
export function stepStartErrorText(e: unknown): string | null {
  if (!(e instanceof ApiError) || e.code !== "PREVIOUS_STEP_MISSING") return null;
  const d = e.detail && typeof e.detail === "object" ? (e.detail as { details?: { missing_steps?: unknown } }).details : undefined;
  const miss = Array.isArray(d?.missing_steps) ? (d.missing_steps as string[]).map((s) => STEP_FI[s as StepKind] ?? s).join(", ") : "";
  return `Vaihetta ei voi aloittaa, koska aiempi vaihe puuttuu${miss ? `: ${miss}` : ""}. Aloita aiemmat vaiheet ensin.`;
}

/** Validoinnin MACHINE_KIND-tarkistus (BUG-035): selite. */
export const MACHINE_KIND_EXPLAIN = "Validointi vaatii työstökoneen (työstökeskus tai muu). Valittu kone on katkaisu-, höylä- tai pakkauskone, joten validointi ei voi läpäistä. Valitse työstökeskus (CNC) tai muu kone ja aja validointi uudelleen.";

/** Katkaisusuunnitelman huomautukset: varaston katkaisu (BUG-040). */
export function inventoryTruncatedText(max: number | null | undefined): string {
  return `Varastosaldo oli suurempi kuin laskennan yläraja${max != null ? ` (${max.toLocaleString("fi-FI")} kpl)` : ""}, joten suunnitelmassa käytettiin vain osaa varastopätkistä. Loput ostetaan uusina; suunnitelma voi ostaa enemmän kuin tarpeen.`;
}

/** labels.pdf: sivujen määrä, kun tarroja on yli rajan (SEC-040). */
export const LABELS_PDF_PAGE = 2000;
export function labelPdfPages(total: number | null | undefined, per = LABELS_PDF_PAGE): { offset: number; limit: number; label: string }[] {
  if (!total || total <= per) return [];
  const out: { offset: number; limit: number; label: string }[] = [];
  for (let o = 0; o < total; o += per) out.push({ offset: o, limit: per, label: `${o + 1}–${Math.min(o + per, total)}` });
  return out;
}

/** Reklamaation log_number 422 (BUG-043): hirsinumeron on oltava tilauksen tuotantotyön tarroissa tai tilatun version mallissa. */
export function logNumberError(e: unknown): string | null {
  if (!(e instanceof ApiError) || e.status !== 422) return null;
  const raw = JSON.stringify(e.detail ?? "") + e.message;
  if (!/log_number|hirsi/i.test(raw)) return null;
  return "Hirsinumeroa ei löydy tämän tilauksen hirsistä. Tarkista numero tarrasta tai jätä kenttä tyhjäksi.";
}
