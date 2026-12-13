import type { Backend } from "./api";
import { ApiError } from "./api";
import type { BuildingSpec, ChatResponse, GeneratedModel, Library, Materials, Project } from "@/types";
import smallSpec from "@/fixtures/small_spec.json";
import smallModel from "@/fixtures/small_model.json";
import smallMaterials from "@/fixtures/small_materials.json";
import libraryFx from "@/fixtures/library_vaara.json";
import { realFixture } from "@/fixtures/real";
import lBuilding from "@/fixtures/l_building.json";

export const MOCK_NOTICE = "Esittelytila – ei palvelinta";
export const MOCK_EDIT_MESSAGE =
  "Muutokset vaativat palvelimen: esittelytilassa geometriaa ei lasketa uudelleen eikä sitä keksitä käyttöliittymässä.";

interface Bundle { spec: BuildingSpec; model: GeneratedModel; materials: Materials | null; real: boolean }

type Loose = Record<string, unknown>;

/** Tunnistaa moottorin kultafixturen muodon (GeneratedModel tai paketti {spec, model, materials...}). Puhdas funktio. */
export function normalizeGolden(golden: unknown, spec: unknown): Bundle | null {
  if (!golden || typeof golden !== "object") return null;
  const g = golden as Loose;
  const model = (g.model ?? (Array.isArray(g.logs) ? g : null)) as GeneratedModel | null;
  const s = (g.spec ?? spec) as BuildingSpec | null;
  if (!model || !s) return null;
  const mat = (g.materials ?? g) as Loose;
  const plan = (mat.cutting_plan ?? g.cutting_plan) as Materials["cutting_plan"] | undefined;
  const costs = (mat.costs ?? g.costs) as Materials["costs"] | undefined;
  return { spec: s, model, materials: plan ? { cutting_plan: plan, costs: costs ?? null } : null, real: true };
}

function bundle(id = "mock-1"): Bundle {
  if (id === "mock-l") {
    const l = normalizeGolden(lBuilding, null);
    if (l) return l;
  }
  const real = realFixture ? normalizeGolden(realFixture.golden, realFixture.spec) : null;
  if (real) return real;
  return {
    spec: smallSpec as unknown as BuildingSpec,
    model: smallModel as unknown as GeneratedModel,
    materials: smallMaterials as unknown as Materials,
    real: false,
  };
}

const project = (b: Bundle, id = "mock-1"): Project => ({
  id,
  name: id === "mock-l" ? "L-mökki (esittely)" : b.real ? "Testirakennus §17 (esittely)" : "Pieni esimerkkirakennus (esittely)",
  status: b.spec.status,
});

const noServer = () => new ApiError(503, "MOCK_NO_SERVER", MOCK_EDIT_MESSAGE);

export const mockBackend: Backend = {
  mock: true,
  async login() { return { token: "mock" }; },
  async restoreVersion() { throw noServer(); },
  async listProjects() { return [project(bundle()), project(bundle("mock-l"), "mock-l")]; },
  async createProject() { throw noServer(); },
  async getProject(id) { const b = bundle(id); return { project: project(b, id), spec: b.spec, version: 1, role: "viewer" as const, can_undo: false, can_redo: false }; },
  async getModel(id) { return bundle(id).model; },
  async getMaterials(id) {
    const m = bundle(id).materials;
    if (!m) throw new ApiError(404, "MOCK_NO_MATERIALS", "Esittelyfixturessa ei ole materiaalitietoja");
    return m;
  },
  async getVersions() { return [{ version: 1, summary: "Esittelyfixture", current: true }]; },
  async listQuotations() { return { items: [], total: 0 }; },
  quotationPdfUrl() { return "#"; },
  async createQuotation() { throw noServer(); },
  async getQuotation() { throw noServer(); },
  async patchQuotation() { throw noServer(); },
  async quotationAction() { throw noServer(); },
  async undo() { throw noServer(); },
  async redo() { throw noServer(); },
  async callTool() { throw noServer(); },
  async chat(): Promise<ChatResponse> {
    const b = bundle();
    return { reply: MOCK_EDIT_MESSAGE, tool_calls: [], mode: "simulator", pending_approvals: [], spec: b.spec, model: b.model, version: 1, issues: [] };
  },
  async getLibrary(): Promise<Library> { return libraryFx as unknown as Library; },
  async listComponents() { throw noServer(); },
  async getComponent() { throw noServer(); },
  async listTemplates() { throw noServer(); },
  async createProjectFromTemplate() { throw noServer(); },
  exportUrl() { return "#"; },
};

export function isRealFixture(): boolean { return bundle().real; }
