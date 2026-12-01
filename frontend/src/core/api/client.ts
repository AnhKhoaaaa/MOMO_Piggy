/**
 * HTTP client cho backend FastAPI.
 * - Bật/tắt mock bằng configureApi({ mode }) — mỗi nền tảng gọi một lần lúc khởi động
 *   (web: src/core/api/setup.ts · mobile: src/core/api/setup.ts).
 * - Tự đổi camelCase (UI) ⇄ snake_case (Pydantic mặc định của FastAPI). Tắt bằng caseConversion: false
 *   nếu backend đã dùng alias camelCase.
 * - Lỗi FastAPI dạng { detail: string | [{ msg, loc }] } được gom thành ApiError.message.
 */

export type ApiMode = "mock" | "live";

export interface ApiConfig {
  mode: ApiMode;
  baseUrl: string; // ví dụ https://api.piggy.local/v1
  timeoutMs: number;
  caseConversion: boolean;
  /** Lấy access token (JWT) nếu backend yêu cầu. Trả null khi chưa đăng nhập. */
  getToken?: () => string | null | Promise<string | null>;
  /** Độ trễ giả lập cho mock để thấy trạng thái đang tải. */
  mockLatencyMs: number;
}

const config: ApiConfig = {
  mode: "mock",
  baseUrl: "http://localhost:8000/api/v1",
  timeoutMs: 15000,
  caseConversion: true,
  mockLatencyMs: 250,
};

export function configureApi(partial: Partial<ApiConfig>) {
  Object.assign(config, partial);
}

export const getApiConfig = (): Readonly<ApiConfig> => config;

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public body?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/* ---------- đổi kiểu khóa ---------- */
const toSnake = (s: string) => s.replace(/[A-Z]/g, (c) => `_${c.toLowerCase()}`);
const toCamel = (s: string) => /^[A-Z][A-Z0-9_]*$/.test(s)
  ? s
  : s.replace(/_([a-z0-9])/g, (_, c: string) => c.toUpperCase());

function convertKeys(value: unknown, fn: (k: string) => string): unknown {
  if (Array.isArray(value)) return value.map((v) => convertKeys(v, fn));
  if (value && typeof value === "object" && (value as object).constructor === Object) {
    return Object.fromEntries(
      Object.entries(value as Record<string, unknown>).map(([k, v]) => [fn(k), convertKeys(v, fn)]),
    );
  }
  return value;
}

/** Mã chống trùng cho các lệnh chuyển/trích tiền (US8.01, US4.09). */
export const newIdempotencyKey = () =>
  `pg-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;

export interface RequestOptions {
  query?: Record<string, string | number | boolean | undefined>;
  body?: unknown;
  csv?: string;
  idempotencyKey?: string;
  signal?: AbortSignal;
  timeoutMs?: number;
}

export async function request<T>(method: string, path: string, opts: RequestOptions = {}): Promise<T> {
  const origin = typeof window === "undefined" ? undefined : window.location.origin;
  const url = new URL(config.baseUrl.replace(/\/$/, "") + path, origin);
  for (const [k, v] of Object.entries(opts.query ?? {})) {
    if (v !== undefined) url.searchParams.set(config.caseConversion ? toSnake(k) : k, String(v));
  }

  const headers: Record<string, string> = { Accept: "application/json" };
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  if (opts.csv !== undefined) headers["Content-Type"] = "text/csv";
  if (opts.idempotencyKey) headers["Idempotency-Key"] = opts.idempotencyKey;
  const token = config.getToken ? await config.getToken() : null;
  if (token) headers.Authorization = `Bearer ${token}`;

  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), opts.timeoutMs ?? config.timeoutMs);
  opts.signal?.addEventListener("abort", () => ctrl.abort());

  try {
    const res = await fetch(url.toString(), {
      method,
      cache: "no-store",
      headers,
      body: opts.csv ?? (
        opts.body === undefined
          ? undefined
          : JSON.stringify(config.caseConversion ? convertKeys(opts.body, toSnake) : opts.body)),
      signal: ctrl.signal,
    });
    const text = await res.text();
    const json = text ? JSON.parse(text) : undefined;
    if (!res.ok) {
      const detail = (json as { detail?: unknown } | undefined)?.detail;
      const message = Array.isArray(detail)
        ? detail.map((d: { msg?: string }) => d.msg).filter(Boolean).join("; ")
        : typeof detail === "string"
          ? detail
          : `HTTP ${res.status}`;
      throw new ApiError(message, res.status, json);
    }
    return (config.caseConversion ? convertKeys(json, toCamel) : json) as T;
  } catch (e) {
    if (e instanceof ApiError) throw e;
    if ((e as Error).name === "AbortError") throw new ApiError("Hết thời gian chờ máy chủ", 0);
    throw new ApiError("Không kết nối được máy chủ", 0, e);
  } finally {
    clearTimeout(timer);
  }
}

/** Gọi mock với độ trễ giả lập; trả bản sao để UI không sửa nhầm dữ liệu mock. */
export async function mocked<T>(fn: () => T): Promise<T> {
  await new Promise((r) => setTimeout(r, config.mockLatencyMs));
  const out = fn();
  return out === undefined ? out : (JSON.parse(JSON.stringify(out)) as T);
}
