"use client";
import { useMemo } from "react";
import * as THREE from "three";
import type { Box3, FixtureResult, GeneratedModel, OpeningDetailResult } from "@/types";
import type { Selection } from "@/lib/store";

const S = 0.001; // mm -> m

/** Akselinsuuntainen Box3 (maailman mm; z ylös) → three-koordinaatit (x, z→y, y→−z). */
export function boxDims(b: Box3) {
  const dx = b.max.x - b.min.x, dy = b.max.y - b.min.y, dz = b.max.z - b.min.z;
  return {
    size: [dx * S, dz * S, dy * S] as [number, number, number],
    pos: [((b.min.x + b.max.x) / 2) * S, ((b.min.z + b.max.z) / 2) * S, (-(b.min.y + b.max.y) / 2) * S] as [number, number, number],
    dx, dy, dz,
  };
}

function BoxMesh({ box, color, opacity = 1, selected, onClick, edges = true, round = false }: {
  box: Box3; color: string; opacity?: number; selected?: boolean; onClick?: () => void; edges?: boolean; round?: boolean;
}) {
  const d = boxDims(box);
  const geo = useMemo(() => (round ? new THREE.CylinderGeometry(Math.min(d.size[0], d.size[2]) / 2, Math.min(d.size[0], d.size[2]) / 2, d.size[1], 24) : new THREE.BoxGeometry(...d.size)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [round, d.size[0], d.size[1], d.size[2]]);
  return (
    <mesh geometry={geo} position={d.pos} castShadow receiveShadow onClick={onClick ? (e) => { e.stopPropagation(); onClick(); } : undefined}>
      <meshStandardMaterial color={selected ? "#ffd400" : color} emissive={selected ? "#6b5a00" : "#000000"} transparent={opacity < 1} opacity={opacity} depthWrite={opacity >= 1} />
      {edges && <lineSegments><edgesGeometry args={[geo]} /><lineBasicMaterial color="#2a2118" /></lineSegments>}
    </mesh>
  );
}

const FIXTURE_COLOR: Record<string, string> = { body: "#3a3d41", chimney_stack: "#8c9196", flue: "#55595d", bench_tier: "#dcb37c", bench_step: "#c99a5e" };

function FixtureMesh({ f, selected, onSelect }: { f: FixtureResult; selected: boolean; onSelect: () => void }) {
  return (
    <group data-fixture={f.fixture_id}>
      {f.parts.map((p) => (
        <BoxMesh key={p.id} box={p.box} selected={selected} onClick={onSelect}
          round={f.round && (p.kind === "chimney_stack" || p.kind === "flue" || (f.kind === "chimney" && p.kind === "body"))}
          color={f.kind === "chimney" && p.kind === "body" ? FIXTURE_COLOR.chimney_stack : (FIXTURE_COLOR[p.kind] ?? "#777")} />
      ))}
    </group>
  );
}

/** Karmi 4 listana + lasi/ovilevy: aukkoa ei täytetä umpinaisella laatikolla. Kaikki Box3 on akselinsuuntaisia. */
export function frameParts(frame: Box3, withSill: boolean): { id: string; box: Box3; kind: "bar" | "pane" }[] {
  const dx = frame.max.x - frame.min.x, dy = frame.max.y - frame.min.y;
  const alongX = dx >= dy;
  const W = alongX ? dx : dy;
  const t = Math.min(55, W / 4);
  const mk = (a0: number, a1: number, z0: number, z1: number, depthFrac?: [number, number]): Box3 => {
    const o0 = alongX ? frame.min.y : frame.min.x, o1 = alongX ? frame.max.y : frame.max.x;
    const w0 = alongX ? frame.min.x : frame.min.y;
    const [d0, d1] = depthFrac ? [o0 + (o1 - o0) * depthFrac[0], o0 + (o1 - o0) * depthFrac[1]] : [o0, o1];
    return alongX
      ? { min: { x: w0 + a0, y: d0, z: z0 }, max: { x: w0 + a1, y: d1, z: z1 } }
      : { min: { x: d0, y: w0 + a0, z: z0 }, max: { x: d1, y: w0 + a1, z: z1 } };
  };
  const z0 = frame.min.z, z1 = frame.max.z;
  const parts: { id: string; box: Box3; kind: "bar" | "pane" }[] = [
    { id: "l", box: mk(0, t, z0, z1), kind: "bar" }, { id: "r", box: mk(W - t, W, z0, z1), kind: "bar" },
    { id: "t", box: mk(t, W - t, z1 - t, z1), kind: "bar" },
  ];
  if (withSill) parts.push({ id: "b", box: mk(t, W - t, z0, z0 + t), kind: "bar" });
  parts.push({ id: "pane", box: mk(t, W - t, withSill ? z0 + t : z0, z1 - t, [0.45, 0.55]), kind: "pane" });
  return parts;
}

function OpeningMesh({ d, selected, onSelect }: { d: OpeningDetailResult; selected: boolean; onSelect: () => void }) {
  return (
    <group data-opening-detail={d.opening_id}>
      {d.frame && frameParts(d.frame, d.kind === "window").map((p) => (
        <BoxMesh key={p.id} box={p.box} edges={p.kind === "bar"} selected={selected && p.kind === "bar"} onClick={onSelect}
          color={p.kind === "bar" ? "#f1efe9" : d.kind === "window" ? "#bfe3f5" : "#7a5a3a"} opacity={p.kind === "pane" ? (d.kind === "window" ? 0.35 : 0.95) : 1} />
      ))}
      {d.trims.flatMap((t) => t.pieces.map((p) => (
        <BoxMesh key={`${t.side}-${p.id}`} box={p.box} color={t.side === "exterior" ? "#efe6d2" : "#d9c9a8"} onClick={onSelect} selected={selected} />
      )))}
    </group>
  );
}

export default function FixturesAndOpenings3D({ model, selection, select, hideOpenings = false }: { model: GeneratedModel; selection: Selection; select: (s: Selection) => void; hideOpenings?: boolean }) {
  return (
    <group>
      {(model.fixtures ?? []).map((f) => (
        <FixtureMesh key={f.fixture_id} f={f} selected={selection?.kind === "fixture" && selection.id === f.fixture_id} onSelect={() => select({ kind: "fixture", id: f.fixture_id })} />
      ))}
      {!hideOpenings && (model.opening_details ?? []).map((d) => (
        <OpeningMesh key={d.opening_id} d={d} selected={selection?.kind === "opening" && selection.id === d.opening_id} onSelect={() => select({ kind: "opening", id: d.opening_id })} />
      ))}
    </group>
  );
}
