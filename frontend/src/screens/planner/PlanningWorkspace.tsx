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
  plannerApi,
  productNames,
  type Goal,
  type PlanningResult,
  type Simulation,
  type Tradeoff,
} from "@/core/api/planner";
import { pct, vnd } from "@/core/format";
import { useApi } from "@/core/useApi";
import { cn } from "@/lib/cn";
import { useQueryParam } from "@/lib/useQueryParam";
import {
  ErrorNotice,
  MissingCashflow,
  PlannerScreen,
  PlannerTraceDetails,
  RequestStatus,
  type SessionProps,
  usePlannerAction,
  Values,
} from "./shared";

const HERO_PROMPT =
  "Mình muốn có 50 triệu đi Nhật vào cuối năm sau và tích lũy 400 triệu trong 5 năm để mua nhà.";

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

export function PlanningWorkspace({ sessionId }: SessionProps) {
  const api = plannerApi(sessionId);
  const router = useRouter();
  const state = useApi(() => api.state(true), [sessionId]);
  const cash = useApi(api.cashflow, [sessionId]);
  const chat = useApi(api.chat, [sessionId]);
  const topic = useQueryParam("topic");

  const [mobileTab, setMobileTab] = useState<"chat" | "plan">("chat");
  const [riskLevel, setRiskLevel] = useState<number>(3);
  const [entry, setEntry] = useState<string>();
  const text = entry ?? (topic ? `Mình muốn lập mục tiêu ${topic}. Piggy giúp mình ước tính nhé.` : "");
  const [chatResult, setChatResult] = useState<PlanningResult>();
  const [localPreview, setLocalPreview] = useState<{ goals: Goal[]; plan: Simulation }>();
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
          clarificationId: opts?.clarificationId,
          preview: !(opts?.save ?? false),
          reviewedPreviewId: opts?.reviewedPreviewId,
        },
        opts?.save ?? false,
      ),
  );

  const solveAction = usePlannerAction(async (goals: Goal[], preview: boolean, risk: number = riskLevel) => {
    const res = await api.solve(
      {
        goals,
        riskLevel: risk,
        skipEmergencyFund: false,
        expectedActivePlanId: active?.planId ?? null,
      },
      preview,
    );
    return res;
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
    const response = await sendChat.submit(trimmed, {
      clarificationId: opts?.clarify !== false ? pending?.clarificationId : undefined,
      save: opts?.save ?? false,
      reviewedPreviewId: opts?.reviewedPreviewId,
    });
    if (!response) return;
    if ((entry ?? text) === message) setEntry("");
    setChatResult(response);
    if (response.status === "PREVIEW" || response.status === "READY") {
      setLocalPreview(undefined);
      setPlanUpdatedFlag(true);
    }
    await Promise.all([chat.reload(), state.reload()]);
  }

  const chatSim =
    chatResult && (chatResult.status === "PREVIEW" || chatResult.status === "READY")
      ? chatResult
      : undefined;
  const displayPlan: Simulation | undefined = localPreview?.plan ?? chatSim ?? active?.simulation;
  const displayGoals: Goal[] =
    localPreview?.goals ??
    (chatSim ? goalsFromPlan(chatSim, active?.goals ?? []) : active?.goals ?? []);

  const isPreviewMode = Boolean(
    localPreview || (chatResult?.status === "PREVIEW") || !active,
  );
  const effectiveReviewedId =
    !localPreview && chatResult?.status === "PREVIEW" ? chatResult.previewId ?? undefined : undefined;

  async function handleRiskSwitch(nextRisk: number) {
    setRiskLevel(nextRisk);
    if (displayGoals.length > 0) {
      const res = await solveAction.submit(displayGoals, true, nextRisk);
      if (res && (res.status === "PREVIEW" || res.status === "READY")) {
        setLocalPreview({ goals: displayGoals, plan: res });
      }
    }
  }

  async function handleApplyTradeoff(option: Tradeoff) {
    if (option.type === "CUT_LEAKS") {
      await submitMessage(
        `Nếu mỗi tháng mình cắt bớt ${option.cutVnd} VND tiền chi linh hoạt thì sao?`,
        { clarify: false },
      );
      return;
    }
    if (!displayGoals.length) return;
    const nextGoals = applyTradeoffToGoals(option, displayGoals);
    const res = await solveAction.submit(nextGoals, true, riskLevel);
    if (res && (res.status === "PREVIEW" || res.status === "READY")) {
      setLocalPreview({ goals: nextGoals, plan: res });
      setPlanUpdatedFlag(true);
    }
  }

  async function handleFinalizeAndProceed() {
    if (!displayPlan) return;
    if (!isPreviewMode && active) {
      router.push("/app/debit");
      return;
    }
    if (effectiveReviewedId) {
      const saved = await sendChat.submit("Lưu kế hoạch này", {
        save: true,
        reviewedPreviewId: effectiveReviewedId,
      });
      if (saved?.status === "READY") {
        router.push("/app/debit");
      }
      return;
    }
    if (displayGoals.length > 0) {
      const saved = await solveAction.submit(displayGoals, false, riskLevel);
      if (saved?.status === "READY") {
        router.push("/app/debit");
      }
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
          <PillTabs
            label="Chuyển giữa Chat AI và Kế hoạch"
            value={mobileTab}
            onChange={(v) => {
              setMobileTab(v);
              if (v === "plan") setPlanUpdatedFlag(false);
            }}
            tabs={[
              { value: "chat", label: "Trò chuyện AI" },
              {
                value: "plan",
                label: planUpdatedFlag ? "Kế hoạch (Mới cập nhật)" : "Kế hoạch trực quan",
              },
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
                <div className="flex flex-wrap gap-1" role="group" aria-label="Chọn nhanh khẩu vị rủi ro">
                  {RISK_PILLS.map((pill) => (
                    <button
                      key={pill.level}
                      type="button"
                      disabled={solveAction.pending || sendChat.pending}
                      onClick={() => void handleRiskSwitch(pill.level)}
                      className={cn(
                        "rounded-full px-2.5 py-1 text-[11px] font-semibold transition-colors",
                        riskLevel === pill.level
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
                        disabled={sendChat.pending}
                        onClick={() => void submitMessage(HERO_PROMPT, { clarify: false })}
                        className="w-full rounded-field border border-pink-200 bg-pink-25 px-3 py-2 text-left text-xs font-semibold text-pink-800 hover:bg-pink-50"
                      >
                        ✨ Thử ngay: &ldquo;{HERO_PROMPT}&rdquo;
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
                {displayPlan && (
                  <button
                    type="button"
                    onClick={() => {
                      setMobileTab("plan");
                      setPlanUpdatedFlag(false);
                    }}
                    className="mb-2 flex w-full items-center justify-between rounded-xl border border-pink-200 bg-pink-25 px-3 py-1.5 text-xs font-semibold text-pink-800 hover:bg-pink-50"
                  >
                    <span>
                      Xem kế hoạch trực quan ({displayGoals.length} mục tiêu · {vnd(displayPlan.plannedMonthlyVnd)}/tháng)
                    </span>
                    <span>→</span>
                  </button>
                )}
                {displayGoals.length > 0 && (
                  <div className="mb-2 flex flex-wrap gap-1.5">
                    {[
                      "Kéo dài mua nhà thêm 12 tháng",
                      "Nếu cắt 1 triệu mua sắm mỗi tháng thì sao?",
                    ].map((chip) => (
                      <button
                        key={chip}
                        type="button"
                        disabled={sendChat.pending}
                        onClick={() => void submitMessage(chip, { clarify: false })}
                        className="rounded-full bg-visor-50 px-2.5 py-1 text-[11px] font-medium text-visor-700 hover:bg-visor-100"
                      >
                        {chip}
                      </button>
                    ))}
                  </div>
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
                    placeholder="Nhập mục tiêu hoặc yêu cầu điều chỉnh kế hoạch…"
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
              aria-label="Kế hoạch đa mục tiêu trực quan"
              className={cn(
                "flex flex-col gap-3.5",
                mobileTab !== "plan" && "hidden",
              )}
            >
              {!displayPlan ? (
                <Card className="flex flex-col items-center gap-3 py-10 text-center">
                  <Mascot expression="thinking" size={84} />
                  <h2 className="text-base font-semibold">Chưa có bản kế hoạch nào được tạo</h2>
                  <p className="max-w-sm text-xs leading-relaxed text-muted">
                    Nhập 2–3 mục tiêu ở khung chat (ví dụ đi Nhật, mua nhà) để Solver tính phương án phân bổ tối ưu và mô phỏng dòng tiền.
                  </p>
                  <Button
                    type="button"
                    size="sm"
                    fullWidth={false}
                    className="px-5"
                    disabled={sendChat.pending}
                    onClick={() => void submitMessage(HERO_PROMPT, { clarify: false })}
                  >
                    Chạy thử kịch bản 50tr Đi Nhật + 400tr Mua nhà
                  </Button>
                </Card>
              ) : (
                <>
                  <Card className="space-y-3 border border-line">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <h2 className="text-base font-semibold">
                          Kế hoạch Đa mục tiêu ({displayGoals.length} mục tiêu)
                        </h2>
                        <p className="text-xs text-muted">
                          Mức biến động áp dụng: {displayPlan.effectiveRiskLevel}/5
                          {displayPlan.riskCapReason === "EMERGENCY_FUND_INSUFFICIENT" &&
                            " · Đang ưu tiên an toàn vì quỹ khẩn cấp chưa đầy"}
                        </p>
                      </div>
                      <Tag tone={isPreviewMode ? "warn" : "success"}>
                        {isPreviewMode ? "Bản xem thử · chưa chốt" : `Phiên bản v${active?.version ?? 1} · đã lưu`}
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

                    {displayPlan.feasibility.status === "OVER_BUDGET" &&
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
                                  {option && (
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
                    <Button
                      type="button"
                      disabled={
                        solveAction.pending ||
                        sendChat.pending ||
                        displayPlan.plannedMonthlyVnd === 0
                      }
                      onClick={() => void handleFinalizeAndProceed()}
                    >
                      {solveAction.pending || sendChat.pending
                        ? "Đang lưu kế hoạch…"
                        : isPreviewMode
                          ? "Chốt kế hoạch & Sang mô phỏng Thực thi →"
                          : "Sang Dashboard Thực thi Sandbox →"}
                    </Button>
                  </BottomBar>
                </>
              )}
            </section>
          </div>
        </>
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
