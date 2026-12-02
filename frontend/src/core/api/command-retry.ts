import { ApiError, newIdempotencyKey, request, type RequestOptions } from "./client";

const pending = new Map<string, string>();
const running = new Map<string, Promise<unknown>>();
function canonical(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(canonical);
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.entries(value as Record<string, unknown>)
      .sort(([a], [b]) => a.localeCompare(b)).map(([key, item]) => [key, canonical(item)]));
  }
  return value;
}

/** One unresolved logical command keeps its ID through retries and reloads.
 * A completed command releases its ID; a deliberate identical action is new.
 */
export function commandRequest<T>(sessionId: string, path: string, options: RequestOptions): Promise<T> {
  const identity = JSON.stringify(canonical([sessionId, path, options.body, options.query]));
  const existing = running.get(identity);
  if (existing) return existing as Promise<T>;
  const operation = (async () => {
    // Keep chat/expense contents out of storage keys.
    const bytes = new TextEncoder().encode(identity);
    const digest = globalThis.crypto?.subtle
      ? Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)), (n) => n.toString(16).padStart(2, "0")).join("")
      : identity;
    const storageKey = "piggy:command:" + digest;
    let id = pending.get(identity);
    try { id ??= sessionStorage.getItem(storageKey) ?? undefined; } catch { /* memory fallback */ }
    id ??= globalThis.crypto?.randomUUID?.() ?? newIdempotencyKey();
    pending.set(identity, id);
    try { sessionStorage.setItem(storageKey, id); } catch { /* memory fallback */ }
    const release = () => {
      pending.delete(identity);
      try { sessionStorage.removeItem(storageKey); } catch { /* memory fallback */ }
    };
    try {
      const result = await request<T>("POST", path, { ...options, idempotencyKey: id });
      release();
      return result;
    } catch (error) {
      if (error instanceof ApiError && error.status >= 400 && error.status < 500) release();
      throw error;
    }
  })().finally(() => { running.delete(identity); });
  running.set(identity, operation);
  return operation;
}
