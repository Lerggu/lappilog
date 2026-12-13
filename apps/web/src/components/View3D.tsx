"use client";
import { Canvas, type ThreeEvent } from "@react-three/fiber";
import { Grid, Line, OrbitControls } from "@react-three/drei";
import { useMemo } from "react";
import * as THREE from "three";
import { useStore } from "@/lib/store";
import { allWalls, logColor, modelWallIds, profileWidth, terracePolygon, topCutShape, triangulate } from "@/lib/geometry";
import FixturesAndOpenings3D from "./Fixtures3D";
import { FAMILY_PALETTE, stainBlend } from "@/lib/components";
import type { Log, RoofPlane, RoofLine, Terrace, Joint } from "@/types";

const S = 0.001; // mm -> m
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
    <mesh geometry={geo} position={[0, lift, 0]} data-roof-plane={plane.id}>
      <meshStandardMaterial color={color} transparent={opacity < 1} opacity={opacity} side={THREE.DoubleSide} depthWrite={opacity >= 0.85} />
    </mesh>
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

function XJointMarker({ joint, height }: { joint: Joint; height: number }) {
  return (
    <group position={[joint.position.x * S, 0, -joint.position.y * S]} data-x-joint={joint.id}>
      <mesh position={[0, height * S / 2, 0]}>
        <cylinderGeometry args={[0.05, 0.05, height * S + 0.2, 12]} />
        <meshStandardMaterial color="#c026d3" emissive="#701a75" />
      </mesh>
    </group>
  );
}

export default function View3D({ exploded = false }: { exploded?: boolean }) {
  const { model, spec, library, selection, colorMode, explode, select, showRoof } = useStore();
  const wallIds = useMemo(() => (model ? modelWallIds(model) : []), [model]);
  const center = useMemo(() => {
    if (!spec) return [0, 0] as const;
    const pts = allWalls(spec).flatMap((w) => [w.start, w.end]);
    if (!pts.length) return [0, 0] as const;
    return [(Math.min(...pts.map((p) => p.x)) + Math.max(...pts.map((p) => p.x))) / 2,
      (Math.min(...pts.map((p) => p.y)) + Math.max(...pts.map((p) => p.y))) / 2] as const;
  }, [spec]);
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
  const camD = Math.max(10, (Math.max(...ext.map((p) => p.x)) - Math.min(...ext.map((p) => p.x)) + Math.max(...ext.map((p) => p.y)) - Math.min(...ext.map((p) => p.y))) * S * 0.75);
  const tx = center[0] * S, tz = -center[1] * S;
  return (
    <Canvas shadows camera={{ position: [tx + camD * 0.6, camD * 0.5, tz + camD * 0.9], fov: 45, near: 0.1, far: 300 }}
      onPointerMissed={() => select(null)} style={{ touchAction: "none" }}>
      <color attach="background" args={["#e8eef2"]} />
      <ambientLight intensity={0.7} />
      <directionalLight position={[8, 14, 6]} intensity={1.3} castShadow />
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[tx, -0.01, tz]} receiveShadow>
        <planeGeometry args={[60, 60]} />
        <meshStandardMaterial color="#9fb08a" />
      </mesh>
      <Grid position={[tx, 0, tz]} args={[40, 40]} cellSize={1} sectionSize={5} fadeDistance={40} cellColor="#7d8f6b" sectionColor="#5d6f4b" />
      <group>
        {model.logs.map((l) => (
          <LogMesh key={l.id} log={l} width={widthByWall.get(l.wall_id) ?? profileWidth(library, l.profile_id)}
            color={stainFor(l.wall_id) ? stainBlend(woodBase(l.course), stainFor(l.wall_id)) : logColor(l, colorMode, wallIds)} selected={selection?.kind === "log" && selection.id === l.id}
            lift={exploded ? l.course * explode : 0} onSelect={() => select({ kind: "log", id: l.id })} />
        ))}
      </group>
      {showRoof && model.roof && (
        <group>
          {model.roof.planes.map((p) => <RoofPlaneMesh key={p.id} plane={p} lift={liftRoof} color={roofHex ?? "#b45309"} opacity={roofChosen ? 0.92 : 0.38} />)}
          <RoofLines lines={model.roof.lines} lift={liftRoof} />
        </group>
      )}
      <FixturesAndOpenings3D model={model} selection={selection} select={select} />
      {spec.terraces.map((tr) => (
        <TerraceSlab key={tr.id} terrace={tr} selected={selection?.kind === "terrace" && selection.id === tr.id}
          onSelect={() => select({ kind: "terrace", id: tr.id })} />
      ))}
      {model.joints.filter((j) => j.kind === "x_joint").map((j) => <XJointMarker key={j.id} joint={j} height={xJointHeight} />)}
      <OrbitControls target={[tx, 1.2, tz]} makeDefault maxPolarAngle={Math.PI / 2 - 0.02} enableDamping />
    </Canvas>
  );
}
