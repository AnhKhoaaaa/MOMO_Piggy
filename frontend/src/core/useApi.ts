/**
 * Hook tải dữ liệu tối giản, dùng chung web & mobile (chỉ phụ thuộc React).
 * Có thể thay bằng TanStack Query khi dự án cần cache/retry nâng cao.
 */
import { useCallback, useEffect, useRef, useState } from "react";

export interface ApiState<T> {
  data: T | undefined;
  error: Error | undefined;
  loading: boolean;
  reload: () => void;
  setData: (d: T) => void;
}

export function useApi<T>(fetcher: () => Promise<T>, deps: unknown[] = []): ApiState<T> {
  const [tick, setTick] = useState(0);
  const key = JSON.stringify([tick, ...deps]);
  const [state, setState] = useState<{ key: string | null; data?: T; error?: Error }>({ key: null });
  const fetchRef = useRef(fetcher);
  useEffect(() => {
    fetchRef.current = fetcher;
  });

  useEffect(() => {
    let alive = true;
    fetchRef
      .current()
      .then((data) => alive && setState({ key, data }))
      .catch((error: Error) => alive && setState((s) => ({ key, data: s.data, error })));
    return () => {
      alive = false;
    };
  }, [key]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  const setData = useCallback((data: T) => setState((s) => ({ ...s, data })), []);
  return { data: state.data, error: state.error, loading: state.key !== key, reload, setData };
}

/** Gọi API khi giá trị đầu vào đổi, có debounce — dùng cho các ô tính lại số (N, E…). */
export function useDebouncedApi<I, T>(input: I, fetcher: (i: I) => Promise<T>, delay = 250): ApiState<T> {
  const [debounced, setDebounced] = useState(input);
  const key = JSON.stringify(input);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(input), delay);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, delay]);
  return useApi(() => fetcher(debounced), [JSON.stringify(debounced)]);
}

/** Bọc một lệnh ghi (POST/PUT) để có cờ đang gửi và lỗi. */
export function useMutation<A extends unknown[], T>(fn: (...args: A) => Promise<T>) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<Error>();
  const run = useCallback(
    async (...args: A) => {
      setPending(true);
      setError(undefined);
      try {
        return await fn(...args);
      } catch (e) {
        setError(e as Error);
        throw e;
      } finally {
        setPending(false);
      }
    },
    [fn],
  );
  return { run, pending, error };
}
