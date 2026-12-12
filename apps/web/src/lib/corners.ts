/** Nurkkatyypit käyttöliittymää varten (docs/LOG_RULES.md "Nurkkatyypit", D-007).
 *  Kuvaukset noudattavat lähteitä; mitat ovat simuloituja eikä Vaara ole vahvistanut yhtäkään tyyppiä. */
import type { CornerType } from "@/types";

export interface CornerOption {
  id: CornerType;
  label: string;
  description: string;
  overhang: boolean;
}

export const CORNER_OPTIONS: CornerOption[] = [
  { id: "cross", label: "Ristinurkka (pitkänurkka)", overhang: true,
    description: "Perinteinen: hirsien päät jatkuvat nurkan yli (ulkonema)." },
  { id: "short", label: "Lyhytnurkka", overhang: false,
    description: "Päät eivät jatku nurkan yli; voidaan suojata nurkkalaudoin." },
  { id: "miter", label: "Jiirinurkka", overhang: false,
    description: "Tasanurkka 45° jiirillä; ulkonurkka usein listoitetaan." },
  { id: "dovetail", label: "Lohenpyrstönurkka", overhang: false,
    description: "Tasanurkka lohenpyrstösalvoksella; päätypuu jää näkyviin." },
  { id: "city", label: "Citynurkka", overhang: false,
    description: "Moderni tasanurkka, liitos piilossa rakenteen sisällä." },
];

export const cornerLabel = (id: CornerType): string => CORNER_OPTIONS.find((o) => o.id === id)?.label ?? id;

/** Pohjakuvan kaaviokuva (viewBox 0 0 40 40): vaakaseinä alhaalla, pystyseinä vasemmalla, ulkonurkka vasemmalla alhaalla.
 *  Seinän paksuus 8. Palauttaa täytettävät monikulmiot sekä viivat (katkoviiva = piilossa oleva liitos). */
export interface CornerGlyph {
  fills: { points: string; tone: "a" | "b" }[];
  lines: { d: string; dashed?: boolean }[];
}

const rect = (x: number, y: number, w: number, h: number) => `${x},${y} ${x + w},${y} ${x + w},${y + h} ${x},${y + h}`;

export function cornerGlyph(id: CornerType): CornerGlyph {
  switch (id) {
    case "cross":
      return { fills: [{ points: rect(0, 28, 40, 8), tone: "a" }, { points: rect(4, 0, 8, 40), tone: "b" }], lines: [] };
    case "short":
      return { fills: [{ points: rect(12, 28, 28, 8), tone: "a" }, { points: rect(4, 0, 8, 36), tone: "b" }], lines: [] };
    case "miter":
      return {
        fills: [{ points: "4,36 40,36 40,28 12,28", tone: "a" }, { points: "4,36 4,0 12,0 12,28", tone: "b" }],
        lines: [{ d: "M4 36 L12 28" }],
      };
    case "dovetail":
      return {
        fills: [{ points: rect(4, 0, 8, 36), tone: "b" }, { points: rect(12, 28, 28, 8), tone: "a" },
          { points: "12,30 4,28.5 4,35.5 12,34", tone: "a" }],
        lines: [],
      };
    case "city":
      return {
        fills: [{ points: "4,36 40,36 40,28 12,28 12,0 4,0", tone: "b" }],
        lines: [{ d: "M12 28 L8 30 L8 34 L12 32", dashed: true }, { d: "M2 0 L2 38 L40 38" }],
      };
    default:
      return { fills: [], lines: [] };
  }
}
