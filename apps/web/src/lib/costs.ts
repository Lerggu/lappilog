/** Kustannusrivi, jonka tuotteelta puuttuu hinta (moottori: kuvaus sisältää "hinta puuttuu", summa 0 €, ei esimerkkihinta). */
export function isMissingPriceLine(l: { description: string; total_eur: number; is_example_price?: boolean }): boolean {
  return /hinta puuttuu/i.test(l.description) && l.total_eur === 0;
}
