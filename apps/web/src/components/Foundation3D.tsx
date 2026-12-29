"use client";
import { useMemo } from "react";
import * as THREE from "three";
import type { FoundationResult, Terrace } from "@/types";
import { edgePosts, groundDrop } from "@/lib/foundation";

const S = 0.001;
/** Perustus jatkuu hieman maan sisään, jotta epätasainen maanpinta ei jätä rakoa. */
const DEPTH = 0.35;

/** Perustuksen näkyvä osa mallin luonnosmitoista: sokkeli / laatan reuna, pilarit tai ruuvipaalut sekä terassin tolpat. */
export default function Foundation3D({ foundation, terraces, buried = true }: { foundation: FoundationResult | null | undefined; terraces: Terrace[]; /** false: valokuvan päällä ei ole maanpintaa peittämässä maanalaista osaa. */ buried?: boolean }) {
  const h = groundDrop(foundation), BURY = buried ? DEPTH : 0;
  const plinth = useMemo(() => {
    if (!foundation || foundation.piers.length) return null;
    const shape = new THREE.Shape(foundation.outline.map((p) => new THREE.Vector2(p.x * S, p.y * S)));
    const g = new THREE.ExtrudeGeometry(shape, { depth: h + BURY, bevelEnabled: false });
    g.rotateX(-Math.PI / 2);
    return g;
  }, [foundation, h, BURY]);
  if (!foundation) return null;
  const len = h + BURY, y = -h - BURY + len / 2, screw = foundation.system === "screw_piles";
  return (
    <group userData={{ foundation: foundation.system }}>
      {plinth && <mesh geometry={plinth} position={[0, -h - BURY - 0.002, 0]} castShadow receiveShadow><meshStandardMaterial color={foundation.system === "slab" ? "#b3b1ab" : "#a3a19b"} roughness={0.95} /></mesh>}
      {foundation.piers.map((p, i) => (
        <group key={i} position={[p.x * S, 0, -p.y * S]}>
          <mesh position={[0, y, 0]} castShadow receiveShadow>
            {screw ? <cylinderGeometry args={[0.045, 0.045, len, 12]} /> : <boxGeometry args={[0.2, len, 0.2]} />}
            <meshStandardMaterial color={screw ? "#8f979d" : "#aaa8a2"} metalness={screw ? 0.6 : 0} roughness={screw ? 0.45 : 0.95} />
          </mesh>
          {screw && <mesh position={[0, -0.01, 0]} castShadow><boxGeometry args={[0.2, 0.02, 0.2]} /><meshStandardMaterial color="#8f979d" metalness={0.6} roughness={0.45} /></mesh>}
        </group>
      ))}
      {terraces.flatMap((tr) => {
        const top = tr.level_mm * S - 0.12, L = top + h + BURY;
        return top + h > 0 ? edgePosts(tr.polygon).map((p, i) => (
          <mesh key={`${tr.id}-${i}`} position={[p.x * S, top - L / 2, -p.y * S]} castShadow><boxGeometry args={[0.1, L, 0.1]} /><meshStandardMaterial color="#7a5f47" /></mesh>
        )) : [];
      })}
    </group>
  );
}
