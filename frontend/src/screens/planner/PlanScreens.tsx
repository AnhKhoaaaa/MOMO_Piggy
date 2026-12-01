import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { AiBubble, BottomBar, Screen, ScreenHeader, UserBubble } from "@/components/piggy";
import { Button, TextLink } from "@/components/ui/Button";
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
import { PlanReviewCard } from "./PlanReviewCard";

function PlanNumbers({ plan }: { plan: Simulation }) {
  const [selectedMonth, setSelectedMonth] = useState<number>();
  const last = plan.projectionSeries.at(-1);
  const point = plan.projectionSeries.find(({ month }) => month === selectedMonth) ?? last;
  return (
    <>
      <Card tone="pink">
        <Values rows={[
          ...(plan.fundingSchedule ? [
            ["Góp thêm tháng này", vnd(plan.plannedMonthlyVnd)],
            ["Từ tháng sau", `${vnd(plan.fundingSchedule.subsequentPlannedVnd)}/tháng`],
            ["Ngân sách các tháng sau", `${vnd(plan.fundingSchedule.subsequentBudgetVnd)}/tháng`],
          ] as [string, string][] : [
            ["Cần góp để đạt mục tiêu mỗi tháng", vnd(plan.totalMonthlyRequiredVnd)],
            ["Dự định góp mỗi tháng", vnd(plan.plannedMonthlyVnd)],
          ] as [string, string][]),
          [plan.fundingSchedule ? "Khoản dư an toàn tháng này" : "Tiền nhàn rỗi an toàn mỗi tháng", vnd(plan.safeSurplusVnd)],
          ["Mức rủi ro áp dụng", plan.effectiveRiskLevel],
        ]} />
        {plan.fundingSchedule && <p className="mt-2 text-sm">Lịch tách riêng tháng này và các tháng sau. Mức góp giảm khi từng mục tiêu hết thời hạn. Thu chi định kỳ và lợi suất là giả định cần theo dõi lại; chưa tự động chuyển tiền.</p>}
        {plan.fundingSchedule && plan.plannedMonthlyVnd === 0 && <p className="mt-2 text-sm">Tháng này không cần góp thêm theo phương án đã lưu; không tạo lệnh chuyển tiền 0 ₫.</p>}
        {plan.riskCapReason === "EMERGENCY_FUND_INSUFFICIENT" && <p className="mt-2 text-sm">Quỹ khẩn cấp chưa đủ. Core giới hạn mức rủi ro.</p>}
      </Card>
      {plan.feasibility.status !== "FEASIBLE" && <Notice>{plan.fundingSchedule ? "Lịch góp chưa khả thi trong ngân sách hoặc thời hạn hiện tại. Hãy xem phương án điều chỉnh trước khi lưu." : plan.feasibility.status === "NO_SURPLUS"
        ? "Khoản dư an toàn hiện là 0 ₫."
        : `Còn thiếu ${vnd(plan.feasibility.gapVnd)} mỗi tháng để đạt mục tiêu theo kế hoạch.`}</Notice>}
      {plan.allocationsByProduct.length > 0 && <Card>
        <h2 className="font-semibold">{plan.fundingSchedule ? "Phân bổ khoản góp thêm tháng này" : "Phân bổ dự kiến mỗi tháng"}</h2>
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

function savedSources(message: ChatState["messages"][number]) {
  try {
    const entry = JSON.parse(message.content) as { sources?: { title: string; location: string; checked_on?: string }[] };
    return Array.isArray(entry.sources) ? entry.sources.filter((source) => source && typeof source.title === "string" && typeof source.location === "string") : [];
  } catch {
    return [];
  }
}

function ChatSources({ message }: { message: ChatState["messages"][number] }) {
  const sources = savedSources(message);
  if (sources.length === 0) return null;
  return <details className="mt-2 text-sm">
    <summary className="cursor-pointer">Nguồn của câu trả lời</summary>
    {sources.map((source) =>
      <p key={source.location} className="mt-1 break-words">{sourceLink(source.location)
        ? <a className="text-pink-700 underline" href={source.location} target="_blank" rel="noreferrer">{source.title}</a>
        : <span>{source.title} · {source.location}</span>}{source.checked_on && ` · ${source.checked_on}`}</p>)}
  </details>;
}

export function LiveChatScreen({ sessionId }: SessionProps) {
  const api = plannerApi(sessionId);
  const chat = useApi(api.chat, [sessionId]);
  const suitability = useApi(api.suitability, [sessionId]);
  const messageInput = useRef<HTMLTextAreaElement>(null);
  const transcript = useRef<HTMLDivElement>(null);
  const followLatest = useRef(true);
  const [text, setText] = useState("");
  const [risk, setRisk] = useState(2);
  const [riskChanged, setRiskChanged] = useState(false);
  const [save, setSave] = useState(false);
  const [monthlyBudget, setMonthlyBudget] = useState("");
  const [result, setResult] = useState<PlanningResult>();
  const cap = suitability.data?.willingnessLevel;
  const riskLevel = Math.min(risk, cap ?? 5);
  const send = usePlannerAction((message: string, clarificationId?: string) => api.generate({
    rawText: message, riskLevel, riskLevelExplicit: riskChanged, clarificationId, preview: !save,
    monthlyBudgetOverrideVnd: monthlyBudget.trim() ? readInteger(monthlyBudget, "Ngân sách mỗi tháng") : undefined,
  }, save));
  const pending = result?.status === "NEEDS_CLARIFICATION" ? result : result ? null : chat.data?.clarification;

  useEffect(() => {
    const view = transcript.current;
    if (view && followLatest.current) view.scrollTop = view.scrollHeight;
  }, [chat.data, result, send.error]);

  async function submit(message: string, clarify = true) {
    const trimmed = message.trim();
    if (!trimmed || send.pending || suitability.loading || suitability.error) return;
    followLatest.current = true;
    const response = await send.submit(trimmed, clarify ? pending?.clarificationId : undefined);
    if (!response) return;
    setText((current) => current === message ? "" : current);
    setSave(false);
    setResult(response);
    if (response.status !== "NEEDS_CLARIFICATION") setMonthlyBudget("");
    chat.reload();
    suitability.reload();
  }

  return (
    <Screen className="h-dvh min-h-0 md:h-[calc(100dvh-48px)]">
      <ScreenHeader title="Trò chuyện với Piggy" subtitle="Ví mô phỏng" back="/app/cash-flow" askHref={null} />
      <main className="flex min-h-0 flex-1 flex-col">
        <div ref={transcript} role="region" aria-label="Tin nhắn trò chuyện" tabIndex={0}
          className="min-h-0 flex-1 overflow-y-auto overscroll-y-contain focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-visor-400"
          onScroll={(event) => {
            const view = event.currentTarget;
            followLatest.current = view.scrollHeight - view.scrollTop - view.clientHeight < 48;
          }}>
          <div className="flex flex-col gap-3 p-4">
            {chat.error && <RequestStatus loading={chat.loading} error={chat.error} retry={chat.reload} />}
            {chat.data?.messages.length === 0 && <AiBubble>Bạn muốn dành bao nhiêu tiền, cho mục tiêu gì và trong bao lâu?</AiBubble>}
            <details className="rounded-card bg-white p-3 text-sm">
              <summary className="cursor-pointer font-semibold">Công cụ lập kế hoạch</summary>
              <div className="mt-2 flex flex-wrap gap-2">
                {["Đánh giá khẩu vị rủi ro", "Tính quỹ khẩn cấp", "Xem lộ trình 3 pha", "Tối ưu danh mục", "Kiểm tra yêu cầu xác thực"].map((tool) => (
                  <Button key={tool} size="sm" variant="secondary" className="w-auto px-3" onClick={() => {
                    setText(tool);
                    messageInput.current?.focus();
                  }}>{tool}</Button>
                ))}
              </div>
            </details>
            <div className="flex flex-col gap-3" aria-live="polite">
              {chat.data?.messages.map((message, index) => message.role === "USER"
                ? <UserBubble key={index}>{message.content}</UserBubble>
                : <AiBubble key={index}><p className="whitespace-pre-line">{chatText(message)}</p><ChatSources message={message} /></AiBubble>)}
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
            {result?.status === "PRODUCT_QA" && result.planReview && <PlanReviewCard key={result.planReview.reviewId} review={result.planReview} sessionId={sessionId} />}
            {result?.status === "PRODUCT_QA" && <Card>
              <h2 className="font-semibold">Nguồn tham khảo</h2>
              {result.sources.map((source) => <p key={source.location} className="text-sm">{sourceLink(source.location)
                ? <a className="text-pink-700 underline" href={source.location} target="_blank" rel="noreferrer">{source.title}</a>
                : source.title} · {source.checkedOn}</p>)}
            </Card>}
            <ErrorNotice error={send.error} />
          </div>
        </div>
        <BottomBar>
          <form className="flex flex-col gap-2" onSubmit={(event) => { event.preventDefault(); void submit(text); }}>
            <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,0.75fr)] items-end gap-2">
              <RiskInput value={riskLevel} cap={cap} unchanged={!riskChanged} onChange={(value) => { setRisk(value); setRiskChanged(true); }} />
              <label className="flex items-start gap-2 py-2 text-sm">
                <input type="checkbox" className="mt-1" checked={save} onChange={(event) => setSave(event.target.checked)} />
                Lưu kế hoạch hoặc đánh giá
              </label>
            </div>
            <NumberField label="Ngân sách muốn góp mỗi tháng (VND, tùy chọn)" value={monthlyBudget} onChange={setMonthlyBudget} />
            <RequestStatus loading={suitability.loading} error={suitability.error} retry={suitability.reload} />
            <div className="grid grid-cols-[minmax(0,1fr)_auto] items-end gap-2">
              <label className="flex min-w-0">
                <span className="sr-only">Tin nhắn cho Piggy</span>
                <textarea id="planner-message" ref={messageInput} value={text} onChange={(event) => setText(event.target.value)}
                  className={inputClass + " resize-none"} placeholder="Nhắn cho Piggy…" rows={2} />
              </label>
              <Button type="submit" size="sm" className="px-3" disabled={send.pending || chat.loading || suitability.loading || !!suitability.error || !text.trim()}>
                {send.pending ? "Đang gửi…" : "Gửi tin nhắn"}
              </Button>
            </div>
          </form>
          <div className="flex flex-wrap justify-between gap-x-3 gap-y-1">
            <TextLink href="/app/goal/form">Nhập bằng biểu mẫu</TextLink>
            <TextLink href="/app/data-source">Chọn nguồn thu chi</TextLink>
          </div>
        </BottomBar>
      </main>
    </Screen>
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
  const [protectedIds, setProtectedIds] = useState<string[]>();
  const reviewAction = usePlannerAction(() => api.review(protectedIds));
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
        <fieldset className="flex flex-col gap-2 text-sm">
          <legend className="font-semibold">Giữ nguyên số tiền và thời hạn của mục tiêu</legend>
          {active.goals.map((goal) => <label key={goal.goalId} className="flex items-center gap-2">
            <input type="checkbox" checked={(protectedIds ?? state.data?.protectedGoalIds ?? []).includes(goal.goalId)} onChange={(event) => {
              const previous = protectedIds ?? state.data?.protectedGoalIds ?? [];
              setProtectedIds(event.target.checked ? [...previous, goal.goalId] : previous.filter((id) => id !== goal.goalId));
            }} />{goal.title}
          </label>)}
        </fieldset>
        <Button variant="secondary" disabled={reviewAction.pending} onClick={async () => { await reviewAction.submit(); state.reload(); }}>So sánh phương án theo dòng tiền hiện tại</Button>
        <ErrorNotice error={reviewAction.error} />
        {state.data?.planReview && <PlanReviewCard key={state.data.planReview.reviewId} review={state.data.planReview} sessionId={sessionId} onSaved={state.reload} />}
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
