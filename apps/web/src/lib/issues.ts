import type { Issue } from "@/types";
import type { Selection } from "./store";
import { getLocale, lookup, t } from "@/i18n";

/** Moottorin issue-koodien selkokieliset otsikot ja korjausvihjeet (docs/GEOMETRY_ENGINE.md, issue-taulukot). Tekstit: messages/*.json, avaimet issue.<KOODI>.title / .hint. Palvelimen viesti näytetään aina rinnalla. */
export const ISSUE_CODES = ["HEATER_NOT_IN_SAUNA", "HEATER_ROOM_VOLUME", "HEATER_ROOM_HEIGHT", "HEATER_CLEARANCE", "HEATER_NO_CHIMNEY", "HEATER_CHIMNEY_FAR", "HEATER_FLUE_MISMATCH", "CHIMNEY_CLEARANCE", "CHIMNEY_HEIGHT_LOW", "CHIMNEY_HEIGHT_SIMULATED", "SAUNA_CEILING_ASSUMED", "BENCH_OUTSIDE_ROOM", "BENCH_HEATER_CLASH", "BENCH_HEATER_CLEARANCE", "BENCH_TIERS_INVALID", "BENCH_SHAPE_SIMPLIFIED", "FIXTURE_COLLIDES_WALL", "FIXTURE_OVERLAP", "FIXTURE_OUTSIDE_BUILDING", "FIXTURE_ROOM_UNKNOWN", "FIXTURE_PARAM_INVALID", "FIXTURE_PARAM_UNKNOWN", "FIXTURE_PRODUCT_REQUIRED", "FIXTURE_PRODUCT_KIND_MISMATCH", "OPENING_PRODUCT_SIZE_MISMATCH", "OPENING_PRODUCT_KIND_MISMATCH", "TRIM_REF_INVALID", "TRIM_OUTSIDE_WALL", "TRIM_OVERLAP", "TRIM_USE_MISMATCH", "TRIM_EXTERIOR_ON_INTERIOR_WALL", "ROOF_PITCH_MATERIAL", "ROOF_COLOR_UNKNOWN", "ROOF_COLOR_WITHOUT_MATERIAL", "ROOF_MATERIAL_NO_ROOF", "ROOF_COLOR_NOT_SELECTED", "ROOF_MAX_PITCH_UNKNOWN", "FINISH_REF_INVALID", "FINISH_USE_MISMATCH", "FINISH_COLOR_HEX_MISSING", "FINISH_QUANTITY_SIMULATED", "COMPONENT_UNKNOWN", "COMPONENT_DATA_MISSING", "COMPONENT_DATA_UNVERIFIED", "COMPONENT_DATA_GUIDELINE", "COMPONENT_PRICE_MISSING", "COMPONENT_LIBRARY_ISSUES", "STRUCTURE_SIZING_REQUIRED", "STRUCTURE_TRUSS_DESIGN_BY_MANUFACTURER", "SNOW_LOAD_UNKNOWN", "ROOF_STRUCTURE_NOT_DESIGNED", "STRUCTURE_SPAN_EXCEEDS_TABLE", "SITE_NOT_COMPLIANCE_CHECK", "SITE_BOUNDARY_MISSING", "SITE_BOUNDARY_INVALID", "SITE_BUILDING_AREA_INVALID", "SITE_FOOTPRINT_APPROXIMATE", "SITE_NO_MAIN_FOOTPRINT", "SITE_BUILDING_OUTLINE_INVALID", "SITE_BUILDING_OUTSIDE_BOUNDARY", "SITE_BUILDING_OUTSIDE_BUILDING_AREA", "SITE_BOUNDARY_DISTANCE_BELOW_MIN", "SITE_BUILDING_DISTANCE_BELOW_MIN", "SITE_FIRE_DISTANCE_BELOW_USER_VALUE", "SITE_BUILDINGS_OVERLAP", "SITE_FLOOR_AREA_EXCEEDS_RIGHTS", "SITE_FLOOR_AREA_PRELIMINARY", "SITE_MAX_FLOORS_EXCEEDED", "SITE_HEIGHT_EXCEEDS_LIMIT", "SITE_TERRAIN_HEIGHT_DIFFERENCE", "SITE_RULES_MISSING", "SITE_RULE_SOURCE_MISSING", "LOFT_LOW_HEADROOM", "LOFT_ACCESS_MISSING", "LOFT_RAILING_MISSING", "LOFT_JOIST_POCKETS_NOT_MACHINED", "LOFT_DEPTH_CLIPPED", "OPENING_IN_GABLE", "TERRACE_ROOF_LOW_CLEARANCE", "TERRACE_ROOF_EXTENSION_UNSUPPORTED", "FOUNDATION_SIZING_REQUIRED", "FOUNDATION_PRICE_MISSING"] as const;

function build(): Record<string, { title: string; hint?: string }> {
  const o = {} as Record<string, { title: string; hint?: string }>;
  for (const c of ISSUE_CODES) {
    Object.defineProperty(o, c, { enumerable: true, get: () => ({ title: t(`issue.${c}.title`), hint: lookup(`issue.${c}.hint`, getLocale()) != null ? t(`issue.${c}.hint`) : undefined }) });
  }
  return o;
}
/** Lazy: lukee tekstit nykyisellä kielellä jokaisella käyttökerralla. */
export const ISSUE_INFO = build();

export function issueTitle(i: Pick<Issue, "code">): string | null { return ISSUE_INFO[i.code]?.title ?? null; }
export function issueHint(i: Pick<Issue, "code">): string | null { return ISSUE_INFO[i.code]?.hint ?? null; }

/** Issuen kohde valinnaksi: FX = kaluste, O/D = aukko, W = seinä, R = huone, T = terassi. */
export function issueSelection(entityId: string | null | undefined): Selection {
  if (!entityId) return null;
  if (/^FX\d+/.test(entityId)) return { kind: "fixture", id: entityId };
  if (/^[OD]\d+$/.test(entityId)) return { kind: "opening", id: entityId };
  if (/^W\d+$/.test(entityId)) return { kind: "wall", id: entityId };
  if (/^R\d+$/.test(entityId)) return { kind: "room", id: entityId };
  if (/^T\d+$/.test(entityId)) return { kind: "terrace", id: entityId };
  if (/^(C|B)\d+$/.test(entityId) || /^RS-/.test(entityId)) return { kind: "member", id: entityId };
  return null;
}
