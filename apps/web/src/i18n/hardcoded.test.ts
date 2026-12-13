/**
 * Kovakoodatun suomen tunnistus (docs/PHASE5.md: kaikki käyttäjälle näkyvä teksti t()-kutsuilla, ei kovakoodattua suomea).
 *
 * Heuristiikka (TypeScript-kääntäjän AST, ei regexiä koko lähteelle):
 *  1. JSX-teksti: mikä tahansa kirjaimia sisältävä JSX-tekstisolmu on virhe (kaikki näkyvä teksti kulkee t()-kutsun kautta);
 *     yksiköt ja lyhenteet (mm, kg, OK, …) ovat sallittuja.
 *  2. Attribuutit title, placeholder, aria-label, alt, label sekä *Label-propsit: merkkijono, jossa on ääkkösiä tai yleisiä suomen sanoja.
 *  3. Muut merkkijono- ja mallikirjaimet .tsx-tiedostoissa ja lib/-hakemiston .ts-tiedostoissa: sama suomen heuristiikka
 *     (ääkköset tai yleinen suomen sana); koodin tunnisteet, vertailut, className jne. ohitetaan.
 *
 * Sallitut poikkeukset (tuotenimet, lähdeviitteet, tiedostonimet, esimerkkisyötteet) on lueteltu ALLOW-listassa perusteluineen.
 * Jokaisen poikkeuksen on osuttava johonkin (muuten lista vanhenee) – tämä testataan.
 */
import { describe, expect, it } from "vitest";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import ts from "typescript";

const ROOT = join(__dirname, "..");

interface Allow { file: string; text: RegExp; reason: string }
export const ALLOW: Allow[] = [
  // Ladattavien tiedostojen oletusnimet (tiedostonimi on tuotteen osa, ei käyttöliittymäteksti)
  { file: "components/Quotations.tsx", text: /^tarjous-/, reason: "Ladattavan PDF-tiedoston nimi" },
  { file: "components/sales/Portal.tsx", text: /^tarjous-/, reason: "Ladattavan PDF-tiedoston nimi" },
  { file: "components/StructurePanel.tsx", text: /^YM:n asetus 6\/16/, reason: "Lumikuorman lähdeviite tallennetaan malliin (lähdetieto, ei käyttöliittymäteksti)" },
];

const SKIP_JSX_TEXT = /^(mm|m|m²|m³|kN\/m²|kg|px|%|€|ID|QR|PDF|CSV|JSON|DXF|IFC|STEP|URL|W|kW|OK|min|h|v|rev|x|y|z|U)$/;
const VIS_ATTR = /^(title|placeholder|aria-label|alt|label)$/;
const SKIP_ATTR = /^(className|value|key|data-testid|type|id|name|href|htmlFor|style|d|fill|stroke|viewBox|points|transform|role|testId|autoComplete|inputMode|target|rel|method|src|accept)$/;
const FI_WORDS = /\b(ja|tai|ei|että|kaikki|valitse|tallenna|poista|lisää|uusi|luo|hae|näytä|tila|hinta|määrä|tilaus|tarjous|asiakas|hirsi|hirttä|seinä|ikkuna|ovi|katto|kerros|projekti|nimi|kuvaus|lähetä|peruuta|sulje|avaa|muokkaa|virhe|ladataan|valmis|odottaa|hyväksy|hylkää|puuttuu|vaatii|voi|kun|jos|mitään|työ|kone|tuote|varasto|toimitus|vapautus|kutsu|salasana|sähköposti|vain|sekä|ilman|mukaan|yhteensä|kpl|pv|puulaji|mänty|kuusi|kate|alv|veroton|lähde|luonnos|vahvista|vahvistettu|ylittää|hylätty|peruttu|kirjaa|kirjoita|kommentti|ensin|kirjattu|anna|ole|oltava)\b/i;
export const looksFinnish = (s: string) => /[äöåÄÖ]/.test(s) || FI_WORDS.test(s);
const hasWords = (s: string) => (s.match(/\p{L}/gu) ?? []).length >= 2;

function walk(dir: string, out: string[]) {
  for (const f of readdirSync(dir)) {
    const p = join(dir, f);
    if (statSync(p).isDirectory()) { if (f !== "node_modules") walk(p, out); }
    else if (/\.(ts|tsx)$/.test(f) && !/\.test\./.test(f) && !/generated\.ts$/.test(f)) out.push(p);
  }
}

export interface Finding { file: string; line: number; kind: string; text: string }

/** Etsii kovakoodattua suomea yhdestä lähdetiedostosta (jaettu testin ja omien testien kesken). */
export function findHardcoded(file: string, source: string): Finding[] {
  const isTsx = file.endsWith(".tsx");
  const sf = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, isTsx ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const out: Finding[] = [];
  const add = (n: ts.Node, kind: string, text: string) => out.push({ file, line: sf.getLineAndCharacterOfPosition(n.getStart()).line + 1, kind, text: text.replace(/\s+/g, " ").trim().slice(0, 80) });

  const skipCtx = (n: ts.Node): boolean => {
    const p = n.parent;
    if (!p) return false;
    if (ts.isImportDeclaration(p) || ts.isExportDeclaration(p) || ts.isLiteralTypeNode(p) || ts.isCaseClause(p) || ts.isEnumMember(p) || ts.isModuleDeclaration(p)) return true;
    if (ts.isElementAccessExpression(p) && p.argumentExpression === n) return true;
    if (ts.isPropertyAssignment(p) && p.name === n) return true;
    if (ts.isBinaryExpression(p) && /^[=!]==?$/.test(p.operatorToken.getText())) return true;
    if (ts.isJsxAttribute(p) && SKIP_ATTR.test(p.name.getText())) return true;
    if (ts.isJsxExpression(p) && ts.isJsxAttribute(p.parent) && SKIP_ATTR.test(p.parent.name.getText())) return true;
    if (ts.isCallExpression(p)) {
      const callee = p.expression.getText();
      // t("avain"), tmap("etuliite") ja tavalliset koodin apufunktiot
      if (/^(t|tr|tl|tx|tt|tmap|useState)$/.test(callee)) return true;
      if (/\.(get|set|has|includes|startsWith|endsWith|split|join|replace|getItem|setItem|add|delete|append|test|match|localeCompare|setAttribute)$/.test(callee)) return true;
    }
    return false;
  };

  const visit = (n: ts.Node) => {
    if (ts.isImportDeclaration(n)) return;
    if (isTsx && ts.isJsxText(n)) {
      const tx = n.getText().trim();
      if (tx && hasWords(tx) && !SKIP_JSX_TEXT.test(tx.replace(/^[\s·,;:()–-]+|[\s·,;:()–-]+$/g, ""))) add(n, "jsx-teksti", tx);
      return;
    }
    if (isTsx && ts.isJsxAttribute(n) && n.initializer && ts.isStringLiteral(n.initializer)) {
      const nm = n.name.getText();
      const v = n.initializer.text;
      if (!SKIP_ATTR.test(nm) && hasWords(v) && (VIS_ATTR.test(nm) || /Label$/.test(nm)) && (looksFinnish(v) || /\s/.test(v))) add(n, `attribuutti ${nm}`, v);
      else if (!SKIP_ATTR.test(nm) && looksFinnish(v)) add(n, `attribuutti ${nm}`, v);
      return;
    }
    if (ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n)) {
      if (!skipCtx(n) && hasWords(n.text) && looksFinnish(n.text) && !/^[\w.-]+$/.test(n.text)) add(n, "merkkijono", n.text);
      return;
    }
    if (ts.isTemplateExpression(n)) {
      if (!skipCtx(n)) {
        const text = [n.head.text, ...n.templateSpans.map((s) => s.literal.text)].join(" ");
        if (hasWords(text) && looksFinnish(text)) add(n, "mallikirjain", text);
      }
      n.templateSpans.forEach((s) => visit(s.expression));
      return;
    }
    ts.forEachChild(n, visit);
  };
  visit(sf);
  return out;
}

const isAllowed = (f: Finding, used: Set<Allow>) => {
  const rel = f.file;
  const hit = ALLOW.find((a) => rel.endsWith(a.file) && a.text.test(f.text));
  if (hit) used.add(hit);
  return !!hit;
};

function scanAll(filter: (rel: string) => boolean) {
  const files: string[] = [];
  walk(ROOT, files);
  const findings: Finding[] = [];
  for (const p of files) {
    const rel = relative(ROOT, p);
    if (!filter(rel)) continue;
    findings.push(...findHardcoded(rel, readFileSync(p, "utf8")));
  }
  return findings;
}

// Hakemistot, joissa suomenkielinen teksti on sallittua: sanastot itse ja i18n-moduuli (kielten nimet), testit rajattu pois tiedostonimellä.
const EXCLUDE = (rel: string) => /^(messages|i18n|fixtures|types)\//.test(rel);

describe("kovakoodattu suomi (docs/PHASE5.md)", () => {
  const used = new Set<Allow>();
  const findings = scanAll((rel) => !EXCLUDE(rel) && (rel.endsWith(".tsx") || rel.startsWith("lib/")));
  const remaining = findings.filter((f) => !isAllowed(f, used));

  it("ei kovakoodattua suomea JSX-tekstissä, näkyvissä attribuuteissa tai merkkijonoissa (käytä t())", () => {
    const report = remaining.map((f) => `${f.file}:${f.line} [${f.kind}] ${f.text}`);
    expect(report, "Siirrä teksti src/messages/*.json-sanastoihin ja käytä t(\"avain\"); aidot poikkeukset ALW-listaan perusteluineen").toEqual([]);
  });

  it("sallittujen poikkeusten lista ei sisällä vanhentuneita rivejä", () => {
    const stale = ALLOW.filter((a) => !used.has(a)).map((a) => `${a.file}: ${a.text}`);
    expect(stale).toEqual([]);
  });

  it("heuristiikka tunnistaa suomen JSX-tekstistä ja attribuuteista, mutta ei t()-kutsuja tai tunnisteita", () => {
    const bad = findHardcoded("x.tsx", `export const A = () => <div title="Poista rivi" aria-label="Sulje" className="px-2">Tallenna muutokset<input placeholder="Nimi" /></div>;`);
    expect(bad.map((b) => b.kind).sort()).toEqual(["attribuutti aria-label", "attribuutti placeholder", "attribuutti title", "jsx-teksti"].sort());
    const ok = findHardcoded("x.tsx", `export const A = () => <div title={t("a.b")} aria-label={tr("a.c")} className="flex gap-2" data-testid="save-btn">{t("a.d")} mm</div>;`);
    expect(ok).toEqual([]);
  });

  it("heuristiikka tunnistaa suomenkielisen merkkijonon koodissa mutta ei vertailuja tai tunnisteita", () => {
    const bad = findHardcoded("x.tsx", `export function f(s: string) { if (s === "mänty") return 1; return setErr("Kirjoita kommentti ensin."); }`);
    expect(bad.map((b) => b.text)).toEqual(["Kirjoita kommentti ensin."]);
  });
});
