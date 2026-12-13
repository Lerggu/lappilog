"use client";
import { Line } from "@react-three/drei";
import { useMemo } from "react";
import * as THREE from "three";
import type { BuildingSpec, GeneratedModel } from "@/types";
import { toLocal, type P } from "@/lib/site";

const S = 0.001;

/** Tontti 3D:ssä rakennuksen paikallisessa koordinaatistossa (hirret pysyvät paikallaan; tontti muunnetaan käänteisesti):
 *  maanpinta tontin muotoisena, tonttiraja viivana, rakennusalat katkoviivana ja muut rakennukset massoina.
 *  EI data-*-attribuutteja three-objekteille. */
export default function Site3D({ spec, model }: { spec: BuildingSpec; model: GeneratedModel }) {
  const site = spec.site;
  const pl = site?.placement;
  const boundary = useMemo(() => (site && pl ? site.boundary.map((p) => toLocal(p, pl)) : []), [site, pl]);
  const ground = useMemo(() => {
    if (boundary.length < 3) return null;
    const g = new THREE.ShapeGeometry(new THREE.Shape(boundary.map((p) => new THREE.Vector2(p.x * S, p.y * S))));
    g.rotateX(-Math.PI / 2);
    return g;
  }, [boundary]);
  const others = useMemo(() => {
    if (!pl || !model.site) return [];
    return model.site.buildings.filter((b) => !b.is_main).map((b) => {
      const poly: P[] = b.polygon.map((p) => toLocal(p, pl));
      const h = (b.height_mm ?? 3000) * S;
      const g = new THREE.ExtrudeGeometry(new THREE.Shape(poly.map((p) => new THREE.Vector2(p.x * S, p.y * S))), { depth: h, bevelEnabled: false });
      g.rotateX(-Math.PI / 2);
      return { id: b.id, g };
    });
  }, [model.site, pl]);
  if (!site || !pl) return null;
  const ring = (ps: P[], y: number): [number, number, number][] => [...ps, ps[0]].map((p) => [p.x * S, y, -p.y * S]);
  return (
    <group>
      {ground && <mesh geometry={ground} position={[0, 0.005, 0]} receiveShadow><meshStandardMaterial color="#b9cf9a" /></mesh>}
      {boundary.length >= 3 && <Line points={ring(boundary, 0.03)} color="#15803d" lineWidth={3} />}
      {site.building_areas.map((a) => (
        <Line key={a.id} points={ring(a.polygon.map((p) => toLocal(p, pl)), 0.04)} color="#2563eb" lineWidth={2} dashed dashSize={0.4} gapSize={0.2} />
      ))}
      {others.map((o) => (
        <mesh key={o.id} geometry={o.g} castShadow receiveShadow>
          <meshStandardMaterial color="#a8a29e" transparent opacity={0.85} />
          <lineSegments><edgesGeometry args={[o.g]} /><lineBasicMaterial color="#44403c" /></lineSegments>
        </mesh>
      ))}
    </group>
  );
}
