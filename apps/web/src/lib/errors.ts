/** API-virheiden viestit valitulla kielellä (puhdas funktio, testattu; tekstit: messages/*.json, avaimet err.*). Palvelimen oma `message` käytetään, kun se on selkeä. */
import { DICTS, LOCALES, t } from "@/i18n";

export interface ValidationItem { loc?: unknown[]; msg?: string; code?: string; opening_id?: string; type?: string }

export function validationLines(detail: unknown, max = 4): string[] {
  const errs = detail && typeof detail === "object" ? (detail as { errors?: unknown }).errors : undefined;
  if (!Array.isArray(errs)) return [];
  return (errs as ValidationItem[]).slice(0, max).map((e) => {
    const where = Array.isArray(e.loc) ? e.loc.filter((p) => p !== "body").join(".") : "";
    const id = e.opening_id ? t("err.opening", { id: e.opening_id }) : where;
    return `${id ? `${id}: ` : ""}${e.msg ?? e.code ?? t("err.invalid_value")}`;
  });
}

/** Yleinen oletusviesti ("Palvelinvirhe (500)") missä tahansa kielessä: ei näytetä sellaisenaan, jos tarkempi teksti on tarjolla. */
const GENERIC_PREFIXES = LOCALES.map((l) => DICTS[l].messages["err.server_prefix"]);
const isGeneric = (m: string) => GENERIC_PREFIXES.some((p) => m.startsWith(p));
const isClear = (m: string) => !!m && !isGeneric(m);

export function formatApiError(status: number, code: string, message: string, detail?: unknown): string {
  switch (code) {
    case "STALE":
      return `${isClear(message) ? message + " " : ""}${t("err.STALE")}`;
    case "BUSY":
      return t("err.BUSY");
    case "INVALID_STATE":
      return `${t("err.INVALID_STATE")}${isClear(message) ? " " + message : ""}`;
    case "EXAMPLE_PRICES":
      return t("err.EXAMPLE_PRICES");
    case "LIMIT":
      if (isClear(message) && message.length > 10) return t("err.LIMIT", { message });
      return t("err.LIMIT_default");
    case "EXPIRED":
      return t("err.EXPIRED");
    case "PAYLOAD_TOO_LARGE":
      return t("err.PAYLOAD_TOO_LARGE");
    case "RATE_LIMITED":
      return `${t("err.RATE_LIMITED")}${isClear(message) && message.length > 10 ? " " + message : ""}`;
    case "AI_QUOTA_EXCEEDED":
      return t("err.AI_QUOTA_EXCEEDED");
    case "INVITATION_NOT_FOUND":
      return t("err.INVITATION_NOT_FOUND");
    case "INVITATION_EXPIRED":
      return t("err.INVITATION_EXPIRED");
    case "INVITATION_USED":
      return t("err.INVITATION_USED");
    case "INVITATION_REVOKED":
      return t("err.INVITATION_REVOKED");
    case "INVITATION_CANNOT_ACCEPT":
      return t("err.INVITATION_CANNOT_ACCEPT");
    case "ACCOUNT_IN_ORGANIZATION":
      return t("err.ACCOUNT_IN_ORGANIZATION");
    case "ACCEPT_CONFLICT":
      return t("err.ACCEPT_CONFLICT");
    case "CUSTOMER_REQUIRED":
      return t("err.CUSTOMER_REQUIRED");
    case "NOT_IMPLEMENTED":
      return t("err.NOT_IMPLEMENTED");
    case "RELEASE_BLOCKED":
      return t("err.RELEASE_BLOCKED");
    case "IDEMPOTENCY_MISMATCH":
      return t("err.IDEMPOTENCY_MISMATCH");
    case "PREVIOUS_STEP_MISSING":
      return t("err.PREVIOUS_STEP_MISSING");
    case "TOLERANCES_UNACKNOWLEDGED":
      return t("err.TOLERANCES_UNACKNOWLEDGED");
    case "SPECIES_MISSING":
      return t("err.SPECIES_MISSING");
    case "VALIDATION_MACHINE_CHANGED":
      return t("err.VALIDATION_MACHINE_CHANGED");
    case "INSUFFICIENT_STOCK":
      return t("err.INSUFFICIENT_STOCK");
    case "NOT_DELIVERED":
      return t("err.NOT_DELIVERED");
    case "INVITE_LOCKED":
      return t("err.INVITE_LOCKED");
    case "NO_AGREEMENT":
      return t("err.NO_AGREEMENT");
    case "NOT_SUPPORTED":
      return `${t("err.NOT_SUPPORTED")}${isClear(message) ? " " + message : ""}`;
    case "ALREADY_REQUESTED":
      return t("err.ALREADY_REQUESTED");
    case "ORDER_EXISTS":
      return t("err.ORDER_EXISTS");
    case "PURCHASE_ORDER_EXISTS":
      return t("err.PURCHASE_ORDER_EXISTS");
    case "PRODUCTION_BLOCKED":
      return t("err.PRODUCTION_BLOCKED");
    case "CONFIRM_REQUIRED":
      return t("err.CONFIRM_REQUIRED");
    case "PROJECT_HAS_ORDERS":
      return t("err.PROJECT_HAS_ORDERS");
    case "FORBIDDEN":
      return isClear(message) ? message : t("err.FORBIDDEN");
    case "UNSUPPORTED_LANGUAGE":
      return t("err.UNSUPPORTED_LANGUAGE");
    case "UNSUPPORTED_COUNTRY":
      return t("err.UNSUPPORTED_COUNTRY");
    case "INVALID_COLOR":
      return t("err.INVALID_COLOR");
    case "INVALID_ORIGIN":
      return t("err.INVALID_ORIGIN");
    case "DOMAIN_TAKEN":
      return t("err.DOMAIN_TAKEN");
    case "BRAND_NOT_FOUND":
      return t("err.BRAND_NOT_FOUND");
    case "VALIDATION_ERROR": {
      const lines = validationLines(detail);
      return lines.length && !lines.some((l) => message.includes(l)) ? `${message} (${lines.join("; ")})` : message;
    }
    default:
  }
  if (status === 413) return t("err.413");
  if (status === 429) return t("err.429");
  if (status === 503) return isClear(message) ? message : t("err.503");
  if (status === 409 && (!message || isGeneric(message))) return t("err.409");
  return message;
}
