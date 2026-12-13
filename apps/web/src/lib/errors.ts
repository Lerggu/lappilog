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

const isClear = (m: string) => !!m && !m.startsWith("Palvelinvirhe");

export function formatApiError(status: number, code: string, message: string, detail?: unknown): string {
  switch (code) {
    case "STALE":
      return `${message && !message.startsWith("Palvelinvirhe") ? message + " " : ""}Tiedot ovat vanhentuneet, koska malli on muuttunut. Lataa näkymä uudelleen.`;
    case "BUSY":
      return "Palvelin on kiireinen (raskas laskenta käynnissä). Yritä hetken kuluttua uudelleen.";
    case "INVALID_STATE":
      return `Toiminto ei ole sallittu kohteen nykyisessä tilassa.${message && !message.startsWith("Palvelinvirhe") ? " " + message : ""}`;
    case "EXAMPLE_PRICES":
      return "Tarjous sisältää esimerkkihintoja – ei sitova. Hyväksyntä vaatii erillisen vahvistuksen.";
    case "LIMIT":
      if (isClear(message) && message.length > 10) return `Raja saavutettu: ${message}`;
      return "Raja saavutettu: projektissa voi olla enintään 200 tarjousta. Poista tai korvaa vanhoja tarjouksia ennen uuden luontia.";
    case "EXPIRED":
      return "Tarjous on vanhentunut (voimassaolo päättynyt). Luo uusi tarjous tai uusi revisio.";
    case "PAYLOAD_TOO_LARGE":
      return "Lähetetty aineisto on liian suuri (413). Pienennä pyyntöä.";
    case "RATE_LIMITED":
      return `Liian monta pyyntöä lyhyessä ajassa (429). Odota hetki ja yritä uudelleen.${isClear(message) && message.length > 10 ? " " + message : ""}`;
    case "AI_QUOTA_EXCEEDED":
      return "AI-kiintiö on käytetty (429). Yritä myöhemmin uudelleen.";
    case "INVITATION_NOT_FOUND":
      return "Kutsua ei löydy. Tarkista linkki tai pyydä uusi kutsu.";
    case "INVITATION_EXPIRED":
      return "Kutsu on vanhentunut. Pyydä kutsujaa luomaan uusi kutsu.";
    case "INVITATION_USED":
      return "Kutsu on jo käytetty. Kirjaudu sisään tunnuksillasi.";
    case "INVITATION_REVOKED":
      return "Kutsu on peruttu. Pyydä kutsujaa luomaan uusi kutsu.";
    case "INVITATION_CANNOT_ACCEPT":
      return "Kutsua ei voi hyväksyä näillä tiedoilla. Jos osoitteella on jo tili, anna sen nykyinen salasana; muuten pyydä kutsujaa luomaan uusi kutsu.";
    case "ACCOUNT_IN_ORGANIZATION":
      return "Tämä tili kuuluu jo organisaatioon, joten kutsua ei voi liittää siihen. Käytä toista sähköpostiosoitetta tai pyydä kutsujaa korjaamaan kutsu.";
    case "ACCEPT_CONFLICT":
      return "Kutsun hyväksyntä osui samaan aikaan toisen hyväksynnän kanssa. Yritä hetken kuluttua uudelleen.";
    case "CUSTOMER_REQUIRED":
      return "Projekti on jaettu usealle asiakasorganisaatiolle. Valitse vastaanottaja.";
    case "NOT_IMPLEMENTED":
      return "Konekohtaista vientiä ei ole vielä toteutettu: koneen rajapintaa ei ole varmistettu, eikä adapteria ole.";
    case "RELEASE_BLOCKED":
      return "Vapautusportti on kiinni. Katso syyt luettelosta; porttia ei voi ohittaa.";
    case "IDEMPOTENCY_MISMATCH":
      return "Sama idempotenssiavain on jo käytetty eri sisällöllä, joten vastaanottoa ei kirjattu. Tarkista tiedot ja lähetä lomake uudelleen uudella avaimella.";
    case "PREVIOUS_STEP_MISSING":
      return "Vaihetta ei voi aloittaa: aiempien vaiheiden on oltava vähintään käynnissä (tai valmiita) ennen tätä vaihetta.";
    case "TOLERANCES_UNACKNOWLEDGED":
      return "Valmistajan toleranssit puuttuvat; tarkastukset on tehty ilman vahvistettuja toleransseja. Kuittaa tilanne ennen työn merkitsemistä valmiiksi.";
    case "SPECIES_MISSING":
      return "Työlle ei ole valittu puulajia. Valitse mänty, kuusi tai \"mikä tahansa\".";
    case "VALIDATION_MACHINE_CHANGED":
      return "Validoinnissa käytettyä konetta on muutettu tai sitä ei ole vahvistettu. Aja validointi uudelleen.";
    case "INSUFFICIENT_STOCK":
      return "Varastossa ei ole riittävästi vapaata saldoa.";
    case "NOT_DELIVERED":
      return "Reklamaation voi tehdä vasta, kun tilaus tai jokin sen toimitus on lähetetty tai toimitettu.";
    case "INVITE_LOCKED":
      return "Liian monta virheellistä yritystä. Kutsun hyväksyntä on lukittu hetkeksi (noin 15 min); yritä myöhemmin uudelleen.";
    case "NO_AGREEMENT":
      return "Jälleenmyyntisopimusta ei ole tai se ei ole voimassa tämän valmistajan kanssa. Tarjouspyyntöä ei voi lähettää.";
    case "NOT_SUPPORTED":
      return `Toimintoa ei tueta tälle projektille tai pyynnölle.${message && !message.startsWith("Palvelinvirhe") ? " " + message : ""}`;
    case "ALREADY_REQUESTED":
      return "Tästä projektista on jo avoin tarjouspyyntö.";
    case "ORDER_EXISTS":
      return "Tästä tarjouksesta on jo luotu tilaus.";
    case "PURCHASE_ORDER_EXISTS":
      return "Tilaukselle on jo hankintaluonnos.";
    case "PRODUCTION_BLOCKED":
      return "Tuotanto on estetty: suunnitelmassa on vahvistamattomia tai puuttuvia valmistajatietoja. Tilausta ei voi vahvistaa tai viedä tuotantoon ennen kuin tiedot on vahvistettu. Luonnostilaus on sallittu.";
    case "CONFIRM_REQUIRED":
      return "Toiminto vaatii erillisen vahvistuksen. Vahvista valinta ja yritä uudelleen.";
    case "PROJECT_HAS_ORDERS":
      return "Projektia ei voi poistaa, koska sillä on tilauksia.";
    case "FORBIDDEN":
      return message && !message.startsWith("Palvelinvirhe") ? message : "Sinulla ei ole oikeutta tähän toimintoon.";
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
