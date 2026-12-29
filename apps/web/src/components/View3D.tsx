"use client";
import { Canvas, useThree, type ThreeEvent } from "@react-three/fiber";
import { Grid, Html, Line, OrbitControls } from "@react-three/drei";
import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { useStore } from "@/lib/store";
import { allWalls, logColor, modelWallIds, profileWidth, terracePolygon, topCutShape, triangulate, wallDir } from "@/lib/geometry";
import FixturesAndOpenings3D from "./Fixtures3D";
import Foundation3D from "./Foundation3D";
import Site3D from "./Site3D";
import { groundDrop } from "@/lib/foundation";
import { FAMILY_PALETTE, stainBlend } from "@/lib/components";
import { cameraFor, type ViewPreset } from "@/lib/configurator";
import { memberBoxes, visibleMembers } from "@/lib/structure";
import { loftSlab, terraceRoofGeometry } from "@/lib/loft";
import { trimEnds } from "@/lib/scene";
import type { Log, LoftResult, RoofPlane, RoofLine, Terrace, Joint, StructuralMember, Opening, Wall } from "@/types";

const S = 0.001; // mm -> m
const noSelect = () => {};
/** Puun oma väri (kuullotteen alla); kerrat vaihtelevat hieman, jotta hirsikerrat erottuvat. */
const woodBase = (course: number) => (["#d6b98c", "#cfae7e", "#c9a574", "#d2b283"][course % 4]);

function LogMesh({ log, width, color, selected, lift, onSelect }: {
  log: Log; width: number; color: string; selected: boolean; lift: number; onSelect: () => void;
}) {
  const geo = useMemo(() => {
    const L = log.length_mm * S, w = width * S;
    const tc = topCutShape(log);
    if (!tc) return new THREE.BoxGeometry(L, log.height_mm * S, w).translate(L / 2, (log.height_mm * S) / 2, 0);
    const shape = new THREE.Shape();
    shape.moveTo(0, 0); shape.lineTo(L, 0); shape.lineTo(L - tc.endSetback * S, tc.height * S); shape.lineTo(tc.startSetback * S, tc.height * S); shape.closePath();
    const g = new THREE.ExtrudeGeometry(shape, { depth: w, bevelEnabled: false });
    g.translate(0, 0, -w / 2);
    return g;
  }, [log, width]);
  const angle = Math.atan2(log.direction.y, log.direction.x);
  const pos: [number, number, number] = [log.origin.x * S, (log.origin.z + lift) * S, -log.origin.y * S];
  const click = (e: ThreeEvent<MouseEvent>) => { e.stopPropagation(); onSelect(); };
  return (
    <mesh geometry={geo} position={pos} rotation={[0, angle, 0]} onClick={click} castShadow receiveShadow>
      <meshStandardMaterial color={selected ? "#ffd400" : color} emissive={selected ? "#6b5a00" : "#000000"} />
      <lineSegments>
        <edgesGeometry args={[geo]} />
        <lineBasicMaterial color="#3a2a14" />
      </lineSegments>
    </mesh>
  );
}

const LINE_STYLE: Record<string, { color: string; width: number }> = {
  ridge: { color: "#7f1d1d", width: 3 }, valley: { color: "#1d4ed8", width: 3 }, eave: { color: "#78350f", width: 2 }, verge: { color: "#92400e", width: 2 },
};

/** Katon lappeet läpikuultavina pintoina. Kolmiointi tehdään tasokuvassa (lappeet eivät ole pystysuoria). */
function RoofPlaneMesh({ plane, lift, color, opacity }: { plane: RoofPlane; lift: number; color: string; opacity: number }) {
  const geo = useMemo(() => {
    const g = new THREE.BufferGeometry();
    const pos: number[] = [];
    for (const p of plane.polygon) pos.push(p.x * S, p.z * S, -p.y * S);
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    g.setIndex(triangulate(plane.polygon.map((p) => [p.x, p.y] as [number, number])));
    g.computeVertexNormals();
    return g;
  }, [plane]);
  return (
    <mesh geometry={geo} position={[0, lift, 0]} userData={{ roofPlane: plane.id }}>
      <meshStandardMaterial color={color} transparent={opacity < 1} opacity={opacity} side={THREE.DoubleSide} depthWrite={opacity >= 0.85} />
    </mesh>
  );
}

/** Havainnekuvan katto: kate rakenteiden yläpinnan päällä paksuutensa kanssa, jolloin parret ja päätyhirret eivät läpäise pintaa. */
function RoofCover({ plane, color }: { plane: RoofPlane; color: string }) {
  const geo = useMemo(() => {
    const n = plane.polygon.length, tri = triangulate(plane.polygon.map((p) => [p.x, p.y] as [number, number]));
    const at = (i: number, dz: number) => [plane.polygon[i].x * S, plane.polygon[i].z * S + dz, -plane.polygon[i].y * S];
    const pos: number[] = [], top = 0.075, bot = 0.02;
    for (let k = 0; k < tri.length; k += 3) { pos.push(...at(tri[k], top), ...at(tri[k + 1], top), ...at(tri[k + 2], top)); pos.push(...at(tri[k + 2], bot), ...at(tri[k + 1], bot), ...at(tri[k], bot)); }
    for (let i = 0; i < n; i++) { const j = (i + 1) % n; pos.push(...at(i, bot), ...at(j, bot), ...at(j, top), ...at(i, bot), ...at(j, top), ...at(i, top)); }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    g.computeVertexNormals();
    return g;
  }, [plane]);
  return <mesh geometry={geo} castShadow receiveShadow><meshStandardMaterial color={color} roughness={0.6} metalness={0.15} side={THREE.DoubleSide} /></mesh>;
}

/** Havainnekuvan ikkuna tai ovi aukkoon, jolle ei ole valittu tuotetta: karmi ja lasi tai lautaovi. */
function PlainOpening({ wall, o, thickness }: { wall: Wall; o: Opening; thickness: number }) {
  const d = wallDir(wall), m = o.offset_mm + o.width_mm / 2, w = o.width_mm * S, h = o.height_mm * S, f = 0.07, win = o.kind === "window";
  return (
    <group position={[(wall.start.x + d.x * m) * S, (o.sill_mm + o.height_mm / 2) * S, -(wall.start.y + d.y * m) * S]} rotation={[0, Math.atan2(d.y, d.x), 0]}>
      {[[0, h / 2 - f / 2, w, f], [0, -h / 2 + f / 2, w, f], [-w / 2 + f / 2, 0, f, h], [w / 2 - f / 2, 0, f, h], ...(win && w > 1 ? [[0, 0, f * 0.8, h]] : [])].map(([x, y, a, b], i) => (
        <mesh key={i} position={[x, y, 0]} castShadow receiveShadow><boxGeometry args={[a, b, thickness * S * 0.8]} /><meshStandardMaterial color="#ece8de" /></mesh>
      ))}
      {/* vuorilaudat peittävät aukon ja hirsikerran väliset raot */}
      {[[0, h / 2 + 0.05, w + 0.2, 0.1], [0, -h / 2 - 0.05, w + 0.2, 0.1], [-w / 2 - 0.05, 0, 0.1, h], [w / 2 + 0.05, 0, 0.1, h]].map(([x, y, a, b], i) => win || i !== 1 ? (
        <mesh key={`v${i}`} position={[x, y, 0]} castShadow receiveShadow><boxGeometry args={[a, b, thickness * S + 0.045]} /><meshStandardMaterial color="#e6e1d6" /></mesh>
      ) : null)}
      <mesh castShadow={!win} receiveShadow><boxGeometry args={[w - f, h - f, win ? 0.02 : 0.05]} />{win ? <meshStandardMaterial color="#3d4d58" roughness={0.12} metalness={0.4} transparent opacity={0.85} /> : <meshStandardMaterial color="#6f4f33" roughness={0.8} />}</mesh>
    </group>
  );
}

function RoofLines({ lines, lift }: { lines: RoofLine[]; lift: number }) {
  return (
    <group position={[0, lift, 0]}>
      {lines.map((l) => {
        const st = LINE_STYLE[l.kind] ?? LINE_STYLE.eave;
        return <Line key={l.id} points={[[l.start.x * S, l.start.z * S, -l.start.y * S], [l.end.x * S, l.end.z * S, -l.end.y * S]]}
          color={st.color} lineWidth={st.width} dashed={l.kind === "verge"} dashSize={0.2} gapSize={0.1} />;
      })}
    </group>
  );
}

function TerraceSlab({ terrace, selected, onSelect }: { terrace: Terrace; selected: boolean; onSelect: () => void }) {
  const geo = useMemo(() => {
    const poly = terracePolygon(terrace);
    const shape = new THREE.Shape(poly.map(([x, y]) => new THREE.Vector2(x * S, y * S)));
    const g = new THREE.ExtrudeGeometry(shape, { depth: 0.12, bevelEnabled: false });
    g.rotateX(-Math.PI / 2); // (x, y, syvyys) -> (x, z, -y)
    return g;
  }, [terrace]);
  return (
    <mesh geometry={geo} position={[0, terrace.level_mm * S - 0.12, 0]} onClick={(e) => { e.stopPropagation(); onSelect(); }} receiveShadow castShadow>
      <meshStandardMaterial color={selected ? "#ffd400" : "#a98467"} />
      <lineSegments><edgesGeometry args={[geo]} /><lineBasicMaterial color="#4a3320" /></lineSegments>
    </mesh>
  );
}

/** Kantava osa (ristikko: paarteet; muu: yksi laatikko) oikealla poikkileikkauksella ja suunnalla; valittavissa. EI data-*-attribuutteja three-objekteille. */
function MemberMesh({ member, selected, lift, onSelect }: { member: StructuralMember; selected: boolean; lift: number; onSelect: () => void }) {
  const boxes = useMemo(() => memberBoxes(member), [member]);
  const geos = useMemo(() => boxes.map((b) => new THREE.BoxGeometry(...b.size)), [boxes]);
  const base = member.source === "user" || member.source === "terrace_roof" ? "#8a6a43" : member.source === "loft" ? "#b0895a" : member.material?.startsWith("GL") ? "#c99a5b" : "#e0c28c";
  return (
    <group position={[0, lift, 0]}>
      {boxes.map((b, i) => (
        <mesh key={i} geometry={geos[i]} position={b.position} quaternion={b.quaternion} onClick={(e) => { e.stopPropagation(); onSelect(); }} castShadow>
          <meshStandardMaterial color={selected ? "#ffd400" : base} emissive={selected ? "#6b5a00" : "#000000"} />
          <lineSegments><edgesGeometry args={[geos[i]]} /><lineBasicMaterial color="#4a3320" /></lineSegments>
        </mesh>
      ))}
    </group>
  );
}

/** Parven / yläkerran lattialaatta (kulkuaukko reikänä). Valinta: ei omaa valintaa; välipohjapalkit ovat MemberMesh-osia. */
function LoftSlab({ loft, lift }: { loft: LoftResult; lift: number }) {
  const slab = useMemo(() => loftSlab(loft), [loft]);
  const geo = useMemo(() => {
    const shape = new THREE.Shape(slab.outer.map((p) => new THREE.Vector2(p.x * S, p.y * S)));
    if (slab.hole && slab.hole.length >= 3) shape.holes.push(new THREE.Path(slab.hole.map((p) => new THREE.Vector2(p.x * S, p.y * S))));
    const g = new THREE.ExtrudeGeometry(shape, { depth: slab.thickness_mm * S, bevelEnabled: false });
    g.rotateX(-Math.PI / 2); // (x, y, syvyys) -> (x, z, -y)
    return g;
  }, [slab]);
  return (
    <mesh geometry={geo} position={[0, (slab.top_z_mm - slab.thickness_mm) * S + lift, 0]} userData={{ loft: loft.loft_id }} receiveShadow>
      <meshStandardMaterial color="#d9b98a" transparent opacity={0.85} side={THREE.DoubleSide} />
      <lineSegments><edgesGeometry args={[geo]} /><lineBasicMaterial color="#6b4f2a" /></lineSegments>
    </mesh>
  );
}

function XJointMarker({ joint, height }: { joint: Joint; height: number }) {
  return (
    <group position={[joint.position.x * S, 0, -joint.position.y * S]} userData={{ xJoint: joint.id }}>
      <mesh position={[0, height * S / 2, 0]}>
        <cylinderGeometry args={[0.05, 0.05, height * S + 0.2, 12]} />
        <meshStandardMaterial color="#c026d3" emissive="#701a75" />
      </mesh>
    </group>
  );
}


/** Konfiguraattorin lisät: kuvakulmapainikkeet, ihminen mittakaavaksi ja mittaviivat (valinnaisia; muut näkymät eivät käytä). */
export interface View3DExtras {
  view?: { preset: ViewPreset; nonce: number };
  human?: boolean;
  dims?: { width_mm: number; depth_mm: number; height_mm: number } | null;
  /** Ulkomitan alanurkka (mm, pohjan koordinaatit) mittaviivoja varten. */
  bounds?: { minX: number; minY: number; maxX: number; maxY: number } | null;
  /** Säästötila: piirto vain muutoksista (frameloop demand) ja rajattu pikselitiheys; sopii kuluttajasivulle ja puhelimille. */
  lowPower?: boolean;
  /** Katon esitys: paikallaan, nostettu ylös ja sivuun (sisään näkee, katto näkyy yhä) tai pois. Oletus: storen showRoof. */
  roofMode?: "on" | "aside" | "off";
  /** Kattorakenteen (ristikot, parret, orret) näyttö; oletus storen showStructure. Rakenne pysyy paikallaan, kun katto on sivussa tai pois. */
  showStructure?: boolean;
  /** Leikkausnäkymä: hirret, joiden alapinta on tämän korkeuden (mm) yläpuolella, ja katto piilotetaan; aukot piiloon. */
  cutZ?: number | null;
}

function CameraRig({ preset, nonce, target, dist }: { preset: ViewPreset; nonce: number; target: [number, number, number]; dist: number }) {
  const camera = useThree((s) => s.camera);
  const controls = useThree((s) => s.controls) as unknown as { target: THREE.Vector3; update: () => void } | null;
  const invalidate = useThree((s) => s.invalidate);
  useEffect(() => {
    const p = cameraFor(preset, target, dist);
    camera.position.set(p[0], p[1], p[2]);
    if (controls) { controls.target.set(target[0], target[1], target[2]); controls.update(); } else camera.lookAt(target[0], target[1], target[2]);
    invalidate();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- vain kuvakulman vaihto (nonce) siirtää kameraa, ei mallin muutos
  }, [preset, nonce, controls]);
  return null;
}

/** Ihmishahmo (1,75 m) mittakaavaksi: kapseli + pää, ei henkilötietoa. */
export function HumanScale({ at }: { at: [number, number, number] }) {
  return (
    <group position={at} userData={{ humanScale: true }}>
      <mesh position={[0, 0.8, 0]}><capsuleGeometry args={[0.2, 1.1, 4, 12]} /><meshStandardMaterial color="#475569" /></mesh>
      <mesh position={[0, 1.6, 0]}><sphereGeometry args={[0.13, 16, 12]} /><meshStandardMaterial color="#cbd5e1" /></mesh>
    </group>
  );
}

function DimLabel({ at, text }: { at: [number, number, number]; text: string }) {
  return <Html position={at} center zIndexRange={[5, 0]} style={{ pointerEvents: "none" }}><span className="rounded bg-white/90 px-1.5 py-0.5 text-[11px] font-medium text-slate-800 shadow whitespace-nowrap" data-testid="dim-label">{text}</span></Html>;
}

function DimLines({ b, dims }: { b: NonNullable<View3DExtras["bounds"]>; dims: NonNullable<View3DExtras["dims"]> }) {
  const x0 = b.minX * S, x1 = b.maxX * S, zf = -b.minY * S, zb = -b.maxY * S, h = dims.height_mm * S, off = 0.5;
  const fmt = (mm: number) => `${Math.round(mm).toLocaleString("en-US").replace(/,/g, "\u00a0")} mm`;
  return (
    <group>
      <Line points={[[x0, 0.05, zf + off], [x1, 0.05, zf + off]]} color="#0f172a" lineWidth={2} />
      <DimLabel at={[(x0 + x1) / 2, 0.25, zf + off]} text={fmt(dims.width_mm)} />
      <Line points={[[x1 + off, 0.05, zf], [x1 + off, 0.05, zb]]} color="#0f172a" lineWidth={2} />
      <DimLabel at={[x1 + off, 0.25, (zf + zb) / 2]} text={fmt(dims.depth_mm)} />
      <Line points={[[x0 - off, 0, zf], [x0 - off, h, zf]]} color="#0f172a" lineWidth={2} />
      <DimLabel at={[x0 - off, h / 2, zf]} text={fmt(dims.height_mm)} />
    </group>
  );
}

/** Rakennuksen osat (hirret, katto, rakenteet, aukot, terassit) ilman ympäristöä; käyttävät View3D ja maisemanäkymä.
 *  presentation: havainnekuva ilman teknisiä apuviivoja, seinävärikoodeja ja valintaa; katto umpinainen. */
export function BuildingMeshes({ exploded = false, roofMode, showStructure, cutZ = null, presentation = false }: { exploded?: boolean; presentation?: boolean } & Pick<View3DExtras, "roofMode" | "showStructure" | "cutZ">) {
  const { model, spec, library, selection: storeSelection, colorMode, explode, select: storeSelect, showRoof, showStructure: storeStructure } = useStore();
  const selection = presentation ? null : storeSelection;
  const select = presentation ? noSelect : storeSelect;
  const wallIds = useMemo(() => (model ? modelWallIds(model) : []), [model]);
  const widthByWall = useMemo(() => {
    const m = new Map<string, number>();
    if (spec) for (const w of allWalls(spec)) m.set(w.id, profileWidth(library, w.profile_id));
    return m;
  }, [spec, library]);
  if (!model || !spec) return null;
  const rc = model.finish?.render_colors;
  const roofing = model.finish?.roofing;
  const roofHex = rc?.roof ?? (roofing?.color_family ? FAMILY_PALETTE[roofing.color_family] : undefined);
  const roofChosen = !!roofing?.product_ref;
  const wallKind = new Map(allWalls(spec).map((w) => [w.id, w.kind]));
  const stainFor = (wallId: string) => (wallKind.get(wallId) === "interior" ? rc?.interior_walls : rc?.exterior_walls) ?? null;
  const maxCourse = model.logs.reduce((m, l) => Math.max(m, l.course), 0);
  const liftRoof = exploded ? (maxCourse + 1) * explode : 0;
  const xJointHeight = Math.max(0, ...model.walls.map((w) => w.top_z_mm));
  const ext = allWalls(spec).flatMap((w) => [w.start, w.end]);
  const roofState = cutZ != null ? "off" : roofMode ?? (presentation || showRoof ? "on" : "off");
  const spanX = (Math.max(...ext.map((p) => p.x)) - Math.min(...ext.map((p) => p.x))) * S;
  // "aside": katto nostetaan 2,5 m ja siirretään rakennuksen leveyden + 1,5 m verran sivulle (metreinä, kolmen akselin ryhmäsiirto)
  const roofOffset: [number, number, number] = roofState === "aside" ? [spanX + 1.5, 2.5, 0] : [0, 0, 0];
  const roofOpacity = presentation ? 1 : roofChosen ? 0.92 : 0.38;
  const roofColor = roofHex ?? (presentation ? "#3f4347" : "#b45309");
  const terraceRoof = terraceRoofGeometry(model);
  const shown = presentation && model.roof ? model.logs.map((l) => {
    if (topCutShape(l)) return l;
    const [a, b] = trimEnds(l, model.roof!.planes);
    return a || b ? { ...l, origin: { ...l.origin, x: l.origin.x + l.direction.x * a, y: l.origin.y + l.direction.y * a }, length_mm: l.length_mm - a - b } : l;
  }) : model.logs;
  const logs = cutZ != null ? model.logs.filter((l) => l.origin.z < cutZ) : shown;
  const framed = new Set((model.opening_details ?? []).filter((d) => d.frame).map((d) => d.opening_id));
  const walls = new Map(allWalls(spec).map((w) => [w.id, w]));
  const plain = presentation ? spec.floors.flatMap((f) => f.openings).filter((o) => !framed.has(o.id)) : [];
  return (
    <group>
        <group>
          {logs.map((l) => (
            <LogMesh key={l.id} log={l} width={widthByWall.get(l.wall_id) ?? profileWidth(library, l.profile_id)}
              color={stainFor(l.wall_id) ? stainBlend(woodBase(l.course), stainFor(l.wall_id)) : presentation ? woodBase(l.course) : logColor(l, colorMode, wallIds)} selected={selection?.kind === "log" && selection.id === l.id}
              lift={exploded ? l.course * explode : 0} onSelect={() => select({ kind: "log", id: l.id })} />
          ))}
        </group>
        {roofState !== "off" && model.roof && (
          <group position={roofOffset}>
            {model.roof.planes.map((p) => presentation ? <RoofCover key={p.id} plane={p} color={roofColor} /> : <RoofPlaneMesh key={p.id} plane={p} lift={liftRoof} color={roofColor} opacity={roofOpacity} />)}
            {!presentation && <RoofLines lines={model.roof.lines} lift={liftRoof} />}
          </group>
        )}
        {roofState !== "off" && terraceRoof.planes.length > 0 && (
          <group position={roofOffset}>
            {terraceRoof.planes.map((p) => presentation ? <RoofCover key={p.id} plane={p} color={roofColor} /> : <RoofPlaneMesh key={p.id} plane={p} lift={liftRoof} color={roofColor} opacity={roofOpacity} />)}
            {!presentation && <RoofLines lines={terraceRoof.lines} lift={liftRoof} />}
          </group>
        )}
        {model.loft && (cutZ == null || model.loft.floor_z_mm < cutZ) && <LoftSlab loft={model.loft} lift={exploded ? liftRoof * 0.5 : 0} />}
        {visibleMembers(model.structure, showStructure ?? storeStructure).map((m) => (
          <MemberMesh key={m.id} member={m} selected={selection?.kind === "member" && selection.id === m.id}
            lift={exploded && (m.source === "roof" || m.source === "terrace_roof") ? liftRoof : exploded && m.source === "loft" ? liftRoof * 0.5 : 0} onSelect={() => select({ kind: "member", id: m.id })} />
        ))}
        <FixturesAndOpenings3D model={model} selection={selection} select={select} hideOpenings={cutZ != null} />
        {plain.map((o) => { const w = walls.get(o.wall_id); return w && <PlainOpening key={o.id} wall={w} o={o} thickness={widthByWall.get(w.id) ?? 200} />; })}
        {spec.terraces.map((tr) => (
          <TerraceSlab key={tr.id} terrace={tr} selected={selection?.kind === "terrace" && selection.id === tr.id}
            onSelect={() => select({ kind: "terrace", id: tr.id })} />
        ))}
        {!presentation && model.joints.filter((j) => j.kind === "x_joint").map((j) => <XJointMarker key={j.id} joint={j} height={xJointHeight} />)}
    </group>
  );
}

export default function View3D({ exploded = false, view, human = false, dims = null, bounds = null, lowPower = false, roofMode, showStructure, cutZ = null }: { exploded?: boolean } & View3DExtras) {
  const { model, spec, select } = useStore();
  const center = useMemo(() => {
    if (!spec) return [0, 0] as const;
    const pts = allWalls(spec).flatMap((w) => [w.start, w.end]);
    if (!pts.length) return [0, 0] as const;
    return [(Math.min(...pts.map((p) => p.x)) + Math.max(...pts.map((p) => p.x))) / 2,
      (Math.min(...pts.map((p) => p.y)) + Math.max(...pts.map((p) => p.y))) / 2] as const;
  }, [spec]);
  if (!model || !spec) return null;
  const ext = allWalls(spec).flatMap((w) => [w.start, w.end]);
  const camD = Math.max(10, (Math.max(...ext.map((p) => p.x)) - Math.min(...ext.map((p) => p.x)) + Math.max(...ext.map((p) => p.y)) - Math.min(...ext.map((p) => p.y))) * S * 0.75);
  const gy = -groundDrop(model.foundation); // maanpinta perustuksen alareunassa
  const tx = center[0] * S, tz = -center[1] * S;
  return (
    <Canvas shadows frameloop={lowPower ? "demand" : "always"} dpr={lowPower ? [1, 1.5] : undefined} camera={{ position: [tx + camD * 0.6, camD * 0.5, tz + camD * 0.9], fov: 45, near: 0.1, far: 300 }}
      onPointerMissed={() => select(null)} style={{ touchAction: "none" }}>
      <color attach="background" args={["#e8eef2"]} />
      <ambientLight intensity={0.7} />
      <directionalLight position={[8, 14, 6]} intensity={1.3} castShadow />
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[tx, gy - 0.01, tz]} receiveShadow>
        <planeGeometry args={[60, 60]} />
        <meshStandardMaterial color="#9fb08a" />
      </mesh>
      {model.site && spec.site && <group position={[0, gy, 0]}><Site3D spec={spec} model={model} /></group>}
      <Grid position={[tx, gy, tz]} args={[40, 40]} cellSize={1} sectionSize={5} fadeDistance={40} cellColor="#7d8f6b" sectionColor="#5d6f4b" />
      <Foundation3D foundation={model.foundation} terraces={spec.terraces} />
      <BuildingMeshes exploded={exploded} roofMode={roofMode} showStructure={showStructure} cutZ={cutZ} />
      {dims && bounds && <DimLines b={bounds} dims={dims} />}
      {human && bounds && <HumanScale at={[bounds.maxX * S + 1.6, gy, -(bounds.minY + bounds.maxY) / 2 * S]} />}
      <OrbitControls target={[tx, 1.2, tz]} makeDefault maxPolarAngle={Math.PI / 2 - 0.02} enableDamping />
      {view && <CameraRig preset={view.preset} nonce={view.nonce} target={[tx, 1.2, tz]} dist={camD * 1.15} />}
    </Canvas>
  );
}
