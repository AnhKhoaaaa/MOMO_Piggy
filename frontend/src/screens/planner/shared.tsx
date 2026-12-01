import { useRef, type ReactNode } from "react";
import { Screen, ScreenBody, ScreenHeader } from "@/components/piggy";
import { Button } from "@/components/ui/Button";
import { Loading, Notice } from "@/components/ui/primitives";
import { defaultUnassessedRiskCap, type PlannerTrace } from "@/core/api/planner";
import { vnd } from "@/core/format";
import { useMutation } from "@/core/useApi";

export interface SessionProps {
  sessionId: string;
}

export const inputClass = "w-full rounded-[14px] border border-line bg-white p-3 text-sm";

const calculationSteps: Record<string, string> = {
  analyze_cashflow_and_leaks: "Dùng số thu chi hiện có để ước tính khoản có thể dành cho mục tiêu.",
  estimate_and_solve_portfolio: "Tính mức góp cần thiết theo số tiền, kỳ hạn và mức rủi ro của từng mục tiêu.",
  negotiate_goal_tradeoffs: "So sánh những phương án điều chỉnh theo ngân sách.",
  lookup_budget_range: "Tra khoảng giá tham khảo để bạn chọn ngân sách.",
  propose_period_installment: "Tính lại mức góp kỳ này theo hạn mức và mục tiêu ưu tiên.",
  execute_sandbox_installment: "Ghi khoản góp đã xác nhận vào ví mô phỏng.",
  simulate_sandbox_transaction: "Cập nhật dòng tiền từ giao dịch vừa ghi vào ví mô phỏng.",
  search_product_prospectus: "Đối chiếu câu hỏi với tài liệu sản phẩm hiện có.",
};

export function PlannerTraceDetails({ trace }: { trace?: PlannerTrace | null }) {
  const steps = [...new Set((trace?.toolsUsed ?? []).flatMap((tool) => calculationSteps[tool] ? [calculationSteps[tool]] : []))];
  if (!steps.length) return null;
  return <details className="rounded-card border border-line bg-white p-3 text-xs">
    <summary className="cursor-pointer text-sm font-semibold">Xem cách Piggy tính</summary>
    <ul className="mt-2 list-disc space-y-1 pl-4">
      {steps.map((step) => <li key={step}>{step}</li>)}
    </ul>
  </details>;
}

export function PlannerScreen({ title, subtitle, back = "/app", footer, children }: {
  title: string;
  subtitle?: string;
  back?: string | null;
  footer?: ReactNode;
  children: ReactNode;
}) {
  return (
    <Screen>
      <ScreenHeader title={title} subtitle={subtitle} back={back ?? undefined} />
      <ScreenBody>{children}</ScreenBody>
      {footer}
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

export function RiskInput({ value, onChange, cap }: {
  value: number;
  onChange: (value: number) => void;
  cap?: number;
}) {
  const levels = ["Rất thận trọng", "Thận trọng", "Cân bằng", "Tăng trưởng", "Chấp nhận biến động cao"];
  const limit = cap ?? defaultUnassessedRiskCap;
  return (
    <label className="flex flex-col gap-1.5 text-sm font-semibold">
      Mức rủi ro yêu cầu
      <select value={value} onChange={(event) => onChange(Number(event.target.value))} className={inputClass}>
        {levels.map((label, index) => (
          <option key={label} value={index + 1} disabled={index + 1 > limit}>{index + 1} · {label}</option>
        ))}
      </select>
      <span className="text-xs font-normal text-muted">{cap == null
        ? `Chưa khảo sát. Piggy áp dụng tối đa mức ${limit} · Thận trọng.`
        : `Trần theo kết quả đánh giá: mức ${cap}.`}</span>
    </label>
  );
}

export function FundingInputs({ safeSurplus, budget, skip, onBudget, onSkip }: {
  safeSurplus: number;
  budget: number | undefined;
  skip: boolean;
  onBudget: (value: number | undefined) => void;
  onSkip: (value: boolean) => void;
}) {
  return (
    <div className="flex flex-col gap-2">
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-1" checked={skip} onChange={(event) => onSkip(event.target.checked)} />
        Tạm chưa góp quỹ khẩn cấp kỳ đầu
      </label>
      <label className="flex flex-col gap-1.5 text-sm font-semibold">
        Ngân sách thử nghiệm mỗi tháng · {vnd(budget ?? safeSurplus)}
        <input type="range" className="w-full accent-ink" min={0} max={safeSurplus} step={safeSurplus % 10_000 ? 1 : 10_000}
          value={budget ?? safeSurplus} disabled={safeSurplus === 0} onChange={(event) => onBudget(Number(event.target.value))} />
      </label>
      {budget !== undefined && <Button size="sm" variant="ghost" onClick={() => onBudget(undefined)}>Dùng khoản dư an toàn</Button>}
    </div>
  );
}
