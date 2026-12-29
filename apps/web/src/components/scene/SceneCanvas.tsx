"use client";
import { Canvas, useThree, type ThreeEvent } from "@react-three/fiber";
import { OrbitControls, PerspectiveCamera } from "@react-three/drei";
import { useDeferredValue, useEffect, useImperativeHandle, useMemo, useRef, useState, type Ref } from "react";
import * as THREE from "three";
import type { FoundationResult, Terrace } from "@/types";
import { groundDrop } from "@/lib/foundation";
import { cameraPitch, hitGround, LAND, padHeight, verticalFov, type Footprint, type LandscapeKind, type Placement, type SceneState } from "@/lib/scene";
import Foundation3D from "../Foundation3D";
import { BuildingMeshes, HumanScale } from "../View3D";
import Landscape, { LIGHTING, sunDirection } from "./Landscape";

export interface SceneCapture { capture: (width: number, caption: string) => Promise<Blob | null> }
export interface PhotoLayer { canvas: HTMLCanvasElement; tone: { level: number; tint: [number, number, number] } }
interface Props {
  scene: SceneState; place: Placement; fp: Footprint; foundation: FoundationResult | null; terraces: Terrace[];
  photo: PhotoLayer | null; mask: HTMLCanvasElement | null; onMove: (p: { x: number; z: number }) => void; ref?: Ref<SceneCapture>;
}
type Vec3 = [number, number, number];

/** Etäisyys (m) rakennuksen kierrettyyn ulkorajaan, sisällä negatiivinen. */
function edgeDistance(at: { x: number; z: number }, rot: number, w: number, d: number) {
  const c = Math.cos(rot), s = Math.sin(rot);
  return (x: number, z: number) => {
    const dx = x - at.x, dz = z - at.z, qx = Math.abs(dx * c - dz * s) - w / 2, qz = Math.abs(dx * s + dz * c) - d / 2;
    return Math.hypot(Math.max(qx, 0), Math.max(qz, 0)) + Math.min(Math.max(qx, qz), 0);
  };
}

/** Aurinko ja taivaanvalo; varjokartta seuraa rakennusta. */
function Lights({ at, r, dir, sun, sunPower, sky, skyColor, ground }: { at: Vec3; r: number; dir: Vec3; sun: THREE.ColorRepresentation; sunPower: number; sky: number; skyColor: THREE.ColorRepresentation; ground: string }) {
  const [target] = useState(() => new THREE.Object3D());
  const b = r + 9;
  return (
    <>
      <hemisphereLight args={[skyColor, ground, sky]} />
      <primitive object={target} position={at} />
      <directionalLight key={Math.round(b)} target={target} position={[at[0] + dir[0] * 70, at[1] + dir[1] * 70, at[2] + dir[2] * 70]} color={sun} intensity={sunPower} castShadow
        shadow-mapSize={[2048, 2048]} shadow-bias={-0.0004} shadow-normalBias={0.03} shadow-radius={4}
        shadow-camera-left={-b} shadow-camera-right={b} shadow-camera-top={b} shadow-camera-bottom={-b} shadow-camera-near={1} shadow-camera-far={160} />
    </>
  );
}

/** Pehmeä kosketusvarjo rakennuksen alla ja vieressä: ilman sitä rakennus näyttää leijuvan. */
function ContactShadow({ w, d, strength }: { w: number; d: number; strength: number }) {
  const mat = useMemo(() => new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2,
    uniforms: { h: { value: new THREE.Vector2(w / 2, d / 2) }, k: { value: strength } },
    vertexShader: "varying vec2 p; void main(){ p=position.xy; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }",
    fragmentShader: "uniform vec2 h; uniform float k; varying vec2 p; void main(){ vec2 q=abs(p)-h; float e=length(max(q,0.)); float a=1.-smoothstep(0.,1.3,e); gl_FragColor=vec4(0.,0.,0.,a*a*k); }",
  }), [w, d, strength]);
  return <mesh material={mat} rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.025, 0]} renderOrder={1}><planeGeometry args={[w + 3, d + 3]} /></mesh>;
}

function PhotoBackground({ photo, mask }: { photo: PhotoLayer; mask: HTMLCanvasElement | null }) {
  const tex = useMemo(() => { const x = new THREE.CanvasTexture(photo.canvas); x.colorSpace = THREE.SRGBColorSpace; return x; }, [photo]);
  const fg = useMemo(() => mask && new THREE.ShaderMaterial({
    transparent: true, depthTest: false, depthWrite: false,
    uniforms: { img: { value: tex }, mask: { value: new THREE.CanvasTexture(mask) } },
    vertexShader: "varying vec2 u; void main(){ u=position.xy*.5+.5; gl_Position=vec4(position.xy,0.,1.); }",
    fragmentShader: "uniform sampler2D img; uniform sampler2D mask; varying vec2 u; void main(){ gl_FragColor=vec4(texture2D(img,u).rgb, texture2D(mask,u).a);\n#include <colorspace_fragment>\n}",
  }), [mask, tex]);
  useEffect(() => () => tex.dispose(), [tex]);
  return (
    <>
      <primitive object={tex} attach="background" />
      {fg && <mesh material={fg} renderOrder={1000} frustumCulled={false}><planeGeometry args={[2, 2]} /></mesh>}
    </>
  );
}

function Capture({ out }: { out: Ref<SceneCapture> | undefined }) {
  const get = useThree((s) => s.get);
  useImperativeHandle(out, () => ({
    capture: async (width, caption) => {
      const { gl, scene, camera, size } = get(), cam = camera as THREE.PerspectiveCamera;
      const W = Math.round(width), H = Math.round((width * size.height) / size.width), ratio = gl.getPixelRatio();
      const c = document.createElement("canvas"); c.width = W; c.height = H;
      const g = c.getContext("2d");
      try {
        gl.setPixelRatio(1); gl.setSize(W, H, false); gl.render(scene, cam);
        g?.drawImage(gl.domElement, 0, 0); // samassa tehtävässä kuin piirto: puskuri on vielä tallella
      } finally { gl.setPixelRatio(ratio); gl.setSize(size.width, size.height, false); gl.render(scene, cam); }
      if (!g) return null;
      const fs = Math.max(14, Math.round(Math.max(W, H) / 90));
      g.font = `${fs}px sans-serif`; g.fillStyle = "rgba(255,255,255,.9)"; g.shadowColor = "rgba(0,0,0,.7)"; g.shadowBlur = fs / 3; g.fillText(caption, fs, H - fs);
      return new Promise<Blob | null>((ok) => c.toBlob(ok, "image/png"));
    },
  }), [get]);
  return null;
}

function Content({ scene, place, fp, foundation, terraces, photo, mask, onMove }: Omit<Props, "ref">) {
  const get = useThree((s) => s.get);
  const grab = useRef<{ dx: number; dz: number } | null>(null);
  const isPhoto = scene.kind === "photo", land = isPhoto ? null : (scene.kind as LandscapeKind);
  const rot = (place.rot * Math.PI) / 180, drop = groundDrop(foundation);
  const slow = useDeferredValue(place);
  // maasto lasketaan uudelleen vain sijainnin tai kierron muuttuessa ja vasta, kun siirto ehtii (deferred)
  const at = useMemo(() => ({ x: slow.x, z: slow.z }), [slow.x, slow.z]);
  const edge = useMemo(() => edgeDistance(at, (slow.rot * Math.PI) / 180, fp.w, fp.d), [at, slow.rot, fp.w, fp.d]);
  const y = land ? padHeight(land, place, fp.r) : 0;
  const L = LIGHTING[scene.light], dir = sunDirection(place.sun, L.elevation);
  const tone = photo?.tone, lvl = (tone?.level ?? 1) * scene.cam.brightness;
  const skyTint = useMemo(() => new THREE.Color(...(tone?.tint ?? [1, 1, 1])), [tone]);
  const building = useMemo(() => (
    <group position={[-fp.cx, 0, fp.cy]}><BuildingMeshes presentation /><Foundation3D foundation={foundation} terraces={terraces} buried={!isPhoto} /></group>
  ), [fp.cx, fp.cy, foundation, terraces, isPhoto]);

  const setOrbit = (on: boolean) => { const c = get().controls as unknown as { enabled: boolean } | null; if (c) c.enabled = on; };
  const hit = (e: ThreeEvent<PointerEvent>) => hitGround(e.ray.origin, e.ray.direction, y);
  const down = (e: ThreeEvent<PointerEvent>) => {
    const h = hitGround(e.ray.origin, e.ray.direction, y) ?? { x: e.point.x, z: e.point.z };
    e.stopPropagation(); setOrbit(false);
    (e.target as unknown as Element).setPointerCapture(e.pointerId);
    grab.current = { dx: place.x - h.x, dz: place.z - h.z };
  };
  const move = (e: ThreeEvent<PointerEvent>) => {
    if (!grab.current) return;
    e.stopPropagation();
    const h = hit(e);
    if (h) onMove({ x: h.x + grab.current.dx, z: h.z + grab.current.dz });
  };
  const up = () => { grab.current = null; setOrbit(true); };

  return (
    <>
      {land ? (
        <>
          <Landscape kind={land} light={scene.light} sun={dir} at={at} r={fp.r} edge={edge} />
          <Lights at={[place.x, y, place.z]} r={fp.r} dir={dir} sun={L.sun} sunPower={L.sunPower} sky={L.sky} skyColor={scene.light === "evening" ? "#dcd6e0" : L.horizon} ground={LAND[land].snow ? "#c8d4e0" : "#5b5a40"} />
          <OrbitControls makeDefault enablePan={false} target={[0, y + 1.7, 0]} minDistance={fp.r + 2} maxDistance={fp.r * 2 + 34} maxPolarAngle={Math.PI / 2 - 0.02} />
        </>
      ) : (
        <>
          {photo && <PhotoBackground photo={photo} mask={mask} />}
          <Lights at={[place.x, 0, place.z]} r={fp.r} dir={dir} sun={skyTint} sunPower={L.sunPower * lvl} sky={L.sky * lvl * 1.3} skyColor={skyTint} ground="#6b6656" />
          <mesh rotation={[-Math.PI / 2, 0, 0]} position={[place.x, 0, place.z]} receiveShadow><planeGeometry args={[160, 160]} /><shadowMaterial transparent opacity={scene.cam.shadow} /></mesh>
        </>
      )}
      <group position={[place.x, y, place.z]} rotation={[0, rot, 0]}>
        <ContactShadow w={fp.w} d={fp.d} strength={(isPhoto ? scene.cam.shadow : 0.5) * (foundation?.piers.length ? 0.8 : 1)} />
        <group position={[0, drop, 0]} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}>{building}</group>
        {scene.human && <HumanScale at={[fp.w / 2 + 1.6, 0, fp.d / 2 + 0.6]} />}
      </group>
    </>
  );
}

export default function SceneCanvas({ ref, ...p }: Props) {
  const isPhoto = p.scene.kind === "photo", d = p.fp.r * 1.9 + 7;
  const aspect = p.photo ? p.photo.canvas.width / p.photo.canvas.height : 1.5, fov = verticalFov(p.scene.cam.focal, aspect);
  return (
    <Canvas key={isPhoto ? "photo" : "land"} shadows frameloop="demand" dpr={[1, 1.5]} gl={{ toneMapping: THREE.NeutralToneMapping }}
      camera={{ position: [d * 0.55, 3.4, d * 0.85], fov: 42, near: 0.2, far: 1200 }} style={{ touchAction: "none" }}>
      {isPhoto && <PerspectiveCamera makeDefault fov={fov} near={0.2} far={1200} position={[0, p.scene.cam.height, 0]} rotation={[cameraPitch(p.scene.cam.horizon, fov), 0, 0]} />}
      <Content {...p} />
      <Capture out={ref} />
    </Canvas>
  );
}
