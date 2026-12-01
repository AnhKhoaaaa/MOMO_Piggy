import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { SimulationChart } from "@/components/charts";
import { AiBanner, AiBubble, Avatar, BottomBar, ChatHeader, DesignIcon, Eyebrow, Mascot, Screen, UserBubble } from "@/components/piggy";
import { Button, TextLink } from "@/components/ui/Button";
import { Card, Notice, ProgressBar, RadioDot, Sheet, Tag } from "@/components/ui/primitives";
import { ApiError } from "@/core/api/client";
import {
  defaultUnassessedRiskCap, newIdentifier, plannerApi, productNames,
  type Cashflow, type Goal, type PlannerTrace, type PlanOptions, type PlanningResult, type Simulation, type SolveInput,
  type Tradeoff,
} from "@/core/api/planner";
import { pct, vnd } from "@/core/format";
import { useApi, useDebouncedApi } from "@/core/useApi";
import { useQueryParam } from "@/lib/useQueryParam";
import {
  ErrorNotice, FundingInputs, inputClass, MissingCashflow, NumberField, PlannerScreen, readInteger,
  PlannerTraceDetails, RequestStatus, RiskInput, type SessionProps, usePlannerAction, Values,
} from "./shared";
import { PlanAnalysis } from "./PlanAnalysis";
import { InstallmentProposalCard } from "./InstallmentProposalCard";

const spendingLabels: Record<string, string> = {
  EXPENSE_DINING: "Ăn uống",
  EXPENSE_SHOPPING: "Mua sắm",
  UNCATEGORIZED: "Chi chưa phân loại",
};

function PlanNumbers({ plan, showAlternatives = false }: { plan: Simulation; showAlternatives?: boolean }) {
  const [selectedMonth, setSelectedMonth] = useState<number>();
  const last = plan.projectionSeries.at(-1);
  const point = plan.projectionSeries.find(({ month }) => month === selectedMonth) ?? last;
  const spendingCuts = plan.feasibility.suggestedSpendingCuts ?? [];
  return (
    <>
      {plan.feasibility.status !== "FEASIBLE" && <Notice className="flex items-start gap-2"><DesignIcon name="plan-warning" /><span>{plan.feasibility.status === "NO_SURPLUS"
        ? "Khoản dư an toàn hiện là 0 ₫."
        : `Còn thiếu ${vnd(plan.feasibility.gapVnd)} mỗi tháng để đạt mục tiêu theo kế hoạch.`}</span></Notice>}
      {showAlternatives && <ChatAlternatives plan={plan} />}
      {plan.feasibility.status === "NO_SURPLUS" && plan.safeSurplusVnd === 0 && <Card>
        <h2 className="font-semibold">Rà soát chi biến đổi</h2>
        <p className="text-sm">Xem các khoản có thể giảm rồi tính lại khoản dư trước khi đặt mức góp.</p>
        {spendingCuts.length > 0 && <Values rows={
          spendingCuts.map(({ category, amountVnd }) => [
            spendingLabels[category] ?? "Chi biến đổi (khác)",
            `Xem xét giảm ${vnd(amountVnd)}/tháng`,
          ])
        } />}
      </Card>}
      {point && <Card>
        <h2 className="mb-2 font-semibold">Gốc và lãi dự phóng</h2>
        <SimulationChart points={plan.projectionSeries} selectedMonth={point.month} />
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
        <Values rows={(plan.goalProjections ?? []).map(({ title, horizonMonths, expectedCompletionMonth }) => [
          title,
          expectedCompletionMonth === null ? `Dự kiến chưa đạt trong ${horizonMonths} tháng`
            : expectedCompletionMonth === 0 ? "Đã đủ vốn ban đầu"
              : expectedCompletionMonth > horizonMonths ? `Nếu tiếp tục góp, dự kiến đạt tháng ${expectedCompletionMonth} (sau hạn)`
                : `Dự kiến đạt vào tháng ${expectedCompletionMonth}`,
        ])} />
      </Card>}
      {plan.allocationsByProduct.length > 0 && <Card>
        <h2 className="font-semibold">Phân bổ dự kiến mỗi tháng</h2>
        <Values rows={plan.allocationsByProduct.map((item) => [productNames[item.productId] ?? item.name, `${vnd(item.monthlyVnd)} · ${pct(item.ratio)}`])} />
      </Card>}
      <Card>
        <Values rows={[
          ["Cần góp mỗi tháng", vnd(plan.totalMonthlyRequiredVnd)],
          ["Dự định góp mỗi tháng", vnd(plan.plannedMonthlyVnd)],
          ["Khoản dư nền mỗi tháng", vnd(plan.safeSurplusVnd)],
          ["Mức rủi ro áp dụng", plan.effectiveRiskLevel],
        ]} />
        {plan.riskCapReason === "EMERGENCY_FUND_INSUFFICIENT" && <p className="mt-2 text-xs text-muted">Quỹ khẩn cấp chưa đủ. Piggy áp dụng trần rủi ro.</p>}
      </Card>
      <PlannerTraceDetails trace={plan.trace} />
    </>
  );
}

function AssistantMessage({ content }: { content: string }) {
  let message = content;
  let trace: PlannerTrace | undefined;
  try {
    const result = JSON.parse(content);
    message = result?.clarification_question || result?.ai_explanation || content;
    if (result?.trace) {
      trace = {
        toolsUsed: result.trace.tools_used ?? [],
        policyVersion: result.trace.policy_version,
        transactionIds: result.trace.transaction_ids ?? [],
      };
    }
  } catch {
    // Older chat entries may contain plain text.
  }
  return <><p className="whitespace-pre-line">{message}</p><PlannerTraceDetails trace={trace} /></>;
}

function sourceLink(location: string) {
  return /^https?:\/\//i.test(location);
}

export function LiveChatScreen({ sessionId }: SessionProps) {
  const api = plannerApi(sessionId);
  const chat = useApi(api.chat, [sessionId]);
  const suitability = useApi(api.suitability, [sessionId]);
  const messageInput = useRef<HTMLTextAreaElement>(null);
  const actions = useRef<HTMLDetailsElement>(null);
  const transcript = useRef<HTMLElement>(null);
  const followLatest = useRef(true);
  const topic = useQueryParam("topic");
  const [entry, setText] = useState<string>();
  const text = entry ?? (topic ? `Mình muốn lập mục tiêu ${topic}. Piggy giúp mình tra giá nhé.` : "");
  const [risk, setRisk] = useState(2);
  const [save, setSave] = useState(false);
  const [result, setResult] = useState<PlanningResult>();
  const cap = suitability.data?.willingnessLevel;
  const riskLevel = Math.min(risk, cap ?? defaultUnassessedRiskCap);
  const send = usePlannerAction((message: string, clarificationId: string | undefined, applyChanges: boolean, reviewedPreviewId?: string) => api.generate({
    rawText: message, riskLevel, clarificationId, preview: !applyChanges, reviewedPreviewId,
  }, applyChanges));
  const pending = result?.status === "NEEDS_CLARIFICATION" ? result : result ? null : chat.data?.clarification;
  const confirmLabel = "Xác nhận lưu đánh giá";
  const awaitingAssessment = pending?.quickOptions.includes(confirmLabel) ?? false;

  useEffect(() => {
    const view = transcript.current;
    if (view && followLatest.current) view.scrollTop = view.scrollHeight;
  }, [chat.data, result, send.error]);

  async function submit(message: string, clarify = true, previewId?: string) {
    const trimmed = message.trim();
    if (!trimmed || send.pending || chat.loading || suitability.loading || suitability.error) return;
    followLatest.current = true;
    const isConfirmation = clarify && awaitingAssessment && trimmed.toLocaleLowerCase("vi") === confirmLabel.toLocaleLowerCase("vi");
    const saveReview = /^(?:hãy\s+)?lưu\s+(?:(?:cả|\d+|hai|ba)\s+)*(?:kế hoạch|mục tiêu)(?:\s+này)?(?:\s+(?:nhé|giúp mình))?[.!]?$/i.test(trimmed);
    const reviewedPreviewId = previewId ?? (saveReview && result?.status === "PREVIEW" ? result.previewId ?? undefined : undefined);
    const continuation = clarify && (!awaitingAssessment || isConfirmation);
    const response = await send.submit(trimmed, continuation && !saveReview ? pending?.clarificationId : undefined,
      isConfirmation || saveReview || !!previewId || save, reviewedPreviewId);
    if (!response) return;
    setText((current) => (current ?? text) === message ? "" : current);
    setSave(false);
    setResult(response);
    chat.reload();
    suitability.reload();
  }

  return (
    <Screen className="h-dvh min-h-0! md:h-[calc(100dvh-48px)]">
      <ChatHeader back="/app/cash-flow" />
      <main ref={transcript} aria-label="Tin nhắn trò chuyện" tabIndex={0}
        className="min-h-0 flex-1 overflow-y-auto overscroll-y-contain focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-visor-400"
        onScroll={(event) => {
          const view = event.currentTarget;
          followLatest.current = view.scrollHeight - view.scrollTop - view.clientHeight < 48;
        }}>
        <AiBanner />
        <div className="flex flex-col gap-3 p-4">
          {chat.error && <RequestStatus loading={chat.loading} error={chat.error} retry={chat.reload} />}
          {chat.data?.messages.length === 0 && <AiBubble>Bạn đang ấp ủ mục tiêu gì thế? Cứ kể Piggy nghe nhé!</AiBubble>}
          <div className="flex flex-col gap-3" aria-live="polite">
            {chat.data?.messages.map((message, index) => message.role === "USER"
              ? <UserBubble key={index}>{message.content}</UserBubble>
              : <AiBubble key={index}><AssistantMessage content={message.content} /></AiBubble>)}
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
              <Button key={option} variant="secondary" size="sm" fullWidth={false} className="border-pink-200 px-3" disabled={send.pending} onClick={() => {
                if (/^(?:khác$|nhập\s)/i.test(option.trim())) messageInput.current?.focus();
                else void submit(option);
              }}>{option}</Button>
            ))}
            {!awaitingAssessment && text.trim() && <Button variant="ghost" size="sm" fullWidth={false} className="px-3"
              disabled={send.pending} onClick={() => submit(text, false)}>Gửi như câu mới</Button>}
          </div>}
          {result?.status === "PREVIEW" && result.installmentProposal && <InstallmentProposalCard proposal={result.installmentProposal} />}
          {result?.status === "PREVIEW" && !result.installmentProposal && <section className="flex flex-col gap-3 rounded-card border-2 border-dashed border-visor-400 bg-white p-3">
            <Notice>Bản xem thử · chưa lưu</Notice>
            {result.previewId && <Card>
              <h2 className="font-semibold">Kiểm tra mục tiêu trước khi lưu</h2>
              <Values rows={(result.goalProjections ?? []).map((goal) => [
                goal.title, `${vnd(goal.targetAmountVnd)} · ${goal.horizonMonths} tháng`,
              ])} />
              <Button disabled={send.pending || chat.loading} onClick={() => submit("Lưu kế hoạch này", false, result.previewId ?? undefined)}>Lưu kế hoạch này</Button>
            </Card>}
            <PlanNumbers plan={result} showAlternatives />
            <Button variant="ghost" size="sm" onClick={() => setResult(undefined)}>Bỏ bản xem thử</Button>
          </section>}
          {result?.status === "READY" && <>
            <ChatAlternatives plan={result} />
            <Button href="/app/plan">Xem kế hoạch đã lưu</Button>
          </>}
          {result?.status === "PRODUCT_QA" && <Card>
            <h2 className="font-semibold">Nguồn tham khảo</h2>
            {result.sources.map((source) => <p key={source.location} className="text-sm">{sourceLink(source.location)
              ? <a className="text-pink-700 underline" href={source.location} target="_blank" rel="noreferrer">{source.title}</a>
              : source.title} · {source.checkedOn}</p>)}
          </Card>}
          <RequestStatus loading={suitability.loading} error={suitability.error} retry={suitability.reload} />
          <ErrorNotice error={send.error} />
          {send.pending && <div role="status" className="flex items-center gap-2 text-xs text-muted">
            <Mascot expression="thinking" size={38} /> Piggy đang xử lý…
          </div>}
        </div>
      </main>
      <BottomBar className="pb-[max(24px,env(safe-area-inset-bottom))]">
        <details ref={actions}>
          <summary className="cursor-pointer px-2 py-1 text-xs font-semibold text-visor-700">Trợ giúp lập kế hoạch</summary>
          <div className="max-h-[min(36dvh,280px)] overflow-y-auto px-2 py-2">
            <div className="flex flex-wrap gap-2">
              {["Đánh giá khẩu vị rủi ro", "Tính quỹ khẩn cấp", "Xem lộ trình 3 pha", "Tối ưu danh mục", "Kiểm tra yêu cầu xác thực"].map((tool) => (
                <Button key={tool} size="sm" variant="secondary" fullWidth={false} className="px-3"
                  disabled={send.pending || chat.loading || suitability.loading || !!suitability.error} onClick={() => {
                  if (actions.current) actions.current.open = false;
                  void submit(tool, false);
                }}>{tool}</Button>
              ))}
            </div>
            <div className="mt-3 flex flex-col gap-2 border-t border-line pt-3">
              <RiskInput value={riskLevel} cap={cap} onChange={setRisk} />
              <label className="flex items-start gap-2 text-sm">
                <input type="checkbox" className="mt-1" checked={save} onChange={(event) => setSave(event.target.checked)} />
                Lưu kế hoạch khi gửi
              </label>
              <TextLink href="/app/data-source">Chọn nguồn thu chi</TextLink>
            </div>
          </div>
        </details>
        <form className="flex items-center gap-2" onSubmit={(event) => { event.preventDefault(); void submit(text); }}>
          <textarea aria-label="Tin nhắn cho Piggy" ref={messageInput} value={text} onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              if (!send.pending && !chat.loading) void submit(text);
            } }}
            className="h-11 min-w-0 flex-1 resize-none rounded-full bg-visor-50 px-4 py-3 text-sm"
            placeholder="Nhắn cho Piggy…" rows={1} />
          {text.trim()
            ? <Button type="submit" size="sm" fullWidth={false} className="px-4" disabled={send.pending || chat.loading || suitability.loading || !!suitability.error}>Gửi tin nhắn</Button>
            : <Button href="/app/goal/form" variant="ghost" size="sm" fullWidth={false} className="bg-visor-50 px-3 text-visor-700">Biểu mẫu</Button>}
        </form>
      </BottomBar>
    </Screen>
  );
}

const goalPresets = ["Laptop", "Du lịch", "Xe máy", "Học phí", "Cọc thuê nhà", "Quỹ dự phòng"];

function blankGoal() {
  return { id: newIdentifier(), title: "", amount: "", months: "", savings: "0" };
}

export function LiveGoalForm({ sessionId }: SessionProps) {
  const api = plannerApi(sessionId);
  const router = useRouter();
  const state = useApi(api.state, [sessionId]);
  const cash = useApi(api.cashflow, [sessionId]);
  const suitability = useApi(api.suitability, [sessionId]);
  const [goalRows, setGoalRows] = useState(() => [blankGoal()]);
  const [risk, setRisk] = useState(2);
  const [skip, setSkip] = useState(false);
  const [budget, setBudget] = useState<number>();
  const [preview, setPreview] = useState<{ input: SolveInput; plan: Simulation }>();
  const cap = suitability.data?.willingnessLevel;
  const riskLevel = Math.min(risk, cap ?? defaultUnassessedRiskCap);
  const surplus = cash.data?.safeSurplusVnd ?? 0;
  const selectedBudget = budget === undefined ? undefined : Math.min(surplus, budget);
  const missing = cash.error instanceof ApiError && [404, 409].includes(cash.error.status);
  const solve = usePlannerAction(async (input: SolveInput) => {
    try {
      return await api.solve(input, false);
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 409) throw error;
      setPreview(undefined);
      state.reload();
      cash.reload();
      suitability.reload();
      throw new Error("Kế hoạch đã thay đổi. Hãy chọn Lập kế hoạch để xem lại trước khi lưu.");
    }
  });
  function changeGoal(id: string, patch: Partial<Omit<ReturnType<typeof blankGoal>, "id">>) {
    setPreview(undefined);
    setGoalRows((rows) => rows.map((row) => row.id === id ? { ...row, ...patch } : row));
  }
  const prepare = usePlannerAction(() => {
    const goals = goalRows.map(({ id, title, amount, months, savings }, index): Goal => {
      const label = `Mục tiêu ${index + 1}`;
      if (!title.trim()) throw new Error(`${label} cần tên.`);
      return {
        goalId: id, title: title.trim(),
        targetAmountVnd: readInteger(amount, `${label} · Số tiền cần có`, 1),
        horizonMonths: readInteger(months, `${label} · Kỳ hạn`, 1),
        existingSavingsVnd: readInteger(savings, `${label} · Vốn sẵn có`),
        goalType: title.trim() === "Quỹ dự phòng" ? "EMERGENCY" : undefined,
      };
    });
    const input: SolveInput = {
      goals, riskLevel, skipEmergencyFund: skip, monthlyBudgetOverrideVnd: selectedBudget,
      expectedActivePlanId: state.data?.activePlan?.planId ?? null,
    };
    return api.solve(input, true).then((response) => ({ input, response }));
  });

  return (
    <PlannerScreen title="Mục tiêu của bạn" subtitle="Nhập bằng biểu mẫu" back="/app/goal/chat"
      footer={state.data && cash.data && !cash.error && <BottomBar tone="canvas" className="pb-[max(30px,env(safe-area-inset-bottom))]">
        {preview ? <Button disabled={solve.pending} onClick={async () => {
          if ((await solve.submit(preview.input))?.status === "READY") router.push("/app/plan");
        }}>{solve.pending ? "Đang lưu…" : "Lưu kế hoạch"}</Button>
          : <Button form="planner-goal-form" type="submit" disabled={state.loading || !!state.error || suitability.loading ||
            !!suitability.error || prepare.pending || solve.pending}>{prepare.pending ? "Đang tính…" : "Lập kế hoạch"}</Button>}
      </BottomBar>}>
      <RequestStatus loading={state.loading} error={state.error} retry={state.reload} />
      {missing ? <MissingCashflow /> : <RequestStatus loading={cash.loading} error={cash.error} retry={cash.reload} />}
      <RequestStatus loading={suitability.loading} error={suitability.error} retry={suitability.reload} />
      {state.data && cash.data && !cash.error && (
        <form id="planner-goal-form" className="flex flex-col gap-3" onChange={() => setPreview(undefined)} onSubmit={async (event) => {
          event.preventDefault();
          setPreview(undefined);
          const result = await prepare.submit();
          if (result?.response.status === "PREVIEW") setPreview({ input: result.input, plan: result.response });
        }}>
          <fieldset disabled={prepare.pending || solve.pending} className="flex flex-col gap-3">
            {goalRows.map(({ id, title, amount, months, savings }, index) => <Card key={id} className="flex flex-col gap-3">
              <div className="flex items-center justify-between">
                <Eyebrow>Mục tiêu {index + 1}</Eyebrow>
                {goalRows.length > 1 && <button type="button" className="text-xs font-semibold text-pink-700"
                  aria-label={`Xóa mục tiêu ${index + 1}`} onClick={() => {
                    setGoalRows((rows) => rows.filter((row) => row.id !== id)); setPreview(undefined);
                  }}>Xóa</button>}
              </div>
              <label className="flex flex-col gap-1.5 text-[13px] font-medium">Tên mục tiêu
                <input className={`${inputClass} text-center`} value={title} placeholder="Ví dụ: Đặt cọc căn hộ"
                  onChange={(event) => changeGoal(id, { title: event.target.value })} required />
              </label>
              <div className="flex flex-wrap gap-1.5">
                {goalPresets.map((preset) => <button key={preset} type="button"
                  className="rounded-full border border-pink-200 px-3 py-2 text-xs font-semibold aria-pressed:bg-pink-50"
                  aria-pressed={title === preset} onClick={() => changeGoal(id, { title: preset })}>{preset}</button>)}
              </div>
              <NumberField label="Số tiền cần có (VND)" value={amount} placeholder="300.000.000"
                onChange={(value) => changeGoal(id, { amount: value })} />
              <TextLink href={`/app/goal/chat${title.trim() ? "?topic=" + encodeURIComponent(title.trim()) : ""}`} className="text-xs">
                Chưa biết cần bao nhiêu? Để Piggy tra giá
              </TextLink>
              <div className="grid grid-cols-2 gap-2">
                <NumberField label="Kỳ hạn (tháng)" value={months} placeholder="48" onChange={(value) => changeGoal(id, { months: value })} />
                <NumberField label="Vốn sẵn có (VND)" value={savings} onChange={(value) => changeGoal(id, { savings: value })} />
              </div>
              <p className="text-xs leading-relaxed text-muted">Vốn sẵn có được dành riêng cho mục tiêu này, không tính vào quỹ khẩn cấp.</p>
            </Card>)}
            {goalRows.length < 20 && <button type="button"
              className="rounded-btn border border-dashed border-visor-200 py-3 text-sm font-semibold text-visor-700"
              onClick={() => { setGoalRows((rows) => [...rows, blankGoal()]); setPreview(undefined); }}>+ Thêm mục tiêu</button>}
            <details className="rounded-card bg-white p-3">
              <summary className="cursor-pointer text-sm font-semibold text-visor-700">Tùy chọn lập kế hoạch</summary>
              <div className="mt-3 flex flex-col gap-3">
                <RiskInput value={riskLevel} cap={cap} onChange={setRisk} />
                <FundingInputs safeSurplus={surplus} budget={selectedBudget} skip={skip}
                  onBudget={(value) => { setBudget(value); setPreview(undefined); }} onSkip={setSkip} />
                <TextLink href="/app/risk/quiz">Đánh giá khẩu vị rủi ro</TextLink>
              </div>
            </details>
            {state.data?.activePlan && <Notice tone="info">Khi lưu, mục tiêu trong biểu mẫu này sẽ thay thế kế hoạch đang dùng.</Notice>}
            <ErrorNotice error={prepare.error} />
          </fieldset>
        </form>
      )}
      {preview && <>
        <h2 className="font-semibold">Bản xem thử</h2>
        <PlanNumbers plan={preview.plan} />
        <ErrorNotice error={solve.error} />
      </>}
    </PlannerScreen>
  );
}

function usesCurrentCashflow(plan: Simulation, cashflow: Cashflow) {
  const inputs = plan.cashflowInputs;
  return inputs != null &&
    inputs.safeSurplusVnd === cashflow.safeSurplusVnd &&
    inputs.incomeStableVnd === cashflow.incomeStableVnd &&
    inputs.expenseFixedVnd === cashflow.expenseFixedVnd &&
    inputs.expenseVarAvgVnd === cashflow.expenseVarAvgVnd &&
    inputs.emergencyFund.currentVnd === cashflow.emergencyFund.currentVnd &&
    inputs.emergencyFund.targetVnd === cashflow.emergencyFund.targetVnd &&
    inputs.leaks.length === cashflow.leaks.length &&
    inputs.leaks.every((item) => cashflow.leaks.some((current) =>
      current.category === item.category && current.monthlyAvgVnd === item.monthlyAvgVnd &&
      current.suggestedCutVnd === item.suggestedCutVnd));
}

function tradeoffPreview<T extends Pick<Goal, "goalId" | "title">>(option: Exclude<Tradeoff, { type: "CUT_LEAKS" }>, goals: T[]) {
  const title = (id: string) => goals.find((goal) => goal.goalId === id)?.title ?? "Mục tiêu";
  if (option.type === "PRIORITIZE_GOAL") {
    return {
      label: `Ưu tiên ${title(option.goalId)}`,
      detail: [`Dự kiến góp ${vnd(option.monthlyVnd)}/tháng cho mục tiêu này. Các mục tiêu khác vẫn được giữ và có thể đạt muộn hơn.`],
      goals: goals.map((goal) => "goalType" in goal && goal.goalType === "EMERGENCY" ? goal : {
        ...goal, priority: goal.goalId === option.goalId ? "HIGH" as const : "LOW" as const,
      }),
    };
  }
  const changes = option.type === "ADJUST_GOALS" ? option.adjustments : [option];
  return {
    label: option.type === "ADJUST_GOALS" ? "Điều chỉnh các mục tiêu cùng lúc"
      : option.type === "EXTEND_HORIZON" ? `Thêm thời gian cho ${title(option.goalId)}` : `Giảm ngân sách đích của ${title(option.goalId)}`,
    detail: [
      ...changes.map((change) => {
        const label = change.type === "EXTEND_HORIZON" ? `Kéo dài đến ${change.newHorizonMonths} tháng`
          : `Giảm mục tiêu còn ${vnd(change.newTargetVnd)}`;
        return `${title(change.goalId)} · ${label} · Cần góp ${vnd(change.monthlyVnd)}/tháng.`;
      }),
      ...(option.type === "ADJUST_GOALS" ? [`Tổng mức góp theo phương án ${vnd(option.monthlyVnd)}/tháng.`] : []),
    ],
    goals: goals.map((goal) => {
      const change = changes.find(({ goalId }) => goalId === goal.goalId);
      if (!change) return goal;
      return change.type === "EXTEND_HORIZON" ? { ...goal, horizonMonths: change.newHorizonMonths }
        : { ...goal, targetAmountVnd: change.newTargetVnd };
    }),
  };
}

function ChatAlternatives({ plan }: { plan: Simulation }) {
  if (plan.feasibility.status !== "OVER_BUDGET") return null;
  const options = plan.feasibility.options;
  return <Card className="flex flex-col gap-2">
    <h2 className="font-semibold">Phương án khi ngân sách chưa đủ</h2>
    {!options.length && <p className="text-sm text-muted">Piggy chưa tìm được phương án phù hợp với mức góp hiện tại. Hãy thử chỉnh số tiền mục tiêu hoặc thời hạn.</p>}
    {options.map((option, index) => {
      const item = option.type === "CUT_LEAKS"
        ? { label: "Giảm chi linh hoạt", detail: [`Nếu giảm chi ${vnd(option.cutVnd)}/tháng, mức góp cần thiết là ${vnd(option.monthlyVnd)}/tháng.`] }
        : tradeoffPreview(option, plan.goalProjections ?? []);
      return <section key={index} className="rounded-field border border-line p-3 text-sm">
        <h3 className="font-semibold">{item.label}</h3>
        {item.detail.map((line) => <p key={line} className="mt-1 text-xs text-muted">{line}</p>)}
      </section>;
    })}
  </Card>;
}

export function LiveShortfallScreen(props: SessionProps) {
  return <LivePlanScreen {...props} showShortfall />;
}

export function LivePlanScreen({ sessionId, showShortfall = false }: SessionProps & { showShortfall?: boolean }) {
  const api = plannerApi(sessionId);
  const state = useApi(() => api.state(true), [sessionId]);
  const cash = useApi(api.cashflow, [sessionId]);
  const suitability = useApi(api.suitability, [sessionId]);
  const active = state.data?.activePlan;
  const [risk, setRisk] = useState<number>();
  const [skip, setSkip] = useState<boolean>();
  // Undefined inherits the saved budget. Null explicitly clears the override.
  const [budget, setBudget] = useState<number | null>();
  const [trialCurrentPeriod, setTrialCurrentPeriod] = useState(false);
  const [whatIfGoals, setWhatIfGoals] = useState<Goal[]>();
  const [shortfallOpen, setShortfallOpen] = useState(showShortfall);
  const [selectedTradeoff, setSelectedTradeoff] = useState<number>();
  const surplus = cash.data?.safeSurplusVnd ?? 0;
  const cap = suitability.data?.willingnessLevel;
  const savedBudget = active?.simulation.monthlyBudgetOverrideVnd ?? undefined;
  const options: PlanOptions = {
    riskLevel: Math.min(risk ?? active?.requestedRiskLevel ?? active?.simulation.effectiveRiskLevel ?? defaultUnassessedRiskCap, cap ?? defaultUnassessedRiskCap),
    skipEmergencyFund: skip ?? active?.simulation.skipEmergencyFund ?? false,
    monthlyBudgetOverrideVnd: budget === undefined ? savedBudget : budget ?? undefined,
  };
  const missing = cash.error instanceof ApiError && [404, 409].includes(cash.error.status);
  const ready = !!cash.data && !cash.error && !cash.loading && !state.loading && !state.error
    && !suitability.loading && !suitability.error;
  const currentCashflow = !cash.loading && !cash.error ? cash.data : undefined;
  const stale = !!(active && currentCashflow && !usesCurrentCashflow(active.simulation, currentCashflow));
  const availableNow = state.data?.withdrawalCapacity?.availableNowVnd;
  const trialBudget = trialCurrentPeriod ? availableNow : options.monthlyBudgetOverrideVnd;
  const whatIfInput = active && ready && whatIfGoals && (!trialCurrentPeriod || availableNow !== undefined)
    ? { goals: whatIfGoals, ...options, monthlyBudgetOverrideVnd: trialBudget, expectedActivePlanId: active.planId } : null;
  const whatIf = useDebouncedApi(whatIfInput, async (input) => {
    if (!input) return null;
    const response = await api.solve(input, true);
    if (response.status !== "PREVIEW") throw new Error("Piggy chưa tính được bản xem thử.");
    return { input, plan: response };
  });
  const solve = usePlannerAction(async (input: SolveInput) => {
    try {
      return await api.solve(input, false);
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 409) throw error;
      state.reload();
      cash.reload();
      suitability.reload();
      whatIf.reload();
      throw new Error("Kế hoạch đã thay đổi. Piggy đang tính lại bản xem thử để bạn kiểm tra trước khi lưu.");
    }
  });
  const preview = whatIfInput && whatIf.data && !whatIf.loading && !whatIf.error
    && JSON.stringify(whatIf.data.input) === JSON.stringify(whatIfInput) ? whatIf.data : undefined;
  const tradeoffPlan = preview?.plan ?? (stale ? undefined : active?.simulation);
  const tradeoffGoals = preview?.input.goals ?? active?.goals ?? [];
  const tradeoffs = tradeoffPlan?.feasibility.options ?? [];
  const firstAdjustable = tradeoffs.findIndex((option) => option.type !== "CUT_LEAKS");
  const selectedOption = tradeoffs[selectedTradeoff ?? firstAdjustable];
  const selectedScenario = selectedOption && selectedOption.type !== "CUT_LEAKS"
    ? tradeoffPreview(selectedOption, tradeoffGoals) : undefined;

  return (
    <PlannerScreen title={active?.goals.length === 1 ? `Kế hoạch · ${active.goals[0].title}` : "Kế hoạch tài chính"}
      subtitle={active ? `Phiên bản v${active.version} · đang áp dụng` : undefined} back="/app"
      footer={active?.status === "DRAFT" && !preview && <BottomBar>
        <Button href="/app/debit" disabled={active.simulation.plannedMonthlyVnd === 0}>Xem phiếu góp kỳ đầu</Button>
      </BottomBar>}>
      <RequestStatus loading={state.loading} error={state.error} retry={state.reload} />
      {!active && !state.loading && !state.error && <>
        <Notice tone="info">Phiên này chưa có kế hoạch đã lưu.</Notice>
        <Button href="/app/goal/chat">Đặt mục tiêu với Piggy</Button>
      </>}
      {active && <>
        <Card>
          <h2 className="sr-only">Kế hoạch v{active.version}</h2>
          <div className="grid grid-cols-3 gap-2 text-xs leading-snug">
            <div><p className="text-muted">Mục tiêu</p><p className="font-semibold wrap-anywhere">{vnd(active.goals.reduce((total, goal) => total + goal.targetAmountVnd, 0))}</p></div>
            <div><p className="text-muted">Kỳ hạn</p><p className="font-semibold">{active.goals.length > 0 ? Math.max(...active.goals.map(({ horizonMonths }) => horizonMonths)) : "—"} tháng</p></div>
            <div><p className="text-muted">Góp mỗi tháng</p><p className="font-semibold wrap-anywhere">{vnd(active.simulation.plannedMonthlyVnd)}</p></div>
          </div>
          {active.goals.length > 1 && <div className="mt-2"><Values rows={active.goals.map((goal) => [goal.title, `${vnd(goal.targetAmountVnd)} · ${goal.horizonMonths} tháng`])} /></div>}
          {active.progressRatio != null && <div className="mt-3 space-y-1">
            <p className="flex justify-between gap-2 text-xs">Tiến độ đã ghi nhận <strong>{pct(active.progressRatio)}</strong></p>
            <ProgressBar value={active.progressRatio} />
          </div>}
          {tradeoffPlan && tradeoffPlan.feasibility.options.length > 0 && <Notice className="mt-3">
            <p className="flex items-center gap-2 font-semibold"><DesignIcon name="plan-warning" /> Còn thiếu {vnd(tradeoffPlan.feasibility.gapVnd)}/tháng</p>
            <Button size="md" className="mt-2" onClick={() => { setSelectedTradeoff(undefined); setShortfallOpen(true); }}>Xem cách chỉnh <DesignIcon name="plan-arrow" /></Button>
          </Notice>}
        </Card>
        {stale && currentCashflow && <Notice tone="info" role="status">
          {active.simulation.cashflowInputs
            ? "Kế hoạch đã lưu dùng dữ liệu dòng tiền trước khi có thay đổi."
            : "Kế hoạch này được lưu trước khi Piggy ghi nhận dữ liệu dòng tiền dùng để tính."}
          {" "}Khoản dư lúc lập là {vnd(active.simulation.safeSurplusVnd)}/tháng. Khoản dư hiện tại là {vnd(currentCashflow.safeSurplusVnd)}/tháng.
          {" "}Hãy tính lại để xem khả năng đạt mục tiêu và các phương án theo số liệu hiện tại.
        </Notice>}
        {state.data?.installmentProposal && <InstallmentProposalCard proposal={state.data.installmentProposal} />}
        <PlanNumbers plan={active.simulation} />
        {availableNow !== undefined && active.status === "DRAFT" && <Card className="flex flex-col gap-2">
          <Values rows={[
            ["Dự định góp mỗi tháng", vnd(active.simulation.plannedMonthlyVnd)],
            ["Có thể trích kỳ này", vnd(availableNow)],
          ]} />
          {active.simulation.plannedMonthlyVnd > availableNow && <>
            <Notice tone="warn">Hạn mức kỳ này đã thấp hơn mức góp dự kiến. Phiếu góp theo mức đang lưu sẽ bị chặn.</Notice>
            {active.goals.length > 0 && <Button variant="secondary" disabled={!ready || solve.pending}
              onClick={() => { setTrialCurrentPeriod(true); setWhatIfGoals(active.goals); }}>
              Xem thử với {vnd(availableNow)}
            </Button>}
          </>}
        </Card>}
        {active.status === "EXECUTED" && <Notice tone="success">Đã góp kỳ đầu trên ví mô phỏng.</Notice>}
        {active.goals.length > 0 && <Card className="flex flex-col gap-3">
          <h2 className="font-semibold">Tính lại theo dòng tiền hiện tại</h2>
          {missing ? <MissingCashflow /> : <RequestStatus loading={cash.loading} error={cash.error} retry={cash.reload} />}
          <RequestStatus loading={suitability.loading} error={suitability.error} retry={suitability.reload} />
          <fieldset disabled={solve.pending} className="flex flex-col gap-3">
            <RiskInput value={options.riskLevel} cap={cap} onChange={setRisk} />
            <FundingInputs safeSurplus={surplus}
              budget={options.monthlyBudgetOverrideVnd == null ? undefined : Math.min(surplus, options.monthlyBudgetOverrideVnd)}
              skip={options.skipEmergencyFund ?? false}
              onBudget={(value) => {
                setTrialCurrentPeriod(false);
                setBudget(value ?? null);
                setWhatIfGoals((goals) => goals ?? active.goals);
              }}
              onSkip={setSkip} />
          </fieldset>
          <Button variant="secondary" disabled={solve.pending || !ready} onClick={() => {
            setTrialCurrentPeriod(false);
            if (JSON.stringify(whatIfGoals) === JSON.stringify(active.goals)) whatIf.reload();
            else setWhatIfGoals(active.goals);
          }}>{stale ? "Tính lại theo dòng tiền hiện tại" : "Xem thử kế hoạch mới"}</Button>
          {whatIfInput && <RequestStatus loading={whatIf.loading || (!preview && !whatIf.error)} error={whatIf.error} retry={whatIf.reload} />}
        </Card>}
        {ready && active.goals.length > 0 && <PlanAnalysis
          key={`${active.planId}-${stale}`} sessionId={sessionId} goals={active.goals} cashflowChanged={stale} options={{
            riskLevel: active.requestedRiskLevel ?? active.simulation.effectiveRiskLevel,
            skipEmergencyFund: active.simulation.skipEmergencyFund ?? false,
            monthlyBudgetOverrideVnd: active.simulation.monthlyBudgetOverrideVnd ?? undefined,
          }}
        />}
        {tradeoffPlan && tradeoffPlan.feasibility.options.length > 0 && <Sheet open={shortfallOpen}
          onClose={() => setShortfallOpen(false)} label="Phương án khi thiếu ngân sách">
          <div className="flex items-center gap-3">
            <Mascot expression="thinking" size={56} />
            <div><h2 className="text-lg font-semibold">Còn thiếu {vnd(tradeoffPlan.feasibility.gapVnd)}/tháng</h2>
              <p className="text-xs text-muted">Chọn cách điều chỉnh để tạo bản xem thử.</p></div>
          </div>
          {tradeoffs.map((option, index) => {
            if (option.type === "CUT_LEAKS") return <Notice key={index}>Có thể giảm chi {vnd(option.cutVnd)}/tháng. Mức góp cần thiết {vnd(option.monthlyVnd)}/tháng. <TextLink href="/app/cash-flow">Kiểm tra số thu chi</TextLink></Notice>;
            const scenario = tradeoffPreview(option, tradeoffGoals);
            const selected = index === (selectedTradeoff ?? firstAdjustable);
            return <label key={index} className={`flex cursor-pointer gap-3 rounded-card border p-3 text-sm has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-visor-400 ${selected ? "border-ink ring-1 ring-inset ring-ink" : "border-line"}`}>
              <input type="radio" name="planner-tradeoff" className="sr-only" checked={selected} onChange={() => setSelectedTradeoff(index)} />
              <RadioDot on={selected} />
              <span className="min-w-0 space-y-1"><strong className="block">{scenario.label}</strong>
                {scenario.detail.map((line) => <span key={line} className="block text-xs leading-relaxed text-muted">{line}</span>)}
              </span>
            </label>;
          })}
          {selectedScenario && <Button disabled={solve.pending || !ready}
            onClick={() => { setShortfallOpen(false); setWhatIfGoals(selectedScenario.goals); }}>Tạo bản xem thử</Button>}
          <Button variant="ghost" onClick={() => setShortfallOpen(false)}>Giữ kế hoạch hiện tại</Button>
        </Sheet>}
        <ErrorNotice error={solve.error} />
        {preview && <section className="flex flex-col gap-3 rounded-card border-2 border-dashed border-visor-400 bg-white p-3">
          <Tag tone="warn" className="self-start">Bản xem thử · chưa lưu</Tag>
          <h2 className="font-semibold">Bản xem thử</h2>
          {trialCurrentPeriod && <Notice tone="info">
            Đây là dự phóng nếu duy trì mức có thể trích kỳ này ở các tháng sau. Kế hoạch dài hạn đang lưu vẫn giữ mức hiện tại.
          </Notice>}
          <PlanNumbers plan={preview.plan} />
          {!trialCurrentPeriod && <Button disabled={solve.pending} onClick={async () => {
            if ((await solve.submit(preview.input))?.status === "READY") {
              setWhatIfGoals(undefined);
              setBudget(undefined);
              state.reload();
              cash.reload();
            }
          }}>Lưu thay đổi</Button>}
          <Button variant="ghost" onClick={() => {
            setWhatIfGoals(undefined);
            setBudget(undefined);
            setSkip(undefined);
            setRisk(undefined);
            setTrialCurrentPeriod(false);
          }}>Bỏ bản xem thử</Button>
        </section>}
      </>}
      <Button href="/app/risk/result" variant="ghost">Xem kết quả khẩu vị rủi ro</Button>
      <Button href="/app/qa" variant="secondary"><Avatar size={24} /> Hỏi Piggy</Button>
    </PlannerScreen>
  );
}
