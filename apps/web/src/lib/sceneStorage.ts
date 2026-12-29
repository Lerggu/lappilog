import { normalizeScene, type SceneState } from "./scene";

/** Maisemanäkymän tallennus tämän selaimen IndexedDB:hen. Omaa kuvaa ei lähetetä palvelimelle. Tallennuksen puuttuessa näkymä toimii ilman sitä. */
const DB = "lappilog-scene", STORE = "scenes";

function open(): Promise<IDBDatabase> {
  return new Promise((ok, no) => {
    const q = indexedDB.open(DB, 1);
    q.onupgradeneeded = () => { q.result.createObjectStore(STORE); };
    q.onsuccess = () => ok(q.result);
    q.onerror = () => no(q.error);
  });
}
async function run<T>(mode: IDBTransactionMode, f: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await open();
  try {
    return await new Promise<T>((ok, no) => {
      const tx = db.transaction(STORE, mode), q = f(tx.objectStore(STORE));
      tx.oncomplete = () => ok(q.result);
      tx.onerror = tx.onabort = () => no(tx.error);
    });
  } finally { db.close(); }
}

export async function loadScene(key: string): Promise<{ state: SceneState | null; photo: Blob | null; mask: Blob | null }> {
  try {
    const [state, photo, mask] = await Promise.all([run("readonly", (s) => s.get(`${key}/state`)), run("readonly", (s) => s.get(`${key}/photo`)), run("readonly", (s) => s.get(`${key}/mask`))]);
    return { state: state ? normalizeScene(state) : null, photo: photo instanceof Blob ? photo : null, mask: mask instanceof Blob ? mask : null };
  } catch { return { state: null, photo: null, mask: null }; }
}
/** Palauttaa false, jos selain ei salli tallennusta (esim. yksityinen selaus tai tila loppu). */
export async function saveSceneState(key: string, state: SceneState): Promise<boolean> {
  try { await run("readwrite", (s) => s.put(state, `${key}/state`)); return true; } catch { return false; }
}
/** Kuva tai sen etualamaski (null poistaa). */
export async function saveSceneBlob(key: string, part: "photo" | "mask", photo: Blob | null): Promise<boolean> {
  try { await run("readwrite", (s) => (photo ? s.put(photo, `${key}/${part}`) : s.delete(`${key}/${part}`)) as IDBRequest<unknown>); return true; } catch { return false; }
}
