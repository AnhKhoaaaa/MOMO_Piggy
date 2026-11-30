import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { AiBubble, UserBubble } from "@/components/piggy";
import { Button } from "@/components/ui/Button";
import { Card, Notice } from "@/components/ui/primitives";
import { ApiError } from "@/core/api/client";
import {
  newIdentifier, plannerApi, productNames,
  type ChatState, type Goal, type PlanOptions, type PlanningResult, type Simulation, type SolveInput,
} from "@/core/api/planner";
import { pct, vnd } from "@/core/format";
import { useApi } from "@/core/useApi";
import {
  ErrorNotice, FundingInputs, inputClass, MissingCashflow, NumberField, PlannerScreen, readInteger,
  RequestStatus, RiskInput, type SessionProps, usePlannerAction, Values,
} from "./shared";
import { PlanAnalysis } from "./PlanAnalysis";

function PlanNumbers({ plan }: { plan: Simulation }) {
  const [selectedMonth, setSelectedMonth] = useState<number>();
  const last = plan.projectionSeries.at(-1);
  const point = plan.projectionSeries.find(({ month }) => month === selectedMonth) ?? last;
  return (
    <>
      <Card tone="pink">
        <Values rows={[
          ["Cần góp để đạt mục tiêu mỗi tháng", vnd(plan.totalMonthlyRequiredVnd)],
          ["Dự định góp mỗi tháng", vnd(plan.plannedMonthlyVnd)],
          ["Tiền nhàn rỗi an toàn mỗi tháng", vnd(plan.safeSurplusVnd)],
          ["Mức rủi ro áp dụng", plan.effectiveRiskLevel],
        ]} />
        {plan.riskCapReason === "EMERGENCY_FUND_INSUFFICIENT" && <p className="mt-2 text-sm">Quỹ khẩn cấp chưa đủ. Core giới hạn mức rủi ro.</p>}
      </Card>
      {plan.feasibility.status !== "FEASIBLE" && <Notice>{plan.feasibility.status === "NO_SURPLUS"
        ? "Khoản dư an toàn hiện là 0 ₫."
        : `Còn thiếu ${vnd(plan.feasibility.gapVnd)} mỗi tháng để đạt mục tiêu theo kế hoạch.`}</Notice>}
      {plan.allocationsByProduct.length > 0 && <Card>
        <h2 className="font-semibold">Phân bổ dự kiến mỗi tháng</h2>
        <Values rows={plan.allocationsByProduct.map((item) => [productNames[item.productId] ?? item.name, `${vnd(item.monthlyVnd)} · ${pct(item.ratio)}`])} />
      </Card>}
      {point && <Card>
        <h2 className="mb-2 font-semibold">Dự phóng mô phỏng</h2>
        <label className="flex flex-col gap-1.5 text-sm font-semibold">Tháng dự phóng
          <select className={inputClass} value={point.month} onChange={(event) => setSelectedMonth(Number(event.target.value))}>
            {plan.projectionSeries.map(({ month }) => <option key={month} value={month}>{month === 0 ? "Ban đầu" : `Tháng ${month}`}</option>)}
          </select>
        </label>
        <Values rows={[
          ["Tổng gốc dự kiến", vnd(point.principalVnd)],
          ["Giá trị ước tính", vnd(point.expectedVnd)],
          ["Kịch bản bất lợi", vnd(point.pessimisticVnd)],
        ]} />
      </Card>}
    </>
  );
}

function chatText(message: ChatState["messages"][number]) {
  if (message.role === "USER") return message.content;
  try {
    const result = JSON.parse(message.content);
    return result.clarification_question || result.ai_explanation || message.content;
  } catch {
    return message.content;
  }
}

function sourceLink(location: string) {
  return /^https?:\/\//i.test(location);
}

export function LiveChatScreen({ sessionId }: SessionProps) {
  const api = plannerApi(sessionId);
  const chat = useApi(api.chat, [sessionId]);
  const suitability = useApi(api.suitability, [sessionId]);
  const messageInput = useRef<HTMLTextAreaElement>(null);
  const [text, setText] = useState("");
  const [risk, setRisk] = useState(2);
  const [save, setSave] = useState(false);
  const [result, setResult] = useState<PlanningResult>();
  const cap = suitability.data?.willingnessLevel;
  const riskLevel = Math.min(risk, cap ?? 5);
  const send = usePlannerAction((message: string, clarificationId?: string) => api.generate({
    rawText: message, riskLevel, clarificationId, preview: !save,
  }, save));
  const pending = result?.status === "NEEDS_CLARIFICATION" ? result : result ? null : chat.data?.clarification;

  async function submit(message: string, clarify = true) {
    const trimmed = message.trim();
    if (!trimmed || suitability.loading || suitability.error) return;
    const response = await send.submit(trimmed, clarify ? pending?.clarificationId : undefined);
    if (!response) return;
    setText((current) => current === message ? "" : current);
    setSave(false);
    setResult(response);
    chat.reload();
  }

  return (
    <PlannerScreen title="Trò chuyện với Piggy" back="/app/cash-flow">
      {chat.error && <RequestStatus loading={chat.loading} error={chat.error} retry={chat.reload} />}
      {chat.data?.messages.length === 0 && <AiBubble>Bạn muốn dành bao nhiêu tiền, cho mục tiêu gì và trong bao lâu?</AiBubble>}
      <div className="flex flex-col gap-3" aria-live="polite">
        {chat.data?.messages.map((message, index) => message.role === "USER"
          ? <UserBubble key={index}>{message.content}</UserBubble>
          : <AiBubble key={index}><p className="whitespace-pre-line">{chatText(message)}</p></AiBubble>)}
      </div>
      {pending?.budgetRange && <Card>
        <h2 className="font-semibold">Khoảng ngân sách tham khảo</h2>
        {[pending.budgetRange.low, pending.budgetRange.high].map((quote) => (
          <div key={quote.amountVnd} className="mt-2 text-sm">
            <strong>{vnd(quote.amountVnd)}</strong> · {quote.description}
            <p>{sourceLink(quote.source.location)
              ? <a className="text-pink-700 underline" href={quote.source.location} target="_blank" rel="noreferrer">{quote.source.title}</a>
              : quote.source.title} · {quote.source.checkedOn}</p>
          </div>
        ))}
      </Card>}
      {pending && <div className="flex flex-wrap gap-2" aria-label="Trả lời nhanh">
        {pending.quickOptions.map((option) => (
          <Button key={option} variant="secondary" size="sm" className="w-auto px-3" disabled={send.pending} onClick={() => {
            if (/^(?:khác$|nhập\s)/i.test(option.trim())) messageInput.current?.focus();
            else void submit(option);
          }}>{option}</Button>
        ))}
        <Button variant="ghost" size="sm" className="w-auto px-3" disabled={send.pending || !text.trim()} onClick={() => submit(text, false)}>Gửi câu mới</Button>
      </div>}
      {result?.status === "PREVIEW" && <>
        <Notice tone="info">Bản xem thử. Để yêu cầu lưu, chọn “Lưu kế hoạch nếu đủ dữ liệu” rồi gửi yêu cầu.</Notice>
        <PlanNumbers plan={result} />
      </>}
      {result?.status === "READY" && <Button href="/app/plan">Xem kế hoạch đã lưu</Button>}
      {result?.status === "PRODUCT_QA" && <Card>
        <h2 className="font-semibold">Nguồn tham khảo</h2>
        {result.sources.map((source) => <p key={source.location} className="text-sm">{sourceLink(source.location)
          ? <a className="text-pink-700 underline" href={source.location} target="_blank" rel="noreferrer">{source.title}</a>
          : source.title} · {source.checkedOn}</p>)}
      </Card>}
      <form className="flex flex-col gap-3" onSubmit={(event) => { event.preventDefault(); void submit(text); }}>
        <RiskInput value={riskLevel} cap={cap} onChange={setRisk} />
        <RequestStatus loading={suitability.loading} error={suitability.error} retry={suitability.reload} />
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-1" checked={save} onChange={(event) => setSave(event.target.checked)} />
          Lưu kế hoạch nếu đủ dữ liệu
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-semibold">Tin nhắn cho Piggy
          <textarea id="planner-message" ref={messageInput} value={text} onChange={(event) => setText(event.target.value)} className={inputClass}
            placeholder="Ví dụ: Mua xe 63 triệu trong 11 tháng" rows={2} />
        </label>
        <ErrorNotice error={send.error} />
        <Button type="submit" disabled={send.pending || chat.loading || suitability.loading || !!suitability.error || !text.trim()}>{send.pending ? "Piggy đang xử lý…" : "Gửi tin nhắn"}</Button>
      </form>
      <Button href="/app/goal/form" variant="secondary">Nhập mục tiêu bằng biểu mẫu</Button>
      <Button href="/app/data-source" variant="ghost">Chọn nguồn thu chi</Button>
    </PlannerScreen>
  );
}

export function LiveGoalForm({ sessionId }: SessionProps) {
  const api = plannerApi(sessionId);
  const router = useRouter();
  const state = useApi(api.state, [sessionId]);
  const cash = useApi(api.cashflow, [sessionId]);
  const suitability = useApi(api.suitability, [sessionId]);
  const [title, setTitle] = useState("");
  const [amount, setAmount] = useState("");
  const [months, setMonths] = useState("");
  const [savings, setSavings] = useState("0");
  const [risk, setRisk] = useState(2);
  const [skip, setSkip] = useState(false);
  const [budget, setBudget] = useState<number>();
  const [goalId] = useState(newIdentifier);
  const [preview, setPreview] = useState<{ input: SolveInput; plan: Simulation }>();
  const cap = suitability.data?.willingnessLevel;
  const riskLevel = Math.min(risk, cap ?? 5);
  const surplus = cash.data?.safeSurplusVnd ?? 0;
  const selectedBudget = budget === undefined ? undefined : Math.min(surplus, budget);
  const missing = cash.error instanceof ApiError && [404, 409].includes(cash.error.status);
  const solve = usePlannerAction(api.solve);
  const prepare = usePlannerAction(() => {
    if (!title.trim()) throw new Error("Nhập tên mục tiêu.");
    const goal: Goal = {
      goalId, title: title.trim(),
      targetAmountVnd: readInteger(amount, "Số tiền mục tiêu", 1),
      horizonMonths: readInteger(months, "Kỳ hạn", 1),
      existingSavingsVnd: readInteger(savings, "Vốn đã có"),
    };
    const input: SolveInput = {
      goals: [goal], riskLevel, skipEmergencyFund: skip, monthlyBudgetOverrideVnd: selectedBudget,
      expectedActivePlanId: state.data?.activePlan?.planId ?? null,
    };
    return api.solve(input, true).then((response) => ({ input, response }));
  });

  return (
    <PlannerScreen title="Đặt mục tiêu" back="/app/goal/chat">
      <RequestStatus loading={state.loading} error={state.error} retry={state.reload} />
      {missing ? <MissingCashflow /> : <RequestStatus loading={cash.loading} error={cash.error} retry={cash.reload} />}
      <RequestStatus loading={suitability.loading} error={suitability.error} retry={suitability.reload} />
      {state.data && cash.data && !cash.error && (
        <form className="flex flex-col gap-3" onChange={() => setPreview(undefined)} onSubmit={async (event) => {
          event.preventDefault();
          setPreview(undefined);
          const result = await prepare.submit();
          if (result?.response.status === "PREVIEW") setPreview({ input: result.input, plan: result.response });
        }}>
          <fieldset disabled={prepare.pending || solve.pending} className="flex flex-col gap-3">
            <label className="flex flex-col gap-1.5 text-sm font-semibold">Tên mục tiêu
              <input className={inputClass} value={title} onChange={(event) => setTitle(event.target.value)} required />
            </label>
            <NumberField label="Số tiền mục tiêu (VND)" value={amount} onChange={setAmount} />
            <NumberField label="Kỳ hạn (tháng)" value={months} onChange={setMonths} />
            <NumberField label="Vốn đã có (VND)" value={savings} onChange={setSavings} />
            <RiskInput value={riskLevel} cap={cap} onChange={setRisk} />
            <FundingInputs safeSurplus={surplus} budget={selectedBudget} skip={skip}
              onBudget={(value) => { setBudget(value); setPreview(undefined); }} onSkip={setSkip} />
            {state.data?.activePlan && <Notice tone="info">Khi lưu, mục tiêu trong biểu mẫu này sẽ thay thế kế hoạch đang dùng.</Notice>}
            <ErrorNotice error={prepare.error} />
            <Button type="submit" disabled={state.loading || !!state.error || suitability.loading || !!suitability.error || prepare.pending || solve.pending}>Tính bản xem thử</Button>
          </fieldset>
        </form>
      )}
      <Button href="/app/risk/quiz" variant="ghost">Đánh giá khẩu vị rủi ro</Button>
      {preview && <>
        <h2 className="font-semibold">Bản xem thử</h2>
        <PlanNumbers plan={preview.plan} />
        <ErrorNotice error={solve.error} />
        <Button disabled={solve.pending} onClick={async () => {
          if ((await solve.submit(preview.input, false))?.status === "READY") router.push("/app/plan");
        }}>{solve.pending ? "Đang lưu…" : "Lưu kế hoạch"}</Button>
      </>}
    </PlannerScreen>
  );
}

export function LivePlanScreen({ sessionId }: SessionProps) {
  const api = plannerApi(sessionId);
  const state = useApi(api.state, [sessionId]);
  const cash = useApi(api.cashflow, [sessionId]);
  const suitability = useApi(api.suitability, [sessionId]);
  const active = state.data?.activePlan;
  const [risk, setRisk] = useState<number>();
  const [skip, setSkip] = useState(false);
  const [budget, setBudget] = useState<number>();
  const [preview, setPreview] = useState<{ input: SolveInput; plan: Simulation }>();
  const solve = usePlannerAction(api.solve);
  const surplus = cash.data?.safeSurplusVnd ?? 0;
  const cap = suitability.data?.willingnessLevel;
  const options: PlanOptions = {
    riskLevel: Math.min(risk ?? active?.simulation.effectiveRiskLevel ?? 2, cap ?? 5),
    skipEmergencyFund: skip,
    monthlyBudgetOverrideVnd: budget === undefined ? undefined : Math.min(surplus, budget),
  };
  const missing = cash.error instanceof ApiError && [404, 409].includes(cash.error.status);
  const ready = !!cash.data && !cash.error && !cash.loading && !suitability.loading && !suitability.error;

  async function previewGoals(goals: Goal[]) {
    if (!active || !ready) return;
    const input: SolveInput = { goals, ...options, expectedActivePlanId: active.planId };
    setPreview(undefined);
    const result = await solve.submit(input, true);
    if (result?.status === "PREVIEW") setPreview({ input, plan: result });
  }

  return (
    <PlannerScreen title="Kế hoạch tài chính" back="/app">
      <RequestStatus loading={state.loading} error={state.error} retry={state.reload} />
      {!active && !state.loading && !state.error && <>
        <Notice tone="info">Phiên này chưa có kế hoạch đã lưu.</Notice>
        <Button href="/app/goal/chat">Đặt mục tiêu với Piggy</Button>
      </>}
      {active && <>
        <Card>
          <h2 className="font-semibold">Kế hoạch v{active.version}</h2>
          <Values rows={active.goals.map((goal) => [goal.title, `${vnd(goal.targetAmountVnd)} · ${goal.horizonMonths} tháng`])} />
          {active.progressRatio != null && <p className="text-sm">Tiến độ ghi nhận {pct(active.progressRatio)}</p>}
        </Card>
        <PlanNumbers plan={active.simulation} />
        {active.status === "EXECUTED"
          ? <Notice tone="success">Đã góp kỳ đầu trên ví mô phỏng.</Notice>
          : <Button href="/app/debit" disabled={active.simulation.plannedMonthlyVnd === 0}>Xem phiếu góp kỳ đầu</Button>}
        {active.goals.length > 0 && <Card className="flex flex-col gap-3">
          <h2 className="font-semibold">Tính lại theo dòng tiền hiện tại</h2>
          {missing ? <MissingCashflow /> : <RequestStatus loading={cash.loading} error={cash.error} retry={cash.reload} />}
          <RequestStatus loading={suitability.loading} error={suitability.error} retry={suitability.reload} />
          <fieldset disabled={solve.pending} className="flex flex-col gap-3">
            <RiskInput value={options.riskLevel} cap={cap} onChange={(value) => { setRisk(value); setPreview(undefined); }} />
            <FundingInputs safeSurplus={surplus} budget={options.monthlyBudgetOverrideVnd} skip={skip}
              onBudget={(value) => { setBudget(value); setPreview(undefined); }}
              onSkip={(value) => { setSkip(value); setPreview(undefined); }} />
          </fieldset>
          <Button variant="secondary" disabled={solve.pending || !ready} onClick={() => previewGoals(active.goals)}>Xem thử kế hoạch mới</Button>
        </Card>}
        {ready && active.goals.length > 0 && <PlanAnalysis
          key={JSON.stringify([active.planId, options])} sessionId={sessionId} goals={active.goals} options={options}
        />}
        {active.simulation.feasibility.options.length > 0 && <Card className="flex flex-col gap-3">
          <h2 className="font-semibold">Phương án khi thiếu ngân sách</h2>
          {active.simulation.feasibility.options.map((option, index) => {
            if (option.type === "CUT_LEAKS") return <p key={index} className="text-sm">Giảm chi {vnd(option.cutVnd)}/tháng. Mức góp cần thiết {vnd(option.monthlyVnd)}/tháng.</p>;
            const goal = active.goals.find((item) => item.goalId === option.goalId);
            if (!goal) return null;
            const label = option.type === "EXTEND_HORIZON" ? `Kéo dài đến ${option.newHorizonMonths} tháng` : `Giảm mục tiêu còn ${vnd(option.newTargetVnd)}`;
            return <div key={index} className="flex flex-col gap-2 text-sm">
              <p>{goal.title} · {label}. Mức góp cần thiết {vnd(option.monthlyVnd)}/tháng.</p>
              <Button variant="secondary" size="sm" disabled={solve.pending || !ready} onClick={() => previewGoals(active.goals.map((item) =>
                item.goalId !== option.goalId ? item : option.type === "EXTEND_HORIZON"
                  ? { ...item, horizonMonths: option.newHorizonMonths }
                  : { ...item, targetAmountVnd: option.newTargetVnd },
              ))}>Xem thử phương án</Button>
            </div>;
          })}
        </Card>}
        <ErrorNotice error={solve.error} />
        {preview && <>
          <h2 className="font-semibold">Bản xem thử</h2>
          <PlanNumbers plan={preview.plan} />
          <Button disabled={solve.pending} onClick={async () => {
            if ((await solve.submit(preview.input, false))?.status === "READY") {
              setPreview(undefined);
              state.reload();
            }
          }}>Lưu thay đổi</Button>
        </>}
      </>}
      <Button href="/app/risk/result" variant="ghost">Xem kết quả khẩu vị rủi ro</Button>
      <Button href="/app/goal/chat" variant="secondary">Điều chỉnh qua chat</Button>
    </PlannerScreen>
  );
}
