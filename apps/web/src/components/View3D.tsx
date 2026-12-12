"use client";
import { Canvas, type ThreeEvent } from "@react-three/fiber";
import { Grid, OrbitControls } from "@react-three/drei";
import { useMemo } from "react";
import * as THREE from "three";
import { useStore } from "@/lib/store";
import { allWalls, logColor, modelWallIds, profileWidth, topCutShape } from "@/lib/geometry";
import type { Log } from "@/types";

const S = 0.001; // mm -> m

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

export default function View3D({ exploded = false }: { exploded?: boolean }) {
  const { model, spec, library, selection, colorMode, explode, select } = useStore();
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
  if (!model) return null;
  const tx = center[0] * S, tz = -center[1] * S;
  return (
    <Canvas shadows camera={{ position: [tx + 6, 5, tz + 8], fov: 45, near: 0.1, far: 200 }}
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
            color={logColor(l, colorMode, wallIds)} selected={selection?.kind === "log" && selection.id === l.id}
            lift={exploded ? l.course * explode : 0} onSelect={() => select({ kind: "log", id: l.id })} />
        ))}
      </group>
      <OrbitControls target={[tx, 1.2, tz]} makeDefault maxPolarAngle={Math.PI / 2 - 0.02} enableDamping />
    </Canvas>
  );
}
