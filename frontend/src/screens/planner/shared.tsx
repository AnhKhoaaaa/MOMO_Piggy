import { useRef, type ReactNode } from "react";
import { Screen, ScreenBody, ScreenHeader } from "@/components/piggy";
import { Button } from "@/components/ui/Button";
import { Loading, Notice } from "@/components/ui/primitives";
import { useMutation } from "@/core/useApi";

export interface SessionProps {
  sessionId: string;
}

export const inputClass = "w-full rounded-[14px] border border-line bg-white p-3 text-sm";

export function PlannerScreen({ title, back = "/app", children }: {
  title: string;
  back?: string | null;
  children: ReactNode;
}) {
  return (
    <Screen>
      <ScreenHeader title={title} subtitle="Ví mô phỏng" back={back ?? undefined} askHref={null} />
      <ScreenBody>{children}</ScreenBody>
    </Screen>
  );
}

export function ErrorNotice({ error }: { error: Error | undefined }) {
  if (!error) return null;
  return <Notice tone="danger" role="alert">{error.message}</Notice>;
}

export function RequestStatus({ loading, error, retry }: { loading: boolean; error?: Error; retry: () => void }) {
  if (loading) return <Loading lines={3} />;
  if (!error) return null;
  return (
    <>
      <ErrorNotice error={error} />
      <Button variant="secondary" onClick={retry}>Thử tải lại</Button>
    </>
  );
}

export function MissingCashflow() {
  return (
    <Notice tone="info">
      Chọn nguồn thu chi trước khi lập kế hoạch.
      <div className="mt-3"><Button href="/app/data-source" variant="secondary" size="sm">Chọn nguồn thu chi</Button></div>
    </Notice>
  );
}

export function usePlannerAction<Args extends unknown[], T>(fn: (...args: Args) => Promise<T>) {
  const mutation = useMutation(fn);
  const inFlight = useRef(false);
  const submit = async (...args: Args) => {
    if (inFlight.current) return undefined;
    inFlight.current = true;
    try {
      return await mutation.run(...args);
    } catch {
      // useMutation exposes the error for rendering beside the action.
      return undefined;
    } finally {
      inFlight.current = false;
    }
  };
  return { ...mutation, submit };
}

export function readInteger(value: string, label: string, minimum = 0) {
  const number = Number(value);
  if (!/^\d+$/.test(value) || !Number.isSafeInteger(number) || number < minimum) {
    throw new Error(`${label} phải là số nguyên từ ${minimum} trở lên.`);
  }
  return number;
}

export function NumberField({ label, value, onChange, placeholder }: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
}) {
  return (
    <label className="flex flex-col gap-1.5 text-sm font-semibold">
      {label}
      <input inputMode="numeric" value={value} onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder} className={inputClass} />
    </label>
  );
}

export function Values({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="divide-y divide-line text-sm">
      {rows.map(([label, value]) => (
        <div key={label} className="flex justify-between gap-3 py-2">
          <dt className="min-w-0 wrap-anywhere">{label}</dt>
          <dd className="max-w-1/2 shrink-0 text-right font-semibold wrap-anywhere tnum">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function RiskInput({ value, onChange }: { value: number; onChange: (value: number) => void }) {
  return (
    <label className="flex flex-col gap-1.5 text-sm font-semibold">
      Mức rủi ro yêu cầu
      <select value={value} onChange={(event) => onChange(Number(event.target.value))} className={inputClass}>
        <option value={1}>1 · Rất thận trọng</option>
        <option value={2}>2 · Thận trọng</option>
        <option value={3}>3 · Cân bằng</option>
        <option value={4}>4 · Tăng trưởng</option>
        <option value={5}>5 · Chấp nhận biến động cao</option>
      </select>
    </label>
  );
}
