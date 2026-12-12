/** API-virheiden suomenkieliset viestit (puhdas funktio, testattu). Palvelimen oma `message` käytetään, kun se on selkeä. */

export interface ValidationItem { loc?: unknown[]; msg?: string; code?: string; opening_id?: string; type?: string }

export function validationLines(detail: unknown, max = 4): string[] {
  const errs = detail && typeof detail === "object" ? (detail as { errors?: unknown }).errors : undefined;
  if (!Array.isArray(errs)) return [];
  return (errs as ValidationItem[]).slice(0, max).map((e) => {
    const where = Array.isArray(e.loc) ? e.loc.filter((p) => p !== "body").join(".") : "";
    const id = e.opening_id ? `aukko ${e.opening_id}` : where;
    return `${id ? `${id}: ` : ""}${e.msg ?? e.code ?? "virheellinen arvo"}`;
  });
}

export function formatApiError(status: number, code: string, message: string, detail?: unknown): string {
  switch (code) {
    case "STALE":
      return `${message && !message.startsWith("Palvelinvirhe") ? message + " " : ""}Tiedot ovat vanhentuneet, koska malli on muuttunut. Lataa näkymä uudelleen.`;
    case "BUSY":
      return "Palvelin on kiireinen (raskas laskenta käynnissä). Yritä hetken kuluttua uudelleen.";
    case "INVALID_STATE":
      return `Toiminto ei ole sallittu tarjouksen nykyisessä tilassa.${message && !message.startsWith("Palvelinvirhe") ? " " + message : ""}`;
    case "EXAMPLE_PRICES":
      return "Tarjous sisältää esimerkkihintoja – ei sitova. Hyväksyntä vaatii erillisen vahvistuksen.";
    case "LIMIT":
      return "Raja saavutettu: projektissa voi olla enintään 200 tarjousta. Poista tai korvaa vanhoja tarjouksia ennen uuden luontia.";
    case "EXPIRED":
      return "Tarjous on vanhentunut (voimassaolo päättynyt). Luo uusi tarjous tai uusi revisio.";
    case "PAYLOAD_TOO_LARGE":
      return "Lähetetty aineisto on liian suuri (413). Pienennä pyyntöä.";
    case "RATE_LIMITED":
      return `Liian monta pyyntöä lyhyessä ajassa (429). Odota hetki ja yritä uudelleen.`;
    case "AI_QUOTA_EXCEEDED":
      return "AI-kiintiö on käytetty (429). Yritä myöhemmin uudelleen.";
    case "VALIDATION_ERROR": {
      const lines = validationLines(detail);
      return lines.length && !lines.some((l) => message.includes(l)) ? `${message} (${lines.join("; ")})` : message;
    }
    default:
  }
  if (status === 413) return "Lähetetty aineisto on liian suuri (413). Pienennä pyyntöä.";
  if (status === 429) return "Liian monta pyyntöä (429). Odota hetki ja yritä uudelleen.";
  if (status === 503) return message && !message.startsWith("Palvelinvirhe") ? message : "Palvelu ei ole juuri nyt käytettävissä (503). Yritä hetken kuluttua uudelleen.";
  if (status === 409 && (!message || message.startsWith("Palvelinvirhe"))) return "Ristiriita: tiedot ovat muuttuneet. Lataa näkymä uudelleen.";
  return message;
}
