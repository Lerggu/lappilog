/** Valmistajahakemiston suodatus (puhdas, testattu). Maa = toimitusmaa (ISO 3166-1 alpha-2, ships_to_countries); kieli = fi|sv|en|de. Ilmoittamaton maa/kieli ei täsmää suodatukseen. */
import type { MarketplaceManufacturer } from "@/types/phase5";

export const COUNTRY_OPTIONS = ["FI", "SE", "NO", "DE", "AT", "EE"] as const;

export function filterManufacturers(items: readonly MarketplaceManufacturer[], f: { country?: string; language?: string }): MarketplaceManufacturer[] {
  const c = f.country?.toUpperCase();
  const l = f.language?.toLowerCase();
  return items
    .filter((m) => (!c || m.ships_to_countries.some((x) => x.toUpperCase() === c)) && (!l || m.languages.some((x) => x.toLowerCase().split(/[-_]/)[0] === l)))
    .slice()
    .sort((a, b) => a.name.localeCompare(b.name));
}
