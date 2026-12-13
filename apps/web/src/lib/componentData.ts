"use client";
import { useEffect, useState } from "react";
import { useStore } from "./store";
import { buildComponentQuery, type ComponentItem, type ComponentPage, type ComponentQuery, type TemplatesResponse } from "./components";
import type { Backend } from "./api";
import { t } from "@/i18n";

/** Kirjastodata on staattista (versioitu): välimuisti elää istunnon, avaimena haku. Virhe ei jää välimuistiin. */
const pages = new Map<string, Promise<ComponentPage>>();
const products = new Map<string, Promise<ComponentItem>>();
let templatesP: Promise<TemplatesResponse> | null = null;

export function fetchComponents(backend: Backend, q: ComponentQuery): Promise<ComponentPage> {
  const key = buildComponentQuery(q);
  let p = pages.get(key);
  if (!p) { p = backend.listComponents(q); pages.set(key, p); p.catch(() => pages.delete(key)); }
  return p;
}
export function fetchProduct(backend: Backend, id: string): Promise<ComponentItem> {
  let p = products.get(id);
  if (!p) { p = backend.getComponent(id); products.set(id, p); p.catch(() => products.delete(id)); }
  return p;
}
export function fetchTemplates(backend: Backend): Promise<TemplatesResponse> {
  if (!templatesP) { templatesP = backend.listTemplates(); templatesP.catch(() => { templatesP = null; }); }
  return templatesP;
}
export function clearComponentCache() { pages.clear(); products.clear(); templatesP = null; }

export interface Loaded<T> { data: T | null; loading: boolean; error: string | null }

/** Hakee komponenttisivun; q = null ohittaa haun. */
export function useComponents(q: ComponentQuery | null): Loaded<ComponentPage> {
  const backend = useStore((s) => s.backend);
  const key = q ? buildComponentQuery(q) : null;
  const [st, setSt] = useState<{ key: string | null; data: ComponentPage | null; error: string | null }>({ key: null, data: null, error: null });
  useEffect(() => {
    if (!q || key === null) return;
    let alive = true;
    fetchComponents(backend, q).then((data) => { if (alive) setSt({ key, data, error: null }); })
      .catch((e: unknown) => { if (alive) setSt({ key, data: null, error: e instanceof Error ? e.message : t("compdata.haku_epaonnistui") }); });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [backend, key]);
  const fresh = st.key === key;
  return { data: fresh ? st.data : null, loading: key !== null && !fresh, error: fresh ? st.error : null };
}

/** Yksittäinen tuote id:llä (null = ei hakua; hakuvirhe → null). */
export function useProduct(id: string | null | undefined): ComponentItem | null {
  const backend = useStore((s) => s.backend);
  const [st, setSt] = useState<{ id: string | null; item: ComponentItem | null }>({ id: null, item: null });
  useEffect(() => {
    if (!id) return;
    let alive = true;
    fetchProduct(backend, id).then((item) => { if (alive) setSt({ id, item }); }).catch(() => { if (alive) setSt({ id, item: null }); });
    return () => { alive = false; };
  }, [backend, id]);
  return id && st.id === id ? st.item : null;
}

export function useTemplates(): Loaded<TemplatesResponse> {
  const backend = useStore((s) => s.backend);
  const [st, setSt] = useState<Loaded<TemplatesResponse>>({ data: null, loading: true, error: null });
  useEffect(() => {
    let alive = true;
    fetchTemplates(backend).then((data) => { if (alive) setSt({ data, loading: false, error: null }); })
      .catch((e: unknown) => { if (alive) setSt({ data: null, loading: false, error: e instanceof Error ? e.message : t("compdata.mallien_haku_epaonnistui") }); });
    return () => { alive = false; };
  }, [backend]);
  return st;
}
