"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { SimulationChart } from "@/components/charts";
import { AiBanner, AiBubble, BottomBar, Mascot, UserBubble } from "@/components/piggy";
import { Button } from "@/components/ui/Button";
import { Card, Notice, PillTabs, Sheet, Tag } from "@/components/ui/primitives";
import { ApiError } from "@/core/api/client";
import {
  FUND_PARTNER_BADGE,
  isFundProduct,
  newIdentifier,
  plannerApi,
  productNames,
  type Goal,
  type PlanningResult,
  type Simulation,
  type SolveInput,
  type Tradeoff,
} from "@/core/api/planner";
import { pct, vnd } from "@/core/format";
import { useApi } from "@/core/useApi";
import { cn } from "@/lib/cn";
import { useQueryParam } from "@/lib/useQueryParam";
import {
  ErrorNotice,
  inputClass,
  MissingCashflow,
  PlannerScreen,
  PlannerTraceDetails,
  RequestStatus,
  readInteger,
  type SessionProps,
  usePlannerAction,
  Values,
} from "./shared";

const SAMPLE_GOALS: Omit<Goal, "goalId">[] = [
  { title: "Đi Nhật", targetAmountVnd: 50_000_000, horizonMonths: 18, existingSavingsVnd: 0, goalType: "TRAVEL" },
  { title: "Mua nhà", targetAmountVnd: 400_000_000, horizonMonths: 60, existingSavingsVnd: 0, goalType: "HOUSE" },
];
const ASSESSMENT_CONFIRMATION = "Xác nhận lưu đánh giá";
type WorkspaceTab = "chat" | "saved" | "preview";
type PlanEdit = { origin: "saved" | "sample"; input: SolveInput };
type PlanPreview = PlanEdit & { plan: Simulation };
const previewLabels = {
  saved: "Chỉnh kế hoạch đã lưu",
  sample: "Kế hoạch mẫu",
  chat: "Bản thử từ chat",
};

const RISK_PILLS = [
  { level: 1, label: "An toàn (1)" },
  { level: 2, label: "Thận trọng (2)" },
  { level: 3, label: "Cân bằng (3)" },
  { level: 4, label: "Tăng trưởng (4)" },
  { level: 5, label: "Tối đa (5)" },
] as const;

function AssistantMessage({ content }: { content: string }) {
  let message = content;
  let trace;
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
    // Plain text fallback
  }
  return (
    <>
      <p className="whitespace-pre-line text-sm leading-relaxed">{message}</p>
      <PlannerTraceDetails trace={trace} />
    </>
  );
}

function sourceLink(location: string) {
  return /^https?:\/\//i.test(location);
}

function applyTradeoffToGoals(option: Exclude<Tradeoff, { type: "CUT_LEAKS" }>, goals: Goal[]): Goal[] {
  if (option.type === "PRIORITIZE_GOAL") {
    return goals.map((goal) =>
      goal.goalType === "EMERGENCY"
        ? goal
        : { ...goal, priority: goal.goalId === option.goalId ? "HIGH" : "LOW" },
    );
  }
  const changes = option.type === "ADJUST_GOALS" ? option.adjustments : [option];
  return goals.map((goal) => {
    const change = changes.find((item) => item.goalId === goal.goalId);
    if (!change) return goal;
    return change.type === "EXTEND_HORIZON"
      ? { ...goal, horizonMonths: change.newHorizonMonths }
      : { ...goal, targetAmountVnd: change.newTargetVnd };
  });
}

function goalsFromPlan(plan: Simulation, activeGoals: Goal[]): Goal[] {
  const byId = new Map(activeGoals.map((g) => [g.goalId, g]));
  return (plan.goalProjections ?? []).map((gp) => {
    const existing = byId.get(gp.goalId);
    return {
      goalId: gp.goalId,
      title: gp.title,
      targetAmountVnd: gp.targetAmountVnd,
      horizonMonths: gp.horizonMonths,
      existingSavingsVnd: existing?.existingSavingsVnd ?? 0,
      priority: existing?.priority ?? "MEDIUM",
      goalType: existing?.goalType ?? "GENERAL",
    };
  });
}

export function PlanningWorkspace({ sessionId, initialTab = "chat" }: SessionProps & { initialTab?: WorkspaceTab }) {
  const api = plannerApi(sessionId);
  const router = useRouter();
  const state = useApi(() => api.state(true), [sessionId]);
  const cash = useApi(api.cashflow, [sessionId]);
  const chat = useApi(api.chat, [sessionId]);
  const topic = useQueryParam("topic");

  const [mobileTab, setMobileTab] = useState<WorkspaceTab>(initialTab);
  const [chosenRisk, setChosenRisk] = useState<number>();
  const riskLevel = chosenRisk ?? 3;
  const [entry, setEntry] = useState<string>();
  const text = entry ?? (topic ? `Mình muốn lập mục tiêu ${topic}. Piggy giúp mình ước tính nhé.` : "");
  const [chatResult, setChatResult] = useState<PlanningResult>();
  const [structuredPreviews, setStructuredPreviews] = useState<Partial<Record<PlanEdit["origin"], PlanPreview>>>({});
  const [previewSource, setPreviewSource] = useState<keyof typeof previewLabels>("chat");
  const [editor, setEditor] = useState<PlanEdit>();
  const [selectedMonth, setSelectedMonth] = useState<number>();
  const [planUpdatedFlag, setPlanUpdatedFlag] = useState(false);
  const [aboutOpen, setAboutOpen] = useState(false);

  const transcriptRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const active = state.data?.activePlan;
  const pending =
    chatResult?.status === "NEEDS_CLARIFICATION"
      ? chatResult
      : chatResult
        ? null
        : chat.data?.clarification ?? null;

  const sendChat = usePlannerAction(
    (message: string, opts?: { clarificationId?: string; save?: boolean; reviewedPreviewId?: string }) =>
      api.generate(
        {
          rawText: message,
          riskLevel,
          riskLevelExplicit: chosenRisk !== undefined,
          clarificationId: opts?.clarificationId,
          preview: !(opts?.save ?? false),
          reviewedPreviewId: opts?.reviewedPreviewId,
        },
        opts?.save ?? false,
      ),
  );

  const solveAction = usePlannerAction((input: SolveInput, preview: boolean) => api.solve(input, preview));
  const prepareEdit = usePlannerAction((edit: PlanEdit, fields: FormData) => {
    const goals = edit.input.goals.map((goal) => {
      const title = String(fields.get(`title-${goal.goalId}`)).trim();
      if (!title) throw new Error("Hãy đặt tên cho từng mục tiêu.");
      return {
        ...goal,
        title,
        targetAmountVnd: readInteger(String(fields.get(`amount-${goal.goalId}`)), `Số tiền cần có · ${title}`, 1),
        horizonMonths: readInteger(String(fields.get(`months-${goal.goalId}`)), `Kỳ hạn · ${title}`, 1),
        existingSavingsVnd: readInteger(String(fields.get(`savings-${goal.goalId}`)), `Vốn sẵn có · ${title}`),
      };
    });
    const input = { ...edit.input, goals, riskLevel: Number(fields.get("risk")) };
    return api.solve(input, true).then((response) => ({ input, response }));
  });

  useEffect(() => {
    const el = transcriptRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [chat.data, chatResult, sendChat.error]);

  async function submitMessage(
    message: string,
    opts?: { clarify?: boolean; save?: boolean; reviewedPreviewId?: string },
  ) {
    const trimmed = message.trim();
    if (!trimmed || sendChat.pending) return;
    const confirmation = opts?.clarify !== false && pending?.quickOptions.includes(ASSESSMENT_CONFIRMATION)
      && trimmed.toLocaleLowerCase("vi") === ASSESSMENT_CONFIRMATION.toLocaleLowerCase("vi");
    const response = await sendChat.submit(trimmed, {
      clarificationId: opts?.clarify !== false ? pending?.clarificationId : undefined,
      save: opts?.save ?? Boolean(confirmation),
      reviewedPreviewId: opts?.reviewedPreviewId,
    });
    if (!response) return;
    if ((entry ?? text) === message) setEntry("");
    setChatResult(response);
    if (response.status === "PREVIEW") {
      setPreviewSource("chat");
      setPlanUpdatedFlag(true);
    }
    await Promise.all([chat.reload(), state.reload()]);
  }

  const chatPreview = chatResult?.status === "PREVIEW" ? chatResult : undefined;
  const previewSources = (["saved", "sample", "chat"] as const).filter((source) =>
    source === "chat" ? Boolean(chatPreview) : Boolean(structuredPreviews[source]),
  );
  const visibleSource = previewSources.includes(previewSource) ? previewSource : previewSources[0];
  const localPreview = visibleSource && visibleSource !== "chat" ? structuredPreviews[visibleSource] : undefined;
  const previewPlan = localPreview?.plan ?? chatPreview;
  const isPreviewMode = mobileTab === "preview";
  const displayPlan = isPreviewMode ? previewPlan : active?.simulation;
  const displayGoals = isPreviewMode
    ? localPreview?.input.goals ?? (chatPreview ? goalsFromPlan(chatPreview, active?.goals ?? []) : [])
    : active?.goals ?? [];
  const effectiveReviewedId = localPreview ? undefined : chatPreview?.previewId;
  const activePlanId = active?.planId ?? null;
  const staleLocalPreview = Boolean(localPreview && localPreview.input.expectedActivePlanId !== activePlanId);
  const previewTitle = localPreview?.origin === "saved" ? "Bản thử chỉnh kế hoạch đã lưu"
    : localPreview?.origin === "sample" ? "Kế hoạch mẫu · chưa lưu" : "Bản xem thử từ chat";

  function savedPlanEdit(): PlanEdit | undefined {
    if (!active) return;
    return {
      origin: "saved",
      input: {
        goals: active.goals,
        riskLevel: active.requestedRiskLevel ?? active.simulation.effectiveRiskLevel,
        monthlyBudgetOverrideVnd: active.simulation.monthlyBudgetOverrideVnd ?? undefined,
        skipEmergencyFund: active.simulation.skipEmergencyFund ?? false,
        expectedActivePlanId: active.planId,
      },
    };
  }

  function openSample() {
    const sample = structuredPreviews.sample;
    setEditor(sample?.input.expectedActivePlanId === activePlanId ? sample : {
      origin: "sample",
      input: {
        goals: SAMPLE_GOALS.map((goal) => ({ ...goal, goalId: newIdentifier() })),
        riskLevel,
        skipEmergencyFund: false,
        expectedActivePlanId: activePlanId,
      },
    });
  }

  function showStructuredPreview(edit: PlanPreview) {
    setStructuredPreviews((current) => ({ ...current, [edit.origin]: edit }));
    setPreviewSource(edit.origin);
    setMobileTab("preview");
    setPlanUpdatedFlag(false);
  }

  async function handleApplyTradeoff(option: Tradeoff) {
    if (option.type === "CUT_LEAKS") {
      setMobileTab("chat");
      await submitMessage(
        `Nếu mỗi tháng mình cắt bớt ${option.cutVnd} VND tiền chi linh hoạt thì sao?`,
        { clarify: false },
      );
      return;
    }
    const edit = isPreviewMode ? localPreview : savedPlanEdit();
    if (!edit || edit.input.expectedActivePlanId !== activePlanId) return;
    const input = { ...edit.input, goals: applyTradeoffToGoals(option, edit.input.goals) };
    const res = await solveAction.submit(input, true);
    if (res?.status === "PREVIEW") {
      showStructuredPreview({ origin: edit.origin, input, plan: res });
    }
  }

  async function savePreview() {
    if (staleLocalPreview) return;
    let saved;
    if (effectiveReviewedId) {
      saved = await sendChat.submit("Lưu kế hoạch này", {
        save: true,
        reviewedPreviewId: effectiveReviewedId,
      });
    } else if (localPreview) {
      saved = await solveAction.submit(localPreview.input, false);
    }
    if (saved?.status === "READY") {
      if (localPreview) {
        setStructuredPreviews((current) => ({ ...current, [localPreview.origin]: undefined }));
      }
      state.reload();
      chat.reload();
      setChatResult(saved);
      setMobileTab("saved");
    }
  }

  const missingCashflow = cash.error instanceof ApiError && [404, 409].includes(cash.error.status);
  const lastPoint = displayPlan?.projectionSeries.at(-1);
  const selectedPoint =
    displayPlan?.projectionSeries.find((pt) => pt.month === selectedMonth) ?? lastPoint;

  return (
    <PlannerScreen
      title="Bước 3 · Không gian Lập kế hoạch Đa mục tiêu"
      subtitle={
        cash.data
          ? `Tiền nhàn rỗi: ${vnd(cash.data.safeSurplusVnd)}/tháng · Mức biến động ${riskLevel}/5`
          : undefined
      }
      back="/app/cash-flow"
    >
      {missingCashflow ? (
        <MissingCashflow />
      ) : (
        <RequestStatus loading={cash.loading && !cash.data} error={cash.error} retry={cash.reload} />
      )}

      {cash.data && !cash.error && (
        <>
          <RequestStatus loading={state.loading && !state.data} error={state.error} retry={state.reload} />
          <PillTabs
            label="Không gian lập kế hoạch"
            value={mobileTab}
            onChange={(v) => {
              setMobileTab(v);
              if (v === "preview") setPlanUpdatedFlag(false);
            }}
            tabs={[
              { value: "chat", label: "Trò chuyện" },
              { value: "saved", label: "Đã lưu" },
              { value: "preview", label: planUpdatedFlag ? "Bản thử · Mới" : "Bản xem thử" },
            ]}
          />

          <div className="flex flex-col gap-4">
            {/* CHAT WITH PIGGY AI */}
            <section
              aria-label="Trò chuyện với Piggy AI"
              className={cn(
                "flex h-[580px] flex-col overflow-hidden rounded-card border border-line bg-white shadow-xs",
                mobileTab !== "chat" && "hidden",
              )}
            >
              <div className="border-b border-line bg-pink-25 px-3.5 py-2.5 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="size-2 rounded-full bg-success-500" />
                    <strong className="text-sm">Piggy AI Copilot</strong>
                  </div>
                  {active && (
                    <Tag tone="success">
                      Đang lưu v{active.version} · {vnd(active.simulation.plannedMonthlyVnd)}/tháng
                    </Tag>
                  )}
                </div>
                <div className="flex flex-wrap gap-1" role="group" aria-label="Mức rủi ro cho yêu cầu chat tiếp theo">
                  {RISK_PILLS.map((pill) => (
                    <button
                      key={pill.level}
                      type="button"
                      disabled={solveAction.pending || sendChat.pending}
                      onClick={() => setChosenRisk(pill.level)}
                      aria-pressed={chosenRisk === pill.level}
                      className={cn(
                        "rounded-full px-2.5 py-1 text-[11px] font-semibold transition-colors",
                        chosenRisk === pill.level
                          ? "bg-ink text-white"
                          : "border border-line bg-white text-muted hover:text-ink",
                      )}
                    >
                      {pill.label}
                    </button>
                  ))}
                </div>
              </div>

              <div ref={transcriptRef} className="min-h-0 flex-1 space-y-3 overflow-y-auto bg-canvas/60 p-3.5">
                <AiBanner onLearnMore={() => setAboutOpen(true)} />

                {(!chat.data || chat.data.messages.length === 0) && (
                  <AiBubble>
                    <div className="space-y-2 text-sm">
                      <p>
                        Kể cho Piggy nghe 2–3 mục tiêu tài chính của bạn bằng tiếng Việt tự nhiên nhé (ví dụ số tiền và thời hạn).
                      </p>
                      <button
                        type="button"
                        disabled={sendChat.pending || !state.data}
                        onClick={() => { setMobileTab("preview"); openSample(); }}
                        className="w-full rounded-field border border-pink-200 bg-pink-25 px-3 py-2 text-left text-xs font-semibold text-pink-800 hover:bg-pink-50"
                      >
                        Mở kế hoạch mẫu đi Nhật và mua nhà
                      </button>
                    </div>
                  </AiBubble>
                )}

                {chat.data?.messages.map((message, idx) =>
                  message.role === "USER" ? (
                    <UserBubble key={idx}>{message.content}</UserBubble>
                  ) : (
                    <AiBubble key={idx}>
                      <AssistantMessage content={message.content} />
                    </AiBubble>
                  ),
                )}

                {pending?.budgetRange && (
                  <Card className="border border-line">
                    <h3 className="text-sm font-semibold">Khoảng ngân sách tham khảo</h3>
                    {[pending.budgetRange.low, pending.budgetRange.high].map((quote) => (
                      <div key={quote.amountVnd} className="mt-2 text-xs">
                        <strong>{vnd(quote.amountVnd)}</strong> · {quote.description}
                        <p className="text-muted">
                          {sourceLink(quote.source.location) ? (
                            <a className="text-pink-700 underline" href={quote.source.location} target="_blank" rel="noreferrer">
                              {quote.source.title}
                            </a>
                          ) : (
                            quote.source.title
                          )}{" "}
                          · {quote.source.checkedOn}
                        </p>
                      </div>
                    ))}
                  </Card>
                )}

                {pending && (
                  <div className="flex flex-wrap gap-1.5" aria-label="Trả lời nhanh">
                    {pending.quickOptions.map((option) => (
                      <Button
                        key={option}
                        variant="secondary"
                        size="sm"
                        fullWidth={false}
                        className="border-pink-200 px-3"
                        disabled={sendChat.pending}
                        onClick={() => {
                          if (/^(?:khác$|nhập\s)/i.test(option.trim())) inputRef.current?.focus();
                          else void submitMessage(option);
                        }}
                      >
                        {option}
                      </Button>
                    ))}
                  </div>
                )}

                {chatResult?.status === "PRODUCT_QA" && (
                  <Card className="border border-line text-xs">
                    <strong className="block">Nguồn tham khảo chính thức</strong>
                    {chatResult.sources.map((src) => (
                      <p key={src.location} className="mt-1">
                        {sourceLink(src.location) ? (
                          <a className="text-pink-700 underline" href={src.location} target="_blank" rel="noreferrer">
                            {src.title}
                          </a>
                        ) : (
                          src.title
                        )}{" "}
                        · {src.checkedOn}
                      </p>
                    ))}
                  </Card>
                )}

                {sendChat.pending && (
                  <div role="status" className="flex items-center gap-2 text-xs text-muted">
                    <Mascot expression="thinking" size={34} /> Piggy đang phân tích mục tiêu &amp; gọi Solver…
                  </div>
                )}
                <ErrorNotice error={sendChat.error ?? solveAction.error} />
              </div>

              <div className="border-t border-line bg-white p-3">
                {previewPlan && (
                  <button
                    type="button"
                    onClick={() => {
                      setMobileTab("preview");
                      setPlanUpdatedFlag(false);
                    }}
                    className="mb-2 flex w-full items-center justify-between rounded-xl border border-pink-200 bg-pink-25 px-3 py-1.5 text-xs font-semibold text-pink-800 hover:bg-pink-50"
                  >
                    <span>
                      Mở bản xem thử ({vnd(previewPlan.plannedMonthlyVnd)}/tháng)
                    </span>
                    <span>→</span>
                  </button>
                )}
                <form
                  className="flex items-center gap-2"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void submitMessage(text);
                  }}
                >
                  <textarea
                    ref={inputRef}
                    aria-label="Nhắn cho Piggy AI"
                    value={text}
                    onChange={(event) => setEntry(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                        event.preventDefault();
                        void submitMessage(text);
                      }
                    }}
                    rows={1}
                    placeholder="Nhập mục tiêu hoặc tên bản muốn tiếp tục…"
                    className="h-11 min-w-0 flex-1 resize-none rounded-full bg-visor-50 px-4 py-2.5 text-sm outline-none focus:ring-2 focus:ring-visor-400"
                  />
                  <Button
                    type="submit"
                    size="sm"
                    fullWidth={false}
                    className="px-4"
                    disabled={sendChat.pending || !text.trim()}
                  >
                    Gửi
                  </Button>
                </form>
              </div>
            </section>

            {/* LIVE VISUAL MULTI-GOAL PLAN */}
            <section
              aria-label={isPreviewMode ? "Bản xem thử" : "Kế hoạch đã lưu"}
              className={cn(
                "flex flex-col gap-3.5",
                mobileTab === "chat" && "hidden",
              )}
            >
              {mobileTab === "saved" && active && (
                <Button variant="secondary" disabled={solveAction.pending || sendChat.pending}
                  onClick={() => {
                    const previousEdit = structuredPreviews.saved;
                    setEditor(previousEdit?.input.expectedActivePlanId === activePlanId ? previousEdit : savedPlanEdit());
                  }}>
                  Sửa kế hoạch đã lưu
                </Button>
              )}
              {isPreviewMode && (
                <Button variant="secondary" disabled={!state.data || solveAction.pending || sendChat.pending} onClick={openSample}>
                  {structuredPreviews.sample ? "Sửa kế hoạch mẫu" : "Mở kế hoạch mẫu"}
                </Button>
              )}
              {isPreviewMode && previewSources.length > 1 && (
                <PillTabs label="Chọn bản xem thử" value={visibleSource} onChange={setPreviewSource}
                  tabs={previewSources.map((source) => ({ value: source, label: previewLabels[source] }))} />
              )}
              {!displayPlan ? (
                <Card className="flex flex-col items-center gap-3 py-10 text-center">
                  <Mascot expression="thinking" size={84} />
                  <h2 className="text-base font-semibold">{isPreviewMode ? "Chưa có bản xem thử" : "Chưa có kế hoạch đã lưu"}</h2>
                  <p className="max-w-sm text-xs leading-relaxed text-muted">
                    {isPreviewMode ? "Thử bằng kế hoạch mẫu hoặc nhập mục tiêu trong chat."
                      : "Lập một bản xem thử, rồi kiểm tra mục tiêu và lưu khi bạn sẵn sàng."}
                  </p>
                  <Button
                    type="button"
                    size="sm"
                    fullWidth={false}
                    className="px-5"
                    disabled={sendChat.pending}
                    onClick={() => setMobileTab(isPreviewMode ? "chat" : "preview")}
                  >
                    {isPreviewMode ? "Nhập mục tiêu trong chat" : "Mở bản xem thử"}
                  </Button>
                </Card>
              ) : (
                <>
                  <Card className="space-y-3 border border-line">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <h2 className="text-base font-semibold">
                          {isPreviewMode ? previewTitle : "Kế hoạch đã lưu"} ({displayGoals.length} mục tiêu)
                        </h2>
                        <p className="text-xs text-muted">
                          Mức biến động áp dụng: {displayPlan.effectiveRiskLevel}/5
                          {displayPlan.riskCapReason === "EMERGENCY_FUND_INSUFFICIENT" &&
                            " · Đang ưu tiên an toàn vì quỹ khẩn cấp chưa đầy"}
                        </p>
                      </div>
                      <Tag tone={isPreviewMode ? "warn" : "success"}>
                        {isPreviewMode ? "Mô phỏng" : `Phiên bản v${active?.version} · đã lưu`}
                      </Tag>
                    </div>

                    <div className="grid grid-cols-3 gap-1.5 text-xs">
                      <div className="min-w-0 rounded-field bg-canvas p-2">
                        <span className="block text-[11px] text-muted">Cần góp</span>
                        <strong className="tnum block whitespace-nowrap text-[12px]">{vnd(displayPlan.totalMonthlyRequiredVnd)}</strong>
                      </div>
                      <div className="min-w-0 rounded-field bg-pink-25 p-2">
                        <span className="block text-[11px] text-muted">Dự kiến góp</span>
                        <strong className="tnum block whitespace-nowrap text-[12px] text-pink-800">{vnd(displayPlan.plannedMonthlyVnd)}</strong>
                      </div>
                      <div className="min-w-0 rounded-field bg-canvas p-2">
                        <span className="block text-[11px] text-muted">Ngân sách</span>
                        <strong className="tnum block whitespace-nowrap text-[12px]">{vnd(displayPlan.budgetVnd)}</strong>
                      </div>
                    </div>

                    {displayPlan.budgetVnd > displayPlan.plannedMonthlyVnd && (
                      <p className="rounded-field bg-visor-50 px-3 py-2 text-xs leading-relaxed text-ink">
                        Tiền nhàn rỗi chưa phân bổ:{" "}
                        <strong className="tnum">
                          {vnd(displayPlan.budgetVnd - displayPlan.plannedMonthlyVnd)}/tháng
                        </strong>{" "}
                        (giữ ở Túi Thần Tài làm đệm thanh khoản hoặc nhắn Piggy tăng tốc mục tiêu).
                      </p>
                    )}

                    {isPreviewMode && !localPreview && displayPlan.feasibility.status === "OVER_BUDGET" &&
                      cash.data.emergencyFund.currentVnd > cash.data.emergencyFund.targetVnd && (
                        <div className="rounded-field border border-visor-200 bg-visor-50/70 p-3 text-xs leading-relaxed text-ink space-y-2">
                          <p>
                            Bạn đang có{" "}
                            <strong className="tnum">
                              {vnd(cash.data.emergencyFund.currentVnd - cash.data.emergencyFund.targetVnd)}
                            </strong>{" "}
                            vượt mức Quỹ khẩn cấp tối thiểu (tổng {vnd(cash.data.emergencyFund.currentVnd)}). Nếu muốn, bạn có thể trích một phần làm vốn ban đầu để giảm áp lực góp hàng tháng.
                          </p>
                          <Button
                            type="button"
                            size="sm"
                            variant="secondary"
                            fullWidth={false}
                            className="px-3.5"
                            disabled={sendChat.pending}
                            onClick={() => {
                              const extraEf = cash.data!.emergencyFund.currentVnd - cash.data!.emergencyFund.targetVnd;
                              setMobileTab("chat");
                              void submitMessage(
                                `Mình muốn trích thêm ${extraEf} VND từ phần quỹ khẩn cấp vượt mức làm vốn ban đầu cho mục tiêu ngắn hạn, nhờ Piggy tính lại giúp mình.`,
                                { clarify: false },
                              );
                            }}
                          >
                            Dùng thử phần dư Quỹ khẩn cấp làm vốn ban đầu
                          </Button>
                        </div>
                      )}

                    {displayPlan.feasibility.status === "OVER_BUDGET" && (
                      <Notice tone="warn">
                        <strong>Vượt khả năng hiện tại {vnd(displayPlan.feasibility.gapVnd)}/tháng.</strong> Hãy xem 3 phương án đàm phán bên dưới để chọn hướng điều chỉnh phù hợp.
                      </Notice>
                    )}
                    {displayPlan.feasibility.status === "NO_SURPLUS" && (
                      <Notice tone="danger">
                        Khoản dư an toàn hiện là 0 ₫. Hãy kiểm tra lại chi biến đổi ở Bước 2 hoặc đặt mức cắt giảm trước khi phân bổ.
                      </Notice>
                    )}
                  </Card>

                  {/* 3-OPTION TRADEOFF CARDS */}
                  {displayPlan.feasibility.status === "OVER_BUDGET" &&
                    (displayPlan.tradeoffExplanations?.length ?? 0) > 0 && (
                      <Card className="space-y-3 border-2 border-pink-200">
                        <div className="flex items-center justify-between gap-2">
                          <h3 className="text-sm font-semibold">3 Phương án Đàm phán Đánh đổi</h3>
                          <Tag tone="pink">Chọn 1 chạm</Tag>
                        </div>
                        <div className="space-y-2.5">
                          {displayPlan.tradeoffExplanations?.map((item, idx) => {
                            const option = displayPlan.feasibility.options[item.optionIndex];
                            return (
                              <div key={`${item.optionIndex}-${item.optionType}`} className="rounded-field border border-line bg-canvas p-3 space-y-2">
                                <div className="flex items-start justify-between gap-2">
                                  <div>
                                    <span className="text-xs font-bold text-visor-700">Phương án {idx + 1}</span>
                                    <h4 className="text-sm font-semibold">{item.title}</h4>
                                  </div>
                                  {option && (option.type === "CUT_LEAKS" ? isPreviewMode && !localPreview : !isPreviewMode || localPreview) && (
                                    <Button
                                      type="button"
                                      size="sm"
                                      fullWidth={false}
                                      variant="secondary"
                                      disabled={solveAction.pending || sendChat.pending}
                                      onClick={() => void handleApplyTradeoff(option)}
                                    >
                                      Áp dụng thử
                                    </Button>
                                  )}
                                </div>
                                <p className="text-xs leading-relaxed text-ink">{item.summary}</p>
                                <div className="grid gap-2 text-xs sm:grid-cols-2">
                                  <div className="rounded-lg bg-success-50 p-2 text-success-700">
                                    <strong className="block">Ưu điểm</strong>
                                    <ul className="mt-1 list-disc space-y-0.5 pl-4">
                                      {item.pros.map((pro) => <li key={pro}>{pro}</li>)}
                                    </ul>
                                  </div>
                                  <div className="rounded-lg bg-warn-50 p-2 text-warn-900">
                                    <strong className="block">Nhược điểm</strong>
                                    <ul className="mt-1 list-disc space-y-0.5 pl-4">
                                      {item.cons.map((con) => <li key={con}>{con}</li>)}
                                    </ul>
                                  </div>
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      </Card>
                    )}

                  {/* GOAL x BUCKET ALLOCATION MATRIX */}
                  {(displayPlan.goalAllocations?.length ?? 0) > 0 && (
                    <Card className="space-y-3">
                      <h3 className="text-sm font-semibold">Phân bổ từng Mục tiêu × Nhóm sản phẩm</h3>
                      <div className="space-y-2.5">
                        {displayPlan.goalAllocations?.map((ga) => (
                          <div key={ga.goalId} className="rounded-field border border-line bg-canvas p-3 space-y-2">
                            <div className="flex flex-wrap items-baseline justify-between gap-2">
                              <strong className="text-sm">{ga.title}</strong>
                              <span className="tnum text-sm font-semibold">
                                {vnd(ga.plannedMonthlyVnd)}/tháng
                                <span className="ml-1.5 text-xs font-normal text-muted">
                                  (cần {vnd(ga.requiredMonthlyVnd)})
                                </span>
                              </span>
                            </div>
                            <div className="flex flex-wrap gap-1.5">
                              {ga.buckets.map((bucket) => (
                                <span
                                  key={bucket.productId}
                                  className={cn(
                                    "inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-semibold",
                                    isFundProduct(bucket.productId)
                                      ? "bg-visor-50 text-visor-700"
                                      : "bg-white text-ink border border-line",
                                  )}
                                >
                                  <span>{productNames[bucket.productId] ?? bucket.productName}</span>
                                  <strong className="tnum">{vnd(bucket.monthlyVnd)}</strong>
                                </span>
                              ))}
                            </div>
                            {ga.expectedCompletionMonth != null && (
                              <p className="text-[11px] text-muted">
                                Dự kiến hoàn thành vào tháng thứ {ga.expectedCompletionMonth}.
                              </p>
                            )}
                          </div>
                        ))}
                      </div>
                    </Card>
                  )}

                  {/* 6 GENERIC PRODUCT GROUPS SUMMARY + LEGAL NOTICE */}
                  {displayPlan.allocationsByProduct.length > 0 && (
                    <Card className="space-y-2.5">
                      <h3 className="text-sm font-semibold">Tổng phân bổ theo 6 nhóm sản phẩm mô phỏng</h3>
                      <ul className="divide-y divide-line text-sm">
                        {displayPlan.allocationsByProduct.map((item) => (
                          <li key={item.productId} className="flex flex-wrap items-center justify-between gap-2 py-2">
                            <div className="min-w-0">
                              <span className="block font-medium">{productNames[item.productId] ?? item.name}</span>
                              {isFundProduct(item.productId) && (
                                <span className="text-[11px] text-visor-700">{FUND_PARTNER_BADGE}</span>
                              )}
                            </div>
                            <span className="tnum shrink-0 font-semibold">
                              {vnd(item.monthlyVnd)} · {pct(item.ratio)}
                            </span>
                          </li>
                        ))}
                      </ul>
                      <p className="text-[11px] leading-relaxed text-muted">
                        Các nhóm chứng chỉ quỹ chỉ phục vụ mô phỏng kế hoạch; khi đầu tư thật, hệ thống chuyển luồng sang đối tác được UBCKNN cấp phép để bạn tự xem bản cáo bạch và đặt lệnh.
                      </p>
                    </Card>
                  )}

                  {/* PROJECTION CHART */}
                  {selectedPoint && (
                    <Card className="space-y-2.5">
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="text-sm font-semibold">Phóng chiếu Gốc &amp; Lãi giả định</h3>
                        <select
                          aria-label="Chọn tháng dự phóng"
                          value={selectedPoint.month}
                          onChange={(e) => setSelectedMonth(Number(e.target.value))}
                          className="rounded-lg border border-line bg-white px-2 py-1 text-xs font-semibold"
                        >
                          {displayPlan.projectionSeries.map((pt) => (
                            <option key={pt.month} value={pt.month}>
                              {pt.month === 0 ? "Ban đầu" : `Tháng ${pt.month}`}
                            </option>
                          ))}
                        </select>
                      </div>
                      <SimulationChart points={displayPlan.projectionSeries} selectedMonth={selectedPoint.month} />
                      <Values
                        rows={[
                          ["Tổng gốc dự kiến", vnd(selectedPoint.principalVnd)],
                          ["Giá trị kỳ vọng (giả định)", vnd(selectedPoint.expectedVnd)],
                          ["Kịch bản bất lợi (giả định)", vnd(selectedPoint.pessimisticVnd)],
                        ]}
                      />
                    </Card>
                  )}

                  <BottomBar tone="canvas" sticky={false} className="px-0 pt-2 pb-4">
                    <ErrorNotice error={sendChat.error ?? solveAction.error} />
                    {isPreviewMode && staleLocalPreview && (
                      <Notice tone="warn">Kế hoạch đang dùng đã thay đổi. Hãy mở biểu mẫu và tính lại trước khi lưu.</Notice>
                    )}
                    {isPreviewMode && localPreview?.origin === "sample" && active && (
                      <Notice tone="info">Lưu bản mẫu sẽ thay thế kế hoạch v{active.version} đang dùng.</Notice>
                    )}
                    <Button
                      type="button"
                      disabled={
                        solveAction.pending ||
                        sendChat.pending ||
                        (isPreviewMode ? staleLocalPreview || (!effectiveReviewedId && !localPreview) : displayPlan.plannedMonthlyVnd === 0)
                      }
                      onClick={() => isPreviewMode ? void savePreview() : router.push("/app/debit")}
                    >
                      {solveAction.pending || sendChat.pending
                        ? "Đang lưu kế hoạch…"
                        : isPreviewMode
                          ? localPreview?.origin === "saved" ? "Lưu thay đổi vào kế hoạch"
                            : localPreview?.origin === "sample" ? "Dùng bản mẫu làm kế hoạch" : "Lưu bản xem thử"
                          : "Mô phỏng góp kỳ đầu"}
                    </Button>
                  </BottomBar>
                </>
              )}
            </section>
          </div>
        </>
      )}

      {editor && (
        <Sheet open onClose={() => setEditor(undefined)}
          label={editor.origin === "saved" ? "Sửa kế hoạch đã lưu" : "Sửa kế hoạch mẫu"}>
          <form className="space-y-3" onSubmit={async (event) => {
            event.preventDefault();
            const result = await prepareEdit.submit(editor, new FormData(event.currentTarget));
            if (result?.response.status !== "PREVIEW") return;
            showStructuredPreview({ origin: editor.origin, input: result.input, plan: result.response });
            setEditor(undefined);
          }}>
            <h2 className="font-semibold">{editor.origin === "saved" ? "Sửa kế hoạch đã lưu" : "Sửa kế hoạch mẫu"}</h2>
            <fieldset disabled={prepareEdit.pending} className="space-y-3">
              {editor.input.goals.map((goal) => (
                <fieldset key={goal.goalId} className="grid grid-cols-2 gap-2 rounded-field border border-line p-3">
                  <legend className="px-1 text-sm font-semibold">{goal.title}</legend>
                  <label className="col-span-2 text-xs">Tên mục tiêu
                    <input className={inputClass} name={`title-${goal.goalId}`} defaultValue={goal.title} maxLength={100} required />
                  </label>
                  <label className="col-span-2 text-xs">Số tiền cần có (₫)
                    <input className={inputClass} name={`amount-${goal.goalId}`} defaultValue={goal.targetAmountVnd} inputMode="numeric" required />
                  </label>
                  <label className="text-xs">Kỳ hạn (tháng)
                    <input className={inputClass} name={`months-${goal.goalId}`} defaultValue={goal.horizonMonths} inputMode="numeric" required />
                  </label>
                  <label className="text-xs">Vốn sẵn có (₫)
                    <input className={inputClass} name={`savings-${goal.goalId}`} defaultValue={goal.existingSavingsVnd} inputMode="numeric" required />
                  </label>
                </fieldset>
              ))}
              <label className="block text-xs">Mức rủi ro yêu cầu
                <select className={inputClass} name="risk" defaultValue={editor.input.riskLevel}>
                  {RISK_PILLS.map((pill) => <option key={pill.level} value={pill.level}>{pill.label}</option>)}
                </select>
              </label>
            </fieldset>
            {editor.input.expectedActivePlanId !== activePlanId && (
              <Notice tone="warn">Kế hoạch đang dùng đã thay đổi. Đóng biểu mẫu rồi mở lại để cập nhật.</Notice>
            )}
            <ErrorNotice error={prepareEdit.error} />
            <Button type="submit" disabled={prepareEdit.pending || editor.input.expectedActivePlanId !== activePlanId}>
              {prepareEdit.pending ? "Đang tính…" : "Tính bản xem thử"}
            </Button>
          </form>
        </Sheet>
      )}

      <Sheet open={aboutOpen} onClose={() => setAboutOpen(false)} label="Cách Piggy tính toán & ranh giới pháp lý">
        <div className="space-y-3 text-xs leading-relaxed text-ink">
          <div>
            <h2 className="text-base font-semibold">Cách Piggy tính toán &amp; ranh giới pháp lý</h2>
            <p className="mt-1 text-muted">
              Mọi số liệu phân bổ đều do bộ Solver Python tối ưu theo tiền nhàn rỗi, thời hạn và mức biến động bạn chọn.
            </p>
          </div>
          <Notice tone="info">
            Piggy chỉ mô phỏng tỷ trọng trên 6 nhóm tài sản tổng quát (Túi Thần Tài, Tiết kiệm 1–3 tháng, Tiết kiệm 6–12 tháng, Nhóm quỹ trái phiếu, Nhóm quỹ cân bằng, Nhóm quỹ cổ phiếu). Hệ thống không tư vấn mua, bán hoặc nắm giữ mã cổ phiếu hay chứng chỉ quỹ cụ thể.
          </Notice>
          <p className="text-muted">
            Khi chuyển sang giao dịch thật với các nhóm chứng chỉ quỹ, luồng thực thi được chuyển sang đối tác được UBCKNN cấp phép để bạn tự đọc bản cáo bạch và xác nhận lệnh.
          </p>
          <Button type="button" variant="secondary" onClick={() => setAboutOpen(false)}>
            Đã hiểu, quay lại lập kế hoạch
          </Button>
        </div>
      </Sheet>
    </PlannerScreen>
  );
}
