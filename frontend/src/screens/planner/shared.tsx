import { useRef, type ReactNode } from "react";
import { Screen, ScreenBody, ScreenHeader } from "@/components/piggy";
import { Button } from "@/components/ui/Button";
import { Loading, Notice } from "@/components/ui/primitives";
import { defaultUnassessedRiskCap, type PlannerTrace } from "@/core/api/planner";
import { vnd } from "@/core/format";
import { useMutation } from "@/core/useApi";
import { cn } from "@/lib/cn";

export interface SessionProps {
  sessionId: string;
}

export const inputClass = "w-full rounded-[14px] border border-line bg-white p-3 text-sm";

const compactProductNames: Record<string, string> = {
  TUI_THAN_TAI: "Túi Thần Tài",
  QUY_TRAI_PHIEU: "Quỹ trái phiếu",
  QUY_CAN_BANG: "Quỹ cân bằng",
  QUY_CO_PHIEU: "Quỹ cổ phiếu",
  TIET_KIEM_NGAN: "Tiết kiệm 1–3 tháng",
  TIET_KIEM_6M: "Tiết kiệm 6–12 tháng",
};

export function compactProductName(id: string, fullName: string) {
  return compactProductNames[id] ?? fullName;
}

export function PlannerDetails({ title, children, open }: { title: string; children: ReactNode; open?: boolean }) {
  return (
    <details open={open} className="group rounded-card border border-line bg-white">
      <summary className="flex min-h-12 cursor-pointer list-none items-center justify-between gap-3 rounded-card px-4 py-3 text-sm font-semibold [&::-webkit-details-marker]:hidden">
        {title}
        <span aria-hidden className="mr-0.5 size-2 shrink-0 -translate-y-0.5 rotate-45 border-r-2 border-b-2 border-visor-700 group-open:translate-y-0.5 group-open:rotate-[225deg]" />
      </summary>
      <div className="space-y-3 border-t border-line p-3.5">{children}</div>
    </details>
  );
}

const calculationSteps: Record<string, string> = {
  analyze_cashflow_and_leaks: "Dùng số thu chi hiện có để ước tính khoản có thể dành cho mục tiêu.",
  estimate_and_solve_portfolio: "Tính mức góp cần thiết theo số tiền, kỳ hạn và mức rủi ro của từng mục tiêu.",
  negotiate_goal_tradeoffs: "So sánh những phương án điều chỉnh theo ngân sách.",
  lookup_budget_range: "Tra khoảng giá tham khảo để bạn chọn ngân sách.",
  propose_period_installment: "Tính lại mức góp kỳ này theo hạn mức và mục tiêu ưu tiên.",
  execute_sandbox_installment: "Ghi khoản góp đã xác nhận vào ví mô phỏng.",
  simulate_sandbox_transaction: "Cập nhật dòng tiền từ giao dịch vừa ghi vào ví mô phỏng.",
  search_product_prospectus: "Đối chiếu câu hỏi với tài liệu sản phẩm hiện có.",
  evolution_snapshot: "Chụp bản sao chỉ đọc của dòng tiền, số dư và mục tiêu hiện tại.",
  evolution_catalog: "Chọn bộ kịch bản biến cố sát với hồ sơ thu chi.",
  evolution_evaluator: "Mô phỏng sức chống chịu qua ma trận biến cố theo tháng.",
  evolution_engine: "Tìm phương án cải tiến giữ nguyên tiến độ mục tiêu cơ sở.",
  review_urgent_expense: "Đối chiếu số dư ví, lịch hóa đơn đến hạn và quỹ dự phòng cho khoản sắp chi.",
};

export function PlannerTraceDetails({ trace }: { trace?: PlannerTrace | null }) {
  const steps = [...new Set((trace?.toolsUsed ?? []).flatMap((tool) => calculationSteps[tool] ? [calculationSteps[tool]] : []))];
  if (!steps.length) return null;
  return <PlannerDetails title="Cách Piggy tính">
    <ul className="list-disc space-y-1 pl-4 text-xs">
      {steps.map((step) => <li key={step}>{step}</li>)}
    </ul>
  </PlannerDetails>;
}

export function PlannerScreen({ title, subtitle, back = "/app", askHref = null, footer, fitContent = false, compact = false, children }: {
  title: string;
  subtitle?: string;
  back?: string | null;
  askHref?: string | null;
  footer?: ReactNode;
  fitContent?: boolean;
  compact?: boolean;
  children: ReactNode;
}) {
  return (
    <Screen fixed>
      <ScreenHeader title={title} subtitle={subtitle} back={back ?? undefined} askHref={askHref} />
      <ScreenBody className={cn(
        "@container min-h-0 min-w-0",
        compact && "gap-2! p-3!",
        !footer && (compact ? "pb-[max(12px,env(safe-area-inset-bottom))]! md:pb-3!" : "pb-[max(16px,env(safe-area-inset-bottom))] md:pb-4"),
        fitContent ? "overflow-clip" : "overflow-y-auto overscroll-y-contain",
      )}>{children}</ScreenBody>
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

export function MissingCashflow({ title = "Bạn chưa nhập thu chi" }: { title?: string }) {
  return (
    <Notice tone="info">
      {title}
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
      {rows.map(([label, value], index) => (
        <div key={`${label}-${index}`} className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 py-2">
          <dt className="min-w-0 wrap-anywhere">{label}</dt>
          <dd className="ml-auto min-w-0 text-right font-semibold wrap-anywhere tnum">{value}</dd>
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
