"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { getLocale, t } from "@/i18n";
import { ApiError } from "@/lib/api";
import {
  cfgRedo, cfgUndo, createCfgSession, createCfgShare, getCfgDeltas, getCfgOptions, getCfgSession, getDefaultSlug, patchCfgConfig, readShareCode,
  sharePath, submitCfgQuote, type CfgConfig, type CfgDeltas, type CfgOptions, type CfgParams, type CfgPatch, type CfgQuoteBody, type CfgState,
} from "@/lib/configurator";

const DEBOUNCE_MS = 250;
const tokenKey = (slug: string) => `lappilog.cfg.${slug}`;

export type Phase = { k: "loading" } | { k: "fatal"; msg: string } | { k: "ready" };
const isCode = (e: unknown, ...codes: string[]) => e instanceof ApiError && codes.includes(e.code);

/** Virhe → käyttäjälle näytettävä teksti (tunnetut koodit omilla käännöksillä, muuten palvelimen käännetty viesti). */
export function cfgErrorText(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.code === "RATE_LIMITED") return t("cfg.err_rate");
    if (e.code === "EMBED_LIMIT") return t("cfg.err_limit");
    if (e.code === "BUSY") return t("cfg.err_busy");
    if (e.code === "CONFIG_INVALID" || e.code === "CONFIG_OPTION_UNAVAILABLE" || e.code === "VALIDATION_ERROR") return t("cfg.err_invalid");
    if (e.code === "EMBED_SESSION_LOCKED") return t("cfg.locked");
    return e.message;
  }
  return e instanceof Error ? e.message : t("err.unknown");
}

/** Konfiguraattorin tila ja API-kutsut: istunto, jonotetut muutokset (järjestys säilyy), viivästetyt liukusäätimet, deltat ja kumoa/palauta. */
export function useConfigurator(slugProp: string | undefined, viaDefault: boolean) {
  const [phase, setPhase] = useState<Phase>({ k: "loading" });
  const [slug, setSlug] = useState<string | null>(slugProp ?? null);
  const [options, setOptions] = useState<CfgOptions | null>(null);
  const [st, setSt] = useState<CfgState | null>(null);
  const [pending, setPending] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [draft, setDraft] = useState<Record<string, number>>({});
  const [deltas, setDeltas] = useState<Record<string, { hash: string; data: CfgDeltas }>>({});
  const [sentRef, setSentRef] = useState<string | null>(null);
  const tokenRef = useRef<string | null>(null);
  const slugRef = useRef<string | null>(slugProp ?? null);
  const stRef = useRef<CfgState | null>(null);
  const chain = useRef<Promise<void>>(Promise.resolve());
  const started = useRef(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const draftRef = useRef<Record<string, number>>({});
  const inflight = useRef(new Set<string>());

  const commit = useCallback((s: CfgState, sentParams?: CfgParams) => {
    stRef.current = s;
    setSt(s);
    if (sentParams) {
      const cur = draftRef.current;
      const rest: Record<string, number> = {};
      for (const [k, v] of Object.entries(cur)) if (sentParams[k] !== v) rest[k] = v;
      draftRef.current = rest;
      setDraft(rest);
    }
  }, []);
  const clearDraft = useCallback(() => { draftRef.current = {}; setDraft({}); }, []);
  const saveToken = (s: string, tok: string) => { try { window.sessionStorage.setItem(tokenKey(s), tok); } catch { /* ei tallennusta */ } };

  // ---- alustus
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    (async () => {
      try {
        let s = slugProp;
        if (!s) s = (await getDefaultSlug()).default_slug;
        slugRef.current = s; setSlug(s);
        const lang = getLocale();
        setOptions(await getCfgOptions(s, lang));
        let tok: string | null = null;
        try { tok = window.sessionStorage.getItem(tokenKey(s)); } catch { /* ei tallennusta */ }
        let state: (CfgState & { session_token?: string }) | null = null;
        const share = readShareCode(window.location.search);
        if (share) {
          try { state = await createCfgSession(s, { language: lang, share_code: share }); }
          catch (e) { if (isCode(e, "NOT_FOUND")) setNotice(t("cfg.err_share_gone")); else throw e; }
          // koodi pois osoitteesta, jotta uudelleenlataus ei korvaa muokattua luonnosta
          try { const u = new URL(window.location.href); u.searchParams.delete("c"); u.searchParams.delete("k"); window.history.replaceState(null, "", u.pathname + u.search); } catch { /* ohita */ }
        } else if (tok) {
          try { state = await getCfgSession(s, tok); state = { ...state, session_token: tok }; } catch { tok = null; }
        }
        if (!state) state = await createCfgSession(s, { language: lang });
        tokenRef.current = state.session_token ?? tok;
        if (tokenRef.current) saveToken(s, tokenRef.current);
        commit(state);
        setPhase({ k: "ready" });
      } catch (e) {
        const msg = isCode(e, "NOT_FOUND") ? t("cfg.not_found") : isCode(e, "ORIGIN_NOT_ALLOWED") ? t("cfg.origin_blocked") : e instanceof ApiError && e.status === 0 ? e.message : t("cfg.session_error");
        setPhase({ k: "fatal", msg });
      }
    })();
  }, [slugProp, commit]);

  /** Aloittaa uuden session nykyisellä konfiguraatiolla (vanheneminen, lukitus). */
  const restartSession = useCallback(async (): Promise<CfgState> => {
    const s = slugRef.current!;
    const cfg = stRef.current?.config;
    const created = await createCfgSession(s, { language: getLocale(), ...(cfg ? { config: cfg as unknown as CfgPatch } : {}) });
    tokenRef.current = created.session_token;
    saveToken(s, created.session_token);
    commit(created);
    return created;
  }, [commit]);

  /** Jonottaa kutsun: yksi kerrallaan, joten palvelimen tila ja UI pysyvät samassa järjestyksessä. */
  const run = useCallback((fn: (slug: string, tok: string) => Promise<CfgState>, sentParams?: CfgParams) => {
    setPending((n) => n + 1);
    setError(null);
    chain.current = chain.current.then(async () => {
      try {
        let state: CfgState;
        try { state = await fn(slugRef.current!, tokenRef.current!); }
        catch (e) {
          if (!isCode(e, "EMBED_SESSION_EXPIRED", "EMBED_SESSION_INVALID")) throw e;
          await restartSession();
          setNotice(t("cfg.session_restarted"));
          state = await fn(slugRef.current!, tokenRef.current!);
        }
        commit(state, sentParams);
      } catch (e) {
        if (isCode(e, "NOTHING_TO_UNDO", "NOTHING_TO_REDO")) return;
        if (isCode(e, "EMBED_SESSION_LOCKED") && stRef.current) commit({ ...stRef.current, locked: true });
        clearDraft();
        setError(cfgErrorText(e));
      } finally { setPending((n) => n - 1); }
    });
  }, [commit, clearDraft, restartSession]);

  const patch = useCallback((p: CfgPatch) => { run((s, tok) => patchCfgConfig(s, tok, p), p.params); }, [run]);

  /** Liukusäädin/askelnapit: arvo näkyy heti, PATCH lähtee kun arvo on vakiintunut. */
  const setParam = useCallback((name: string, value: number) => {
    draftRef.current = { ...draftRef.current, [name]: value };
    setDraft(draftRef.current);
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      timer.current = null;
      const params: CfgParams = { ...draftRef.current };
      const cur = stRef.current?.config.params ?? {};
      const changed = Object.fromEntries(Object.entries(params).filter(([k, v]) => cur[k] !== v));
      if (Object.keys(changed).length === 0) { clearDraft(); return; }
      run((s, tok) => patchCfgConfig(s, tok, { params: changed }), changed);
    }, DEBOUNCE_MS);
  }, [run, clearDraft]);
  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);

  const undo = useCallback(() => { clearDraft(); run((s, tok) => cfgUndo(s, tok)); }, [run, clearDraft]);
  const redo = useCallback(() => { clearDraft(); run((s, tok) => cfgRedo(s, tok)); }, [run, clearDraft]);

  /** Jaettava linkki (koodi vain tässä vastauksessa). Palauttaa absoluuttisen osoitteen. */
  const share = useCallback(async (): Promise<string | null> => {
    try {
      let r;
      try { r = await createCfgShare(slugRef.current!, tokenRef.current!); }
      catch (e) { if (!isCode(e, "EMBED_SESSION_EXPIRED", "EMBED_SESSION_INVALID")) throw e; await restartSession(); r = await createCfgShare(slugRef.current!, tokenRef.current!); }
      return `${window.location.origin}${sharePath(slugRef.current!, viaDefault, r.code)}`;
    } catch (e) { setError(cfgErrorText(e)); return null; }
  }, [restartSession, viaDefault]);

  const submitQuote = useCallback(async (body: CfgQuoteBody): Promise<boolean> => {
    setError(null);
    try {
      const r = await submitCfgQuote(slugRef.current!, tokenRef.current!, body);
      setSentRef(r.reference);
      if (stRef.current) commit({ ...stRef.current, locked: true });
      return true;
    } catch (e) { setError(cfgErrorText(e)); return false; }
  }, [commit]);

  const continueEditing = useCallback(async () => {
    try { await restartSession(); setSentRef(null); setNotice(null); } catch (e) { setError(cfgErrorText(e)); }
  }, [restartSession]);

  /** Vaiheen hintavaikutukset: haetaan kun vaihe avataan ja kun config_hash muuttuu (ei jokaisella muutoksella). */
  const loadDeltas = useCallback((step: string) => {
    const s = stRef.current;
    if (!s || !tokenRef.current || !slugRef.current) return;
    const key = `${step}:${s.config_hash}`;
    if (inflight.current.has(key)) return;
    inflight.current.add(key);
    getCfgDeltas(slugRef.current, tokenRef.current, step)
      .then((d) => setDeltas((m) => ({ ...m, [step]: { hash: s.config_hash, data: d } })))
      .catch(() => { /* hintavaikutus on lisätieto: virhe ei estä valintaa */ })
      .finally(() => inflight.current.delete(key));
  }, []);

  const config: CfgConfig | null = st?.config ?? null;
  const showPrices = (options?.show_prices ?? true) && st?.price?.show_prices !== false;
  return useMemo(() => ({
    phase, slug, options, st, config, pending, error, notice, draft, deltas, sentRef, showPrices,
    setParam, patch, undo, redo, share, submitQuote, continueEditing, loadDeltas, setError, setNotice,
  }), [phase, slug, options, st, config, pending, error, notice, draft, deltas, sentRef, showPrices, setParam, patch, undo, redo, share, submitQuote, continueEditing, loadDeltas]);
}
