// Yhdistää Pydantic-skeemat yhdeksi skeemaksi ja generoi TypeScript-tyypit (ei päällekkäisiä tyyppejä).
import { compile } from "json-schema-to-typescript";
import { readFileSync, writeFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const dir = join(root, "schema");
const defs = {};
const props = {};
for (const f of readdirSync(dir).filter((x) => x.endsWith(".json") && x !== "combined.json")) {
  const name = f.replace(".json", "");
  const s = JSON.parse(readFileSync(join(dir, f), "utf8"));
  const { $defs = {}, ...rest } = s;
  Object.assign(defs, $defs);
  defs[name] = rest;
  props[name] = { $ref: `#/$defs/${name}` };
}
// Vastauksissa (serialisointi) kentät joilla on oletusarvo ovat aina mukana: merkitään pakollisiksi.
for (const d of Object.values(defs)) {
  if (!d.properties) continue;
  const req = new Set(d.required ?? []);
  for (const [k, v] of Object.entries(d.properties)) if ("default" in v) req.add(k);
  d.required = [...req];
}
const combined = {
  title: "ApiTypes",
  type: "object",
  additionalProperties: false,
  properties: props,
  required: Object.keys(props),
  $defs: defs,
};
const ts = await compile(combined, "ApiTypes", {
  additionalProperties: false,
  bannerComment:
    "/* GENEROITU TIEDOSTO – älä muokkaa käsin. Aja: npm run gen:types (lähde: engine/logengine/model.py) */",
  declareExternallyReferenced: true,
});
writeFileSync(join(root, "src/types/generated.ts"), ts);
console.log("src/types/generated.ts kirjoitettu");
