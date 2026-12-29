"use client";
import { MeshReflectorMaterial } from "@react-three/drei";
import { useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import {
  fbm, groundHeight, LAND, noise2, rng, scatterRocks, scatterTrees, scatterTufts, smoothstep, WATER_Y,
  type LandscapeKind, type LightKind, type Spot, type Tree, type TreeType,
} from "@/lib/scene";

interface Palette { grass: string; dry: string; far: string; rock: string; shore: string; water: string; tuft: string; needle: string; birch: string }
const SUMMER: Palette = { grass: "#7f9a4c", dry: "#a5a263", far: "#4c6638", rock: "#8a8780", shore: "#a3957a", water: "#8fa9b5", tuft: "#93aa58", needle: "#40603a", birch: "#6f9440" };
const SNOW: Palette = { grass: "#eef3f8", dry: "#dfe8f1", far: "#d3dfea", rock: "#7d828a", shore: "#e6edf4", water: "#dbe7f0", tuft: "#b09a6c", needle: "#4e6358", birch: "#a79c92" };
const PALETTE: Record<LandscapeKind, Palette> = {
  lake: SUMMER,
  sea: { ...SUMMER, grass: "#77804a", dry: "#a29a7c", rock: "#a08f85", shore: "#a5968b", water: "#86a4b8", tuft: "#97945a" },
  river: { ...SUMMER, grass: "#83a04f", water: "#93a8a0" },
  field: { ...SUMMER, grass: "#93ad55", dry: "#c9b159", tuft: "#a5a04c" },
  forest: { ...SUMMER, grass: "#6d8a45", dry: "#8c8353", tuft: "#7c9b4c" },
  fell: { ...SUMMER, grass: "#949556", dry: "#ad9d68", far: "#8d8a63", tuft: "#a79c5c", birch: "#7d9142" },
  autumn: { ...SUMMER, grass: "#9a6a2e", dry: "#b04a26", far: "#96683a", tuft: "#c0702b", birch: "#d9a02c" },
  winter: SNOW,
  frozen: SNOW,
};

/** Taivaan, usvan ja valojen värit valaistuksen mukaan. */
export const LIGHTING: Record<LightKind, { zenith: string; horizon: string; sun: string; sunPower: number; sky: number; elevation: number; clouds: number }> = {
  day: { zenith: "#4a86c4", horizon: "#cfe0ea", sun: "#fff3df", sunPower: 3, sky: 1.5, elevation: 38, clouds: 0.45 },
  evening: { zenith: "#5a77a8", horizon: "#f3bf8d", sun: "#ffcf9e", sunPower: 3.4, sky: 1.7, elevation: 11, clouds: 0.55 },
  overcast: { zenith: "#aab6bf", horizon: "#d5dbdf", sun: "#eef2f5", sunPower: 0.8, sky: 2.7, elevation: 55, clouds: 0.9 },
};
/** Suunta kohti aurinkoa: 0° = katsojan takaa (+z), 90° = oikealta (+x). */
export function sunDirection(azimuth: number, elevation: number): [number, number, number] {
  const a = (azimuth * Math.PI) / 180, e = (elevation * Math.PI) / 180;
  return [Math.sin(a) * Math.cos(e), Math.sin(e), Math.cos(a) * Math.cos(e)];
}

const SKY_FRAG = `
uniform vec3 zenith; uniform vec3 horizon; uniform vec3 sunColor; uniform vec3 sunDir; uniform float clouds; varying vec3 vDir;
float h(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
float fb(vec2 p){return n(p)*.5+n(p*2.1)*.26+n(p*4.3)*.14+n(p*8.7)*.1;}
void main(){
  vec3 d=normalize(vDir); float y=max(d.y,0.);
  vec3 c=mix(horizon,zenith,pow(smoothstep(0.,.75,y),.62));
  float s=max(dot(d,normalize(sunDir)),0.); c+=sunColor*(pow(s,900.)*1.2+pow(s,7.)*.16);
  vec2 q=d.xz/(y+.16); float k=fb(q*1.25+4.);
  float a=smoothstep(1.-clouds*.62,1.05-clouds*.25,k+.22)*smoothstep(.015,.2,y);
  c=mix(c,mix(horizon*1.02,vec3(1.),.55),a*.85);
  gl_FragColor=vec4(c,1.);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;
function Sky({ light, sun }: { light: LightKind; sun: [number, number, number] }) {
  const L = LIGHTING[light];
  const mat = useMemo(() => new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false, fog: false,
    uniforms: { zenith: { value: new THREE.Color(L.zenith) }, horizon: { value: new THREE.Color(L.horizon) }, sunColor: { value: new THREE.Color(L.sun) }, sunDir: { value: new THREE.Vector3(...sun) }, clouds: { value: L.clouds } },
    vertexShader: "varying vec3 vDir; void main(){ vDir=position; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }", fragmentShader: SKY_FRAG,
  }), [L, sun]);
  return <mesh material={mat} renderOrder={-10}><sphereGeometry args={[850, 32, 20]} /></mesh>;
}

/** Maanpinnan hienorakenne: deterministinen harmaasävykuvio, joka kerrotaan pintavärillä. */
function detailTexture(): THREE.DataTexture {
  const N = 256, px = new Uint8Array(N * N * 4), rnd = rng(7);
  for (let i = 0; i < N * N; i++) { const v = 188 + rnd() * 67; px.set([v, v, v, 255], i * 4); }
  const tx = new THREE.DataTexture(px, N, N);
  tx.wrapS = tx.wrapT = THREE.RepeatWrapping; tx.repeat.set(260, 260); tx.magFilter = THREE.LinearFilter; tx.minFilter = THREE.LinearMipmapLinearFilter;
  tx.generateMipmaps = true; tx.anisotropy = 8; tx.colorSpace = THREE.SRGBColorSpace; tx.needsUpdate = true;
  return tx;
}

/** Ruudukko, joka on tiheä keskellä ja harva kaukana (rivien paikat). */
function gridLine(n: number, half: number): number[] {
  return Array.from({ length: n + 1 }, (_, i) => { const u = (i / n) * 2 - 1; return Math.sign(u) * (Math.abs(u) * 0.16 + Math.pow(Math.abs(u), 3) * 0.84) * half; });
}

type Edge = (x: number, z: number) => number;
function terrainGeometry(kind: LandscapeKind, at: { x: number; z: number }, r: number, edge: Edge): THREE.BufferGeometry {
  const n = 230, half = 460, line = gridLine(n, half), N = n + 1;
  const pos = new Float32Array(N * N * 3), col = new Float32Array(N * N * 3), uv = new Float32Array(N * N * 2);
  const p = PALETTE[kind], C = (h: string) => new THREE.Color(h), snow = LAND[kind].snow;
  const grass = C(p.grass), dry = C(p.dry), far = C(p.far), rock = C(p.rock), shore = C(p.shore), gravel = C(snow ? "#cfd5da" : "#9b917f"), white = C("#eef2f5"), c = new THREE.Color();
  for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
    const k = j * N + i, x = line[i], z = line[j], y = groundHeight(kind, x, z, at, r);
    pos.set([x, y, z], k * 3); uv.set([x / (2 * half), z / (2 * half)], k * 2);
    const D = Math.hypot(x, z), e = Math.max(1, D * 0.03);
    const slope = Math.abs(groundHeight(kind, x + e, z, at, r) - y) / e + Math.abs(groundHeight(kind, x, z + e, at, r) - y) / e;
    c.copy(grass).lerp(dry, smoothstep(0.42, 0.72, fbm(x / 9 + 30, z / 9)) * 0.75);
    if (kind === "field" && D > r + 16) c.lerp(dry, 0.55 + 0.25 * Math.sin((x + z * 0.35) * 1.1));
    c.lerp(far, smoothstep(60, 220, D) * 0.8);
    if (kind === "sea") c.lerp(rock, smoothstep(0.42, 0.6, noise2(x / 5, z / 5)) * 0.8 * (1 - smoothstep(-6, 14, z)));
    c.lerp(rock, smoothstep(0.55, 1.1, slope) * (snow ? 0.5 : 0.7));
    if (kind === "fell" || kind === "autumn") { c.lerp(rock, smoothstep(26, 48, y) * 0.65); c.lerp(white, smoothstep(0.55, 0.68, noise2(x / 13, z / 7)) * smoothstep(38, 56, y)); }
    if (LAND[kind].water) c.lerp(shore, 1 - smoothstep(WATER_Y + 0.05, WATER_Y + 0.55, y));
    // sorastus seinän vieressä ja poljettu piha: rakennus liittyy maahan
    const g = edge(x, z);
    c.lerp(gravel, (1 - smoothstep(0.35, 1.5 + noise2(x, z) * 0.9, g)) * 0.85);
    c.multiplyScalar(0.88 + 0.24 * noise2(x * 0.9 + 50, z * 0.9));
    col.set([c.r, c.g, c.b], k * 3);
  }
  const idx: number[] = [];
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) { const a = j * N + i; idx.push(a, a + N, a + 1, a + 1, a + N, a + N + 1); }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3)); g.setAttribute("color", new THREE.BufferAttribute(col, 3)); g.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
  g.setIndex(idx); g.computeVertexNormals();
  return g;
}

function tinted(g: THREE.BufferGeometry, hex: string, shade = 0): THREE.BufferGeometry {
  const o = g.index ? g.toNonIndexed() : g, P = o.getAttribute("position"), c = new THREE.Color(hex), a = new Float32Array(P.count * 3);
  o.computeBoundingBox();
  const b = o.boundingBox!, H = b.max.y - b.min.y || 1;
  for (let i = 0; i < P.count; i++) { const k = 1 - shade + shade * 1.4 * ((P.getY(i) - b.min.y) / H); a.set([c.r * k, c.g * k, c.b * k], i * 3); }
  o.setAttribute("color", new THREE.BufferAttribute(a, 3)); o.deleteAttribute("uv");
  return o;
}
/** Rosoinen latvusmuoto: kärkipisteitä siirretään deterministisesti. */
function rough(g: THREE.BufferGeometry, amp: number, seed: number): THREE.BufferGeometry {
  const P = g.getAttribute("position");
  for (let i = 0; i < P.count; i++) {
    const x = P.getX(i), y = P.getY(i), z = P.getZ(i), k = 1 + (noise2(x * 4 + seed, z * 4 + y * 3) - 0.5) * amp;
    P.setXYZ(i, x * k, y + (k - 1) * 0.25, z * k);
  }
  g.computeVertexNormals();
  return g;
}
/** Lehvistö pienistä kolmioista: normaalit osoittavat latvuksen keskeltä ulos, joten valo piirtää tilavuuden eikä yksittäisiä pintoja. */
interface Leaf { p: Vec3; n: Vec3; a: Vec3; b: Vec3; shade: number }
type Vec3 = [number, number, number];
function foliage(leaves: Leaf[], hex: string): THREE.BufferGeometry {
  const pos: number[] = [], nor: number[] = [], col: number[] = [], c = new THREE.Color(hex);
  for (const { p, n, a, b, shade } of leaves) {
    pos.push(p[0] - a[0], p[1] - a[1], p[2] - a[2], p[0] + a[0], p[1] + a[1], p[2] + a[2], p[0] + b[0], p[1] + b[1], p[2] + b[2]);
    for (let i = 0; i < 3; i++) { nor.push(...n); col.push(c.r * shade, c.g * shade, c.b * shade); }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute("normal", new THREE.Float32BufferAttribute(nor, 3)); g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
  return g;
}
/** Kuusen oksat: kerroksittain alaviistoon kaartuvat havuviuhkat. */
function spruceLeaves(near: boolean, rnd: () => number, snow: boolean): { green: Leaf[]; white: Leaf[] } {
  const green: Leaf[] = [], white: Leaf[] = [], rows = near ? 30 : 13, fans = near ? 17 : 8;
  for (let i = 0; i < rows; i++) {
    const u = i / rows, R = 1.85 * Math.pow(1 - u, 0.8) + 0.12, y = 0.9 + u * 10.1;
    for (let k = 0; k < fans; k++) {
      const t = ((k + rnd() * 0.9) / fans) * 6.283 + i, len = R * (0.72 + rnd() * 0.42), cx = Math.cos(t), cz = Math.sin(t), droop = 0.34 + 0.2 * (1 - u), w = (near ? 0.34 : 0.6) * (0.5 + R * 0.5);
      const v: Leaf = { p: [cx * len * 0.3, y + 0.12, cz * len * 0.3], n: norm([cx * 0.8, 0.65, cz * 0.8]), a: [-cz * w, 0, cx * w], b: [cx * len * 0.7, -droop * len, cz * len * 0.7], shade: 0.62 + 0.55 * rnd() };
      green.push(v, { ...v, p: [v.p[0], v.p[1] - 0.1, v.p[2]], a: [-cz * w * 0.4, w * 0.5, cx * w * 0.4], shade: v.shade * 0.8 });
      if (snow && rnd() < 0.72) white.push({ ...v, p: [v.p[0], v.p[1] + 0.05, v.p[2]], a: [v.a[0] * 0.8, 0, v.a[2] * 0.8], b: [v.b[0] * 0.86, v.b[1] * 0.78, v.b[2] * 0.86], shade: 0.9 + 0.1 * rnd() });
    }
  }
  return { green, white };
}
const norm = (v: Vec3): Vec3 => { const l = Math.hypot(...v) || 1; return [v[0] / l, v[1] / l, v[2] / l]; };
function crown(blobs: number[][], flat: number, count: number, size: number, rnd: () => number): Leaf[] {
  const out: Leaf[] = [];
  for (const [x, y, z, R] of blobs) for (let i = 0; i < count * R; i++) {
    const t = rnd() * 6.283, q = rnd() * 2 - 1, k = Math.sqrt(1 - q * q), r = R * (0.55 + 0.5 * Math.sqrt(rnd())), n: Vec3 = [Math.cos(t) * k, q, Math.sin(t) * k];
    const p: Vec3 = [x + n[0] * r, y + n[1] * r * flat, z + n[2] * r], s = size * (0.6 + rnd() * 0.8), w = rnd() * 6.283, e = rnd() * 6.283;
    out.push({ p, n: norm([p[0] * 0.5 + n[0], n[1] + 0.35, p[2] * 0.5 + n[2]]), a: [Math.cos(w) * s, Math.sin(e) * s * 0.6, Math.sin(w) * s], b: [-Math.sin(w) * s * 1.3, Math.cos(e) * s, Math.cos(w) * s * 1.3], shade: 0.6 + 0.3 * (q + 1) * 0.6 + 0.3 * rnd() });
  }
  return out;
}
function treeGeometry(type: TreeType, kind: LandscapeKind, near: boolean): THREE.BufferGeometry {
  const p = PALETTE[kind], snow = LAND[kind].snow, rnd = rng(type.length * 31 + (near ? 1 : 2)), parts: THREE.BufferGeometry[] = [];
  const trunk = (r0: number, r1: number, h: number, hex: string, shade: number) => parts.push(tinted(new THREE.CylinderGeometry(r0, r1, h, near ? 9 : 5).translate(0, h / 2, 0), hex, shade));
  if (type === "spruce") {
    trunk(0.03, 0.17, 10.6, "#4d3b2b", 0);
    const l = spruceLeaves(near, rnd, snow);
    parts.push(foliage(l.green, p.needle)); if (l.white.length) parts.push(foliage(l.white, "#f1f5f9"));
  } else if (type === "pine") {
    trunk(0.07, 0.2, 9.2, "#9a6039", 0.4);
    const blobs = [[0, 9.6, 0, 1.25], [1.05, 8.5, 0.35, 0.95], [-0.95, 8.1, -0.55, 0.95], [0.25, 7.5, -1.05, 0.8], [-0.35, 8.9, 0.9, 0.95], [0.5, 6.9, 0.7, 0.55]];
    parts.push(foliage(crown(blobs, 0.55, near ? 260 : 26, near ? 0.13 : 0.4, rnd), snow ? "#5d6f66" : "#4c6a34"));
    if (snow) parts.push(foliage(crown(blobs.map(([x, y, z, R]) => [x, y + R * 0.35, z, R * 0.9]), 0.3, near ? 120 : 12, near ? 0.13 : 0.4, rnd), "#f1f5f9"));
  } else {
    trunk(0.04, 0.12, 7, "#dcdad3", 0.15);
    const blobs = [[0, 7.3, 0, 1.0], [0.55, 6.2, 0.3, 1.05], [-0.6, 5.6, -0.2, 1.1], [0.15, 4.7, 0.65, 0.95], [-0.2, 6.5, -0.6, 0.95], [0.6, 4.6, -0.5, 0.85], [-0.6, 3.9, 0.35, 0.7]];
    if (!snow) parts.push(foliage(crown(blobs, 1.1, near ? 270 : 26, near ? 0.12 : 0.42, rnd), p.birch));
  }
  return mergeGeometries(parts)!;
}
/** Heinätupsu: jokainen korsi kahtena puolena ylös osoittavin normaalein, jolloin sävy vastaa maanpintaa molemmilta puolilta. */
function tuftGeometry(): THREE.BufferGeometry {
  const pos: number[] = [], col: number[] = [], rnd = rng(3);
  for (let i = 0; i < 16; i++) {
    const a = rnd() * 6.283, R = rnd() * 0.2, x = Math.cos(a) * R, z = Math.sin(a) * R, h = 0.08 + rnd() * 0.2, w = 0.007 + rnd() * 0.008, lean = (rnd() - 0.5) * 0.22, b = rnd() * 6.283, dx = Math.cos(b) * w, dz = Math.sin(b) * w;
    const A = [x - dx, 0, z - dz], B = [x + dx, 0, z + dz], C = [x + lean, h, z + lean * 0.6];
    pos.push(...A, ...B, ...C, ...B, ...A, ...C);
    for (let k = 0; k < 2; k++) col.push(0.72, 0.72, 0.72, 0.72, 0.72, 0.72, 1.15, 1.15, 1.15);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
  g.setAttribute("normal", new THREE.Float32BufferAttribute(pos.map((_, i) => (i % 3 === 1 ? 1 : 0)), 3));
  return g;
}

function Instances({ items, geometry, color, stretch, shadow = false, vary = 0.2, front = false }: { items: Spot[]; geometry: THREE.BufferGeometry; color?: string; stretch?: [number, number, number]; shadow?: boolean; vary?: number; front?: boolean }) {
  const ref = useRef<THREE.InstancedMesh>(null);
  useLayoutEffect(() => {
    const m = ref.current;
    if (!m) return;
    const o = new THREE.Object3D(), c = new THREE.Color();
    items.forEach((it, i) => {
      o.position.set(it.x, it.y - 0.03, it.z); o.rotation.set(0, it.rot, 0); o.scale.set(...(stretch ?? [1, 1, 1])).multiplyScalar(it.s); o.updateMatrix();
      m.setMatrixAt(i, o.matrix);
      m.setColorAt(i, c.setScalar(1 - vary / 2 + vary * noise2(it.x * 3.1, it.z * 3.1)));
    });
    m.instanceMatrix.needsUpdate = true;
    if (m.instanceColor) m.instanceColor.needsUpdate = true;
    m.computeBoundingSphere();
  }, [items, stretch, vary]);
  if (!items.length) return null;
  return (
    <instancedMesh key={items.length} ref={ref} args={[geometry, undefined, items.length]} castShadow={shadow} receiveShadow>
      <meshStandardMaterial color={color ?? "#ffffff"} vertexColors={geometry.hasAttribute("color")} roughness={0.95} side={front ? THREE.FrontSide : THREE.DoubleSide} />
    </instancedMesh>
  );
}

function Trees({ kind, trees }: { kind: LandscapeKind; trees: Tree[] }) {
  const geo = useMemo(() => ({ spruce: [treeGeometry("spruce", kind, true), treeGeometry("spruce", kind, false)], pine: [treeGeometry("pine", kind, true), treeGeometry("pine", kind, false)], birch: [treeGeometry("birch", kind, true), treeGeometry("birch", kind, false)] }), [kind]);
  const split = useMemo(() => (["spruce", "pine", "birch"] as const).flatMap((type) => [true, false].map((near) => ({ type, near, items: trees.filter((q) => q.type === type && near === (Math.hypot(q.x, q.z) < 60)) }))), [trees]);
  return <>{split.map((s) => <Instances key={`${s.type}-${s.near}`} items={s.items} geometry={geo[s.type][s.near ? 0 : 1]} shadow={s.near} vary={0.45} />)}</>;
}

/** Valmis maisema: maasto, vesi, kasvillisuus, taivas ja usva. Kaikki on laskettu ohjelmakoodilla (sama syöte → sama maisema, ei ulkoisia kuvia). */
export default function Landscape({ kind, light, sun, at, r, edge }: { kind: LandscapeKind; light: LightKind; sun: [number, number, number]; at: { x: number; z: number }; r: number; edge: Edge }) {
  const { x, z } = at;
  const detail = useMemo(() => detailTexture(), []);
  const ground = useMemo(() => terrainGeometry(kind, { x, z }, r, edge), [kind, x, z, r, edge]);
  const trees = useMemo(() => scatterTrees(kind, { x, z }, r), [kind, x, z, r]);
  const rocks = useMemo(() => scatterRocks(kind, { x, z }, r), [kind, x, z, r]);
  const tufts = useMemo(() => scatterTufts(kind, { x, z }, r, (px, pz) => edge(px, pz) < 0.25), [kind, x, z, r, edge]);
  const rockGeo = useMemo(() => rough(new THREE.IcosahedronGeometry(1, 2), 0.7, 5), []);
  const tuftGeo = useMemo(() => tuftGeometry(), []);
  const p = PALETTE[kind], L = LIGHTING[light], water = LAND[kind].water;
  return (
    <>
      <fog attach="fog" args={[L.horizon, light === "overcast" ? 60 : 110, 620]} />
      <Sky light={light} sun={sun} />
      <mesh geometry={ground} receiveShadow><meshStandardMaterial vertexColors map={detail} roughness={1} /></mesh>
      {water === "ice" && <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, WATER_Y, -200]}><planeGeometry args={[920, 520]} /><meshStandardMaterial color={p.water} roughness={0.55} /></mesh>}
      {water && water !== "ice" && (
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, WATER_Y, -200]}>
          <planeGeometry args={[920, 520]} />
          <MeshReflectorMaterial color={p.water} resolution={512} mirror={0.55} mixStrength={water === "sea" ? 1.1 : 1.35} mixBlur={water === "sea" ? 2 : 0.7} blur={[260, 70]} roughness={0.35} metalness={0.15} depthScale={0} />
        </mesh>
      )}
      <Trees kind={kind} trees={trees} />
      <Instances items={rocks} geometry={rockGeo} color={p.rock} stretch={ROCK} shadow />
      <Instances items={tufts} geometry={tuftGeo} color={p.tuft} vary={0.5} front />
    </>
  );
}
const ROCK: [number, number, number] = [1.25, 0.6, 1];
