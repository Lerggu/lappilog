"use client";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { fmtNumber, t } from "@/i18n";
import { allWalls } from "@/lib/geometry";
import {
  buildingFootprint, CAM_LIMITS, checkPhoto, clampPlacement, DEFAULT_SCENE, fitSize, LANDSCAPES, LIGHTS, PHOTO_MAX_SIDE, PHOTO_TYPES, photoTone, placementLimits, placementOf, suggestLandscape,
  type PhotoCam, type PhotoError, type Placement, type SceneKind, type SceneState,
} from "@/lib/scene";
import { loadScene, saveSceneBlob, saveSceneState } from "@/lib/sceneStorage";
import { useStore } from "@/lib/store";
import FoundationControls, { type FoundationUi } from "../FoundationControls";
import SceneCanvas, { type PhotoLayer, type SceneCapture } from "./SceneCanvas";

const chip = (on: boolean) => `shrink-0 whitespace-nowrap rounded-full border px-2.5 py-1 text-xs focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--brand-primary,#047857)] ${on ? "border-transparent bg-[var(--brand-primary,#047857)] text-[var(--brand-on-primary,#fff)]" : "border-slate-300 bg-white hover:border-slate-500"}`;
const btn = "rounded border border-slate-300 bg-white px-2 py-1 text-xs hover:border-slate-500 disabled:opacity-50";

function Slider({ id, label, value, min, max, step = 1, text, onChange }: { id: string; label: string; value: number; min: number; max: number; step?: number; text: string; onChange: (v: number) => void }) {
  return (
    <label className="block text-xs">
      <span className="flex justify-between"><span>{label}</span><b className="font-medium tabular-nums">{text}</b></span>
      <input type="range" data-testid={`scene-${id}`} className="w-full accent-[var(--brand-primary,#047857)]" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} />
    </label>
  );
}
function Group({ title, children }: { title: string; children: ReactNode }) {
  return <section className="space-y-1.5 border-b pb-2.5 last:border-0"><h3 className="text-xs font-semibold text-slate-700">{title}</h3>{children}</section>;
}

/** Kuvatiedosto → enintään PHOTO_MAX_SIDE-kokoinen canvas (EXIF-kierto huomioiden) ja sävy valaistusta varten. */
async function decode(blob: Blob): Promise<PhotoLayer> {
  const bmp = await createImageBitmap(blob, { imageOrientation: "from-image" });
  const draw = (max: number) => {
    const s = fitSize(bmp.width, bmp.height, max), canvas = document.createElement("canvas");
    canvas.width = s.w; canvas.height = s.h;
    const g = canvas.getContext("2d", { willReadFrequently: max < 100 })!;
    g.drawImage(bmp, 0, 0, s.w, s.h);
    return { canvas, g };
  };
  try {
    const small = draw(48);
    return { canvas: draw(PHOTO_MAX_SIDE).canvas, tone: photoTone(small.g.getImageData(0, 0, small.canvas.width, small.canvas.height).data) };
  } finally { bmp.close(); }
}
const toBlob = (c: HTMLCanvasElement, type: string) => new Promise<Blob | null>((ok) => c.toBlob(ok, type, 0.9));

/** Etualan sivellin: maalattu kohta kuvasta (puu, pensas, aita) jää rakennuksen eteen. */
function MaskPainter({ size, initial, erase, brush, onDone }: { size: { w: number; h: number }; initial: HTMLCanvasElement | null; erase: boolean; brush: number; onDone: (c: HTMLCanvasElement) => void }) {
  const ref = useRef<HTMLCanvasElement>(null), last = useRef<{ x: number; y: number } | null>(null);
  const [first] = useState(initial);
  useEffect(() => { if (first) ref.current?.getContext("2d")?.drawImage(first, 0, 0); }, [first]);
  const stroke = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const c = ref.current, g = c?.getContext("2d");
    if (!c || !g) return;
    const b = c.getBoundingClientRect(), x = ((e.clientX - b.left) / b.width) * c.width, y = ((e.clientY - b.top) / b.height) * c.height, p = last.current ?? { x, y };
    g.globalCompositeOperation = erase ? "destination-out" : "source-over";
    g.strokeStyle = "#ef4444"; g.lineCap = "round"; g.lineWidth = (brush / 100) * c.width; g.shadowColor = "#ef4444"; g.shadowBlur = g.lineWidth * 0.12;
    g.beginPath(); g.moveTo(p.x, p.y); g.lineTo(x + 0.01, y); g.stroke();
    last.current = { x, y };
  };
  const end = () => {
    if (!last.current || !ref.current) return;
    last.current = null;
    const copy = document.createElement("canvas"); copy.width = size.w; copy.height = size.h;
    copy.getContext("2d")?.drawImage(ref.current, 0, 0);
    onDone(copy);
  };
  return <canvas ref={ref} width={size.w} height={size.h} data-testid="scene-mask" className="absolute inset-0 h-full w-full cursor-crosshair opacity-45" style={{ touchAction: "none" }}
    onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); stroke(e); }} onPointerMove={(e) => { if (last.current) stroke(e); }} onPointerUp={end} onPointerCancel={end} />;
}

/** Vaakaviiva, jonka käyttäjä vetää kuvan horisonttiin: siitä lasketaan kameran kallistus. */
function HorizonLine({ value, onChange }: { value: number; onChange: (v: number) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const [lo, hi] = CAM_LIMITS.horizon;
  const set = (v: number) => onChange(Math.min(hi, Math.max(lo, v)));
  return (
    <div ref={box} className="pointer-events-none absolute inset-0">
      <div role="slider" tabIndex={0} aria-orientation="vertical" aria-label={t("scene.horizon")} aria-valuemin={Math.round(lo * 100)} aria-valuemax={Math.round(hi * 100)} aria-valuenow={Math.round(value * 100)} data-testid="scene-horizon-line"
        className="pointer-events-auto absolute inset-x-0 flex h-6 -translate-y-1/2 cursor-ns-resize items-center focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-400" style={{ top: `${value * 100}%`, touchAction: "none" }}
        onPointerDown={(e) => e.currentTarget.setPointerCapture(e.pointerId)}
        onPointerMove={(e) => { const b = box.current?.getBoundingClientRect(); if (b && e.currentTarget.hasPointerCapture(e.pointerId)) set((e.clientY - b.top) / b.height); }}
        onKeyDown={(e) => { const d = e.key === "ArrowUp" ? -0.01 : e.key === "ArrowDown" ? 0.01 : 0; if (d) { e.preventDefault(); set(value + d); } }}>
        <span className="w-full border-t-2 border-dashed border-amber-400" /><span className="absolute left-2 rounded bg-amber-400 px-1.5 text-[11px] font-medium text-slate-900">{t("scene.horizon")}</span>
      </div>
    </div>
  );
}

/** Maisemanäkymä: rakennus valmiissa maisemassa tai käyttäjän omassa kuvassa, sijoittelu, valo, perustus hintoineen ja kuvan lataus (docs/SCENE.md). */
export default function SceneView({ storageKey, foundation }: { storageKey: string; foundation: FoundationUi }) {
  const { model, spec } = useStore();
  const [scene, setScene] = useState<SceneState | null>(null);
  const [photo, setPhoto] = useState<PhotoLayer | null>(null);
  const [mask, setMask] = useState<HTMLCanvasElement | null>(null);
  const [error, setError] = useState<PhotoError | "save" | "export" | null>(null);
  const [tool, setTool] = useState<"move" | "horizon" | "paint" | "erase">("move");
  const [brush, setBrush] = useState(5);
  const [maskRev, setMaskRev] = useState(0);
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);
  const cap = useRef<SceneCapture>(null), file = useRef<HTMLInputElement>(null);

  const fp = useMemo(() => {
    if (!model || !spec) return null;
    const walls = model.foundation?.outline ?? allWalls(spec).filter((w) => w.kind === "exterior").flatMap((w) => [w.start, w.end]);
    return buildingFootprint(walls, spec.terraces.flatMap((x) => x.polygon));
  }, [model, spec]);
  const suggested = useMemo(() => suggestLandscape({ sauna: spec?.floors.some((f) => f.rooms.some((r) => r.function === "sauna")) ?? false, areaM2: fp ? fp.w * fp.d : 0 }), [spec, fp]);

  useEffect(() => {
    let live = true;
    void loadScene(storageKey).then(async (s) => {
      const p = s.photo ? await decode(s.photo).catch(() => null) : null, m = p && s.mask ? await decode(s.mask).catch(() => null) : null;
      if (!live) return;
      setPhoto(p); setMask(m?.canvas ?? null);
      setScene(s.state ?? { ...DEFAULT_SCENE, kind: suggested });
    });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- suositus vaikuttaa vain ensimmäiseen avaukseen
  }, [storageKey]);
  useEffect(() => {
    if (!scene) return;
    const id = setTimeout(() => { void saveSceneState(storageKey, scene); }, 400);
    return () => clearTimeout(id);
  }, [scene, storageKey]);

  if (!model || !spec || !fp || !scene) return <div className="p-4 text-sm text-slate-500">…</div>;
  const kind = scene.kind, isPhoto = kind === "photo", place = placementOf(scene, kind, fp.r), lim = placementLimits(kind, fp.r);
  const patch = (p: Partial<SceneState>) => setScene((s) => s && { ...s, ...p });
  const setPlace = (p: Partial<Placement>) => setScene((s) => s && { ...s, place: { ...s.place, [kind]: clampPlacement(kind, { ...placementOf(s, kind, fp.r), ...p }, fp.r) } });
  const setCam = (p: Partial<PhotoCam>) => setScene((s) => s && { ...s, cam: { ...s.cam, ...p } });
  const pick = (k: SceneKind) => { patch({ kind: k }); setTool("move"); setError(null); };

  const load = async (f: File | undefined) => {
    if (!f) return;
    const bad = checkPhoto(f);
    if (bad) { setError(bad); return; }
    setBusy(true); setError(null);
    try {
      const p = await decode(f), blob = await toBlob(p.canvas, "image/jpeg");
      setPhoto(p); setMask(null); setMaskRev((n) => n + 1); setTool("horizon"); patch({ kind: "photo" });
      const ok = await saveSceneBlob(storageKey, "photo", blob) && await saveSceneBlob(storageKey, "mask", null);
      if (!ok) setError("save");
    } catch { setError("decode"); } finally { setBusy(false); }
  };
  const removePhoto = () => { setPhoto(null); setMask(null); setTool("move"); void saveSceneBlob(storageKey, "photo", null); void saveSceneBlob(storageKey, "mask", null); };
  const saveMask = (c: HTMLCanvasElement | null) => { setMask(c); if (c) void toBlob(c, "image/png").then((b) => saveSceneBlob(storageKey, "mask", b)); else { setMaskRev((n) => n + 1); void saveSceneBlob(storageKey, "mask", null); } };
  const download = async () => {
    setBusy(true); setError(null);
    try {
      const blob = await cap.current?.capture(isPhoto && photo ? photo.canvas.width : 1920, t("scene.caption"));
      if (!blob) throw new Error("no image");
      const a = document.createElement("a"), url = URL.createObjectURL(blob);
      a.href = url; a.download = t("scene.file_name"); a.click();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    } catch { setError("export"); } finally { setBusy(false); }
  };

  const empty = isPhoto && !photo;
  const aspect = photo ? photo.canvas.width / photo.canvas.height : 1.5;
  const maskSize = photo ? fitSize(photo.canvas.width, photo.canvas.height, 1024) : { w: 1, h: 1 };
  const painting = tool === "paint" || tool === "erase";
  const m = (v: number) => `${fmtNumber(Math.round(v * 10) / 10)} m`;
  return (
    <div className="@container flex h-full min-h-0 flex-col bg-white" data-testid="scene-view" data-kind={kind}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); void load(e.dataTransfer.files[0]); }}>
      <div className="flex shrink-0 items-center gap-1.5 overflow-x-auto border-b px-2 py-1.5" role="toolbar" aria-label={t("scene.pick")}>
        <button type="button" data-testid="scene-kind-photo" aria-pressed={isPhoto} className={chip(isPhoto)} onClick={() => pick("photo")}>{t("scene.photo")}</button>
        {LANDSCAPES.map((k) => <button key={k} type="button" data-testid={`scene-kind-${k}`} aria-pressed={kind === k} className={chip(kind === k)} onClick={() => pick(k)}>{t(`scene.${k}`)}{k === suggested && ` · ${t("scene.suggested")}`}</button>)}
      </div>
      <input ref={file} type="file" accept={PHOTO_TYPES.join(",")} className="hidden" data-testid="scene-file" onChange={(e) => { void load(e.target.files?.[0]); e.target.value = ""; }} />
      <div className="flex min-h-0 flex-1 flex-col @2xl:flex-row">
        <div className={`relative flex min-h-0 flex-1 items-center justify-center overflow-hidden ${isPhoto ? "bg-slate-800" : ""}`} style={{ containerType: "size" }}>
          {empty ? (
            <button type="button" onClick={() => file.current?.click()} disabled={busy} data-testid="scene-drop"
              className={`m-4 max-w-md rounded-lg border-2 border-dashed p-6 text-center text-sm ${over ? "border-amber-400 bg-slate-700" : "border-slate-500"} text-white`}>
              <b className="block text-base">{t("scene.upload")}</b><span className="mt-1 block text-slate-200">{t("scene.upload_hint")}</span>
            </button>
          ) : (
            <div className="relative" data-testid="scene-stage" style={isPhoto ? { width: `min(100cqw, calc(100cqh * ${aspect}))`, aspectRatio: aspect } : { width: "100%", height: "100%" }}>
              <SceneCanvas ref={cap} scene={scene} place={place} fp={fp} foundation={model.foundation ?? null} terraces={spec.terraces} photo={photo} mask={mask} onMove={setPlace} />
              {isPhoto && tool === "horizon" && <HorizonLine value={scene.cam.horizon} onChange={(horizon) => setCam({ horizon })} />}
              {isPhoto && painting && <MaskPainter key={maskRev} size={maskSize} initial={mask} erase={tool === "erase"} brush={brush} onDone={saveMask} />}
            </div>
          )}
          {!empty && <p className="pointer-events-none absolute bottom-2 left-2 right-2 text-center text-[11px] text-white [text-shadow:0_0_4px_#000]">{t(isPhoto && tool === "horizon" ? "scene.hint_horizon" : painting ? "scene.hint_paint" : isPhoto ? "scene.hint_photo" : "scene.hint_land")}</p>}
        </div>
        <aside className="max-h-[46%] shrink-0 space-y-2.5 overflow-y-auto border-t p-2.5 @2xl:max-h-none @2xl:w-60 @2xl:border-l @2xl:border-t-0" aria-label={t("scene.settings")}>
          {error && <p role="alert" data-testid="scene-error" className="rounded bg-amber-50 px-2 py-1 text-xs text-amber-900">{t(`scene.err_${error}`)}</p>}
          <Group title={t("found.title")}><FoundationControls ui={foundation} /></Group>
          {isPhoto && photo && (
            <Group title={t("scene.photo")}>
              <div className="flex flex-wrap gap-1.5">
                {(["move", "horizon", "paint", "erase"] as const).map((k) => <button key={k} type="button" data-testid={`scene-tool-${k}`} aria-pressed={tool === k} className={chip(tool === k)} onClick={() => setTool(k)}>{t(`scene.tool_${k}`)}</button>)}
              </div>
              {painting && <Slider id="brush" label={t("scene.brush")} min={1} max={20} value={brush} text={`${brush} %`} onChange={setBrush} />}
              {mask && <button type="button" className={btn} data-testid="scene-mask-clear" onClick={() => saveMask(null)}>{t("scene.mask_clear")}</button>}
              <Slider id="height" label={t("scene.cam_height")} min={CAM_LIMITS.height[0]} max={CAM_LIMITS.height[1]} step={0.1} value={scene.cam.height} text={m(scene.cam.height)} onChange={(height) => setCam({ height })} />
              <Slider id="focal" label={t("scene.focal")} min={CAM_LIMITS.focal[0]} max={CAM_LIMITS.focal[1]} value={scene.cam.focal} text={`${scene.cam.focal} mm`} onChange={(focal) => setCam({ focal })} />
              <Slider id="brightness" label={t("scene.brightness")} min={CAM_LIMITS.brightness[0]} max={CAM_LIMITS.brightness[1]} step={0.05} value={scene.cam.brightness} text={`${Math.round(scene.cam.brightness * 100)} %`} onChange={(brightness) => setCam({ brightness })} />
              <Slider id="shadow" label={t("scene.shadow")} min={CAM_LIMITS.shadow[0]} max={CAM_LIMITS.shadow[1]} step={0.05} value={scene.cam.shadow} text={`${Math.round(scene.cam.shadow * 100)} %`} onChange={(shadow) => setCam({ shadow })} />
              <div className="flex gap-1.5"><button type="button" className={btn} disabled={busy} onClick={() => file.current?.click()}>{t("scene.photo_change")}</button><button type="button" className={btn} data-testid="scene-photo-remove" onClick={removePhoto}>{t("scene.photo_remove")}</button></div>
            </Group>
          )}
          {!empty && (
            <>
              <Group title={t("scene.placement")}>
                <Slider id="rot" label={t("scene.rot")} min={0} max={359} value={Math.round(place.rot)} text={`${Math.round(place.rot)}°`} onChange={(rot) => setPlace({ rot })} />
                <Slider id="x" label={t("scene.x")} min={Math.max(lim.x[0], -40)} max={Math.min(lim.x[1], 40)} step={0.1} value={place.x} text={m(place.x)} onChange={(x) => setPlace({ x })} />
                <Slider id="z" label={t(isPhoto ? "scene.distance" : "scene.z")} min={isPhoto ? fp.r + 1 : lim.z[0]} max={isPhoto ? 120 : lim.z[1]} step={0.1} value={isPhoto ? -place.z : place.z} text={m(isPhoto ? -place.z : place.z)} onChange={(v) => setPlace({ z: isPhoto ? -v : v })} />
              </Group>
              <Group title={t("scene.light")}>
                <div className="flex flex-wrap gap-1.5">{LIGHTS.map((k) => <button key={k} type="button" data-testid={`scene-light-${k}`} aria-pressed={scene.light === k} className={chip(scene.light === k)} onClick={() => patch({ light: k })}>{t(`scene.light_${k}`)}</button>)}</div>
                <Slider id="sun" label={t("scene.sun")} min={0} max={359} value={Math.round(place.sun)} text={`${Math.round(place.sun)}°`} onChange={(sun) => setPlace({ sun })} />
                <label className="flex items-center gap-1.5 text-xs"><input type="checkbox" checked={scene.human} onChange={(e) => patch({ human: e.target.checked })} />{t("scene.human")}</label>
              </Group>
              <button type="button" disabled={busy} data-testid="scene-download" onClick={() => void download()} className="w-full rounded bg-[var(--brand-primary,#047857)] px-3 py-2 text-sm font-medium text-[var(--brand-on-primary,#fff)] disabled:opacity-50">{t("scene.download")}</button>
            </>
          )}
          <p className="text-[11px] leading-snug text-slate-600">{t("scene.note")}{isPhoto && ` ${t("scene.privacy")}`}</p>
        </aside>
      </div>
    </div>
  );
}
