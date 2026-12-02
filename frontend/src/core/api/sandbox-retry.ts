import { ApiError, newIdempotencyKey, request } from "./client";

const pendingIds = new Map<string, string>();
const inFlight = new Map<string, Promise<unknown>>();

/** Reuse an unresolved operation across timeouts, rerenders and tab reloads.
 * A successful operation is released so an intentional identical expense is new.
 */
export function simulateWithReceipt<T>(sessionId: string, path: string, body: object): Promise<T> {
  const key = "piggy:sandbox-request:" + JSON.stringify([sessionId, body]);
  const running = inFlight.get(key);
  if (running) return running as Promise<T>;
  let requestId = pendingIds.get(key);
  try { requestId ??= sessionStorage.getItem(key) ?? undefined; } catch { /* memory fallback */ }
  requestId ??= globalThis.crypto?.randomUUID?.() ?? newIdempotencyKey();
  pendingIds.set(key, requestId);
  try { sessionStorage.setItem(key, requestId); } catch { /* memory fallback */ }
  const release = () => {
    pendingIds.delete(key);
    try { sessionStorage.removeItem(key); } catch { /* memory fallback */ }
  };
  const operation = request<T>("POST", path, { body: { ...body, requestId } })
    .then((result) => { release(); return result; })
    .catch((error: unknown) => {
      // A lost response/5xx may follow a committed write. Keep its operation ID.
      if (error instanceof ApiError && error.status >= 400 && error.status < 500) release();
      throw error;
    })
    .finally(() => { inFlight.delete(key); });
  inFlight.set(key, operation);
  return operation;
}
