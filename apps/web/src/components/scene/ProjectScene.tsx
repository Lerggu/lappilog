"use client";
import { useStore } from "@/lib/store";
import { useProjectFoundation } from "../FoundationControls";
import SceneView from "./SceneView";

/** Suunnittelijan maisemavälilehti: oma maisema ja kuva jokaiselle projektille. */
export default function ProjectScene() {
  const id = useStore((s) => s.projectId) ?? "demo";
  const foundation = useProjectFoundation();
  return <SceneView key={id} storageKey={`project:${id}`} foundation={foundation} />;
}
