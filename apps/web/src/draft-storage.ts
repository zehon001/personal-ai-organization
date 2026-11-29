// Small metadata stays synchronous so navigation cannot race a pending IndexedDB write.
const memory = new Map<string, unknown>();
export function readSaved<T>(key: string): T | undefined {
  if (memory.has(key)) return memory.get(key) as T;
  try {
    const raw = sessionStorage.getItem(key);
    if (raw) return JSON.parse(raw) as T;
  } catch {
    /* The editor reports persistence failures when it next writes. */
  }
}
export function saveLocal(key: string, value: unknown): boolean {
  if (value === undefined) memory.delete(key);
  else memory.set(key, value);
  let saved = true;
  try {
    if (value === undefined) sessionStorage.removeItem(key);
    else sessionStorage.setItem(key, JSON.stringify(value));
  } catch {
    saved = false;
  }
  window.dispatchEvent(new Event("pao-drafts-changed"));
  return saved;
}
export function savedKeys(prefix: string): string[] {
  const keys = new Set(
    [...memory.keys()].filter((key) => key.startsWith(prefix)),
  );
  try {
    for (let i = 0; i < sessionStorage.length; i++) {
      const key = sessionStorage.key(i);
      if (key?.startsWith(prefix)) keys.add(key);
    }
  } catch {
    /* In-memory drafts still participate in the close guard. */
  }
  return [...keys];
}
let database: Promise<IDBDatabase> | undefined;
function blobs() {
  return (database ??= new Promise<IDBDatabase>((resolve, reject) => {
    const request = indexedDB.open("pao-draft-blobs", 1);
    request.onupgradeneeded = () => request.result.createObjectStore("blobs");
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => {
      database = undefined;
      reject(request.error);
    };
    request.onblocked = () => reject(new Error("浏览器附件存储被其他页面占用"));
  }));
}
export async function draftBlob(
  key: string,
  value?: Blob | null,
): Promise<Blob | undefined> {
  const db = await blobs();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(
      "blobs",
      value === undefined ? "readonly" : "readwrite",
    );
    const store = tx.objectStore("blobs");
    const request =
      value === undefined
        ? store.get(key)
        : value === null
          ? store.delete(key)
          : store.put(value, key);
    tx.oncomplete = () =>
      resolve(value === undefined ? request.result : (value ?? undefined));
    tx.onerror = tx.onabort = () =>
      reject(tx.error ?? new Error("浏览器附件存储失败"));
  });
}
