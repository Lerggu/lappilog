// Kopioi moottorin kultafixture (testirakennus §17) käyttöliittymän fixtureksi, jos se on olemassa.
import { existsSync, copyFileSync, writeFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { execFileSync } from "node:child_process";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const repo = join(root, "../..");
const src = join(repo, "engine/tests/golden/test_building_model.json");
const dst = join(root, "src/fixtures/test_building_model.json");
if (!existsSync(src)) {
  console.log("Kultafixturea ei vielä ole (engine/tests/golden/test_building_model.json); käytetään pientä esittelyfixturea.");
  process.exit(0);
}
copyFileSync(src, dst);
const specPath = join(root, "src/fixtures/test_building_spec.json");
try {
  const py = join(repo, "engine/.venv/bin/python");
  const spec = execFileSync(py, ["-c", "from logengine.fixtures import test_building as t; print(t().model_dump_json())"], { cwd: join(repo, "engine"), encoding: "utf8" });
  writeFileSync(specPath, JSON.stringify(JSON.parse(spec), null, 1) + "\n");
} catch (e) {
  console.warn("Testirakennuksen speksiä ei saatu moottorista:", e.message);
}
try {
  const py2 = join(repo, "engine/.venv/bin/python");
  execFileSync(py2, [join(root, "scripts/make-l-fixture.py")], { cwd: join(repo, "engine"), encoding: "utf8", stdio: "inherit" });
} catch (e) {
  console.warn("L-fixturea ei saatu moottorista:", e.message);
}
const hasSpec = existsSync(specPath);
const ts = `// GENEROITU: npm run fixtures:sync
import golden from "./test_building_model.json";
${hasSpec ? 'import spec from "./test_building_spec.json";' : "const spec = null;"}
export const realFixture: { golden: unknown; spec: unknown } | null = { golden, spec };
`;
writeFileSync(join(root, "src/fixtures/real.ts"), ts);
console.log("Kopioitu:", dst, hasSpec ? "(+ speksi)" : "(ilman speksiä)");
