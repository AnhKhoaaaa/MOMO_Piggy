"use client";

import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { PhasedContributionChart, SimulationChart } from "@/components/charts";
import { AiBubble, BottomBar, PiggyReaction, UserBubble, type Expression } from "@/components/piggy";
import { Button } from "@/components/ui/Button";
import { Card, Notice, PillTabs, Sheet, Tag } from "@/components/ui/primitives";
import { ApiError } from "@/core/api/client";
import {
  FUND_PARTNER_BADGE,
  isFundProduct,
  newIdentifier,
  plannerApi,
  productNames,
  type AllocateEfSurplusInput,
  type CombinedPlan,
  type CombinePlanInput,
  type CombineSource,
  type EvolutionRecalculateResult,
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
import { AnswerText } from "./AnswerText";
import { InlineExpenseCard } from "./InlineExpenseCard";
import { ContributionBudget } from "./ContributionBudget";
import {
  compactProductName,
  ErrorNotice,
  inputClass,
  MissingCashflow,
  PlannerDetails,
  PlannerScreen,
  RequestStatus,
  readInteger,
  type SessionProps,
  usePlannerAction,
  Values,
} from "./shared";
import { PlanEvolutionPanel } from "./PlanEvolutionPanel";

const SAMPLE_GOALS: Omit<Goal, "goalId">[] = [
  { title: "Đi Nhật", targetAmountVnd: 50_000_000, horizonMonths: 18, existingSavingsVnd: 0, goalType: "TRAVEL" },
  { title: "Mua nhà", targetAmountVnd: 400_000_000, horizonMonths: 60, existingSavingsVnd: 0, goalType: "HOUSE" },
];
const ASSESSMENT_CONFIRMATION = "Xác nhận lưu đánh giá";
type WorkspaceTab = "chat" | "saved" | "preview";
type PlanEdit = { origin: "saved" | "sample" | "chat"; input: SolveInput };
type PlanPreview = PlanEdit & {
  plan: Simulation;
  emergencyAllocation?: { totalVnd: number; before: PlanPreview | null; notice: string };
};
const previewLabels = {
  saved: "Chỉnh kế hoạch đã lưu",
  sample: "Kế hoạch mẫu",
  chat: "Bản thử từ chat",
  combined: "Ngân sách chung",
};

interface PersistedWorkspacePreview {
  chatResult?: PlanningResult;
  structuredPreviews?: Partial<Record<PlanEdit["origin"], PlanPreview>>;
  combinedPreview?: { request: CombinePlanInput; result: CombinedPlan };
  appliedPhasedPlan?: EvolutionRecalculateResult;
  appliedPhasedSource?: keyof typeof previewLabels;
  previewSource?: keyof typeof previewLabels;
  tabOverride?: WorkspaceTab;
  cashflowSignature?: string;
}

function previewStorageKey(sessionId: string) {
  return `piggy.workspacePreview:${sessionId}`;
}

function loadPersistedWorkspacePreview(sessionId: string): PersistedWorkspacePreview | undefined {
  if (typeof window === "undefined") return undefined;
  try {
    const raw = window.sessionStorage.getItem(previewStorageKey(sessionId));
    return raw ? (JSON.parse(raw) as PersistedWorkspacePreview) : undefined;
  } catch {
    return undefined;
  }
}

type CombineOption = { id: string; label: string; source: CombineSource };

const RISK_LEVELS = [
  { level: 1, label: "Rất thận trọng" },
  { level: 2, label: "Thận trọng" },
  { level: 3, label: "Cân bằng" },
  { level: 4, label: "Tăng trưởng" },
  { level: 5, label: "Biến động cao" },
] as const;

function extractExpenseMeta(content: string): { caseId: string; revision?: number } | null {
  try {
    const parsed = JSON.parse(content);
    const ec = parsed?.expense_case ?? parsed?.expenseCase;
    const caseId = ec?.case_id ?? ec?.caseId;
    if (typeof caseId === "string" && caseId) {
      return { caseId, revision: typeof ec?.revision === "number" ? ec.revision : undefined };
    }
  } catch {
    // Plain text fallback
  }
  return null;
}

function AssistantMessage({
  content,
  sessionId,
  showExpenseCard,
  onExpenseConfirmed,
}: {
  content: string;
  sessionId: string;
  showExpenseCard: boolean;
  onExpenseConfirmed: () => void;
}) {
  let message = content;
  let clarification = false;
  const expenseMeta = extractExpenseMeta(content);
  try {
    const result = JSON.parse(content);
    clarification = Boolean(result?.clarification_question || result?.clarificationQuestion);
    message =
      result?.clarification_question ||
      result?.clarificationQuestion ||
      result?.ai_explanation ||
      result?.aiExplanation ||
      content;
  } catch {
    // Plain text fallback
  }
  const normalized = message.replace(/(\d)[ \u00a0]+(?:VND|₫)(?![\p{L}\p{N}])/giu, "$1\u00a0₫");
  const paragraphs = normalized.trim().split(/\n\s*\n/);
  const summaryIndex = paragraphs.length > 1 && paragraphs[0].startsWith("Đây là bản xem thử.")
    ? 1 : 0;
  const summary = paragraphs[summaryIndex];
  const explanation = paragraphs.filter((_, index) => index !== summaryIndex).join("\n\n");
  const collapsed = !clarification && explanation.length > 0;
  return (
    <div className="space-y-2">
      <AnswerText text={collapsed ? summary : normalized} summary={!clarification} />
      {expenseMeta && showExpenseCard && (
        <InlineExpenseCard
          sessionId={sessionId}
          caseId={expenseMeta.caseId}
          revision={expenseMeta.revision}
          onConfirmed={onExpenseConfirmed}
        />
      )}
      {collapsed && (
        <PlannerDetails title="Xem phần giải thích">
          <AnswerText text={explanation} />
        </PlannerDetails>
      )}
    </div>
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
  const storedCombineSources = useApi(api.combineSources, [sessionId]);
  const topic = useQueryParam("topic");
  const view = useQueryParam("view");
  const fromSpending = useQueryParam("from") === "spending";
  const tabsId = useId();

  const [initialSavedPreview] = useState<PersistedWorkspacePreview | undefined>(() =>
    loadPersistedWorkspacePreview(sessionId),
  );
  const [tabOverride, setTabOverride] = useState<WorkspaceTab | undefined>(() => initialSavedPreview?.tabOverride);
  const tab = tabOverride ?? (view === "plan" ? "saved" : view === "chat" ? "chat" : initialTab);
  const [riskPreference, setRiskLevel] = useState<number>();
  const [entry, setEntry] = useState<string>();
  const [localTurn, setLocalTurn] = useState<{
    text: string;
    snapshot: typeof chat.data;
    failed?: boolean;
    response?: PlanningResult;
  }>();
  const text = entry ?? (fromSpending
    ? "Mình đã ghi khoản chi phát sinh vào ví mô phỏng. Piggy xem lại mức góp và đề xuất cách điều chỉnh kế hoạch cho các kỳ sau nhé."
    : topic ? `Mình muốn lập mục tiêu ${topic}. Piggy giúp mình ước tính nhé.` : "");
  const [chatResult, setChatResult] = useState<PlanningResult | undefined>(() => initialSavedPreview?.chatResult);
  const [structuredPreviews, setStructuredPreviews] = useState<Partial<Record<PlanEdit["origin"], PlanPreview>>>(
    () => initialSavedPreview?.structuredPreviews ?? {},
  );
  const [previewSource, setPreviewSource] = useState<keyof typeof previewLabels>(
    () => initialSavedPreview?.previewSource ?? "chat",
  );
  const [combinedPreview, setCombinedPreview] = useState<{ request: CombinePlanInput; result: CombinedPlan } | undefined>(
    () => initialSavedPreview?.combinedPreview,
  );
  const [savedCashflowSignature, setSavedCashflowSignature] = useState<string | undefined>(
    () => initialSavedPreview?.cashflowSignature,
  );
  const [appliedPhasedPlan, setAppliedPhasedPlan] = useState<EvolutionRecalculateResult | undefined>(
    () => initialSavedPreview?.appliedPhasedPlan,
  );
  const [appliedPhasedSource, setAppliedPhasedSource] = useState<keyof typeof previewLabels | undefined>(
    () => initialSavedPreview?.appliedPhasedSource,
  );
  const [combineSelection, setCombineSelection] = useState<{ includeActive: boolean; ids: string[] }>();
  const [editor, setEditor] = useState<PlanEdit>();
  const [selectedMonth, setSelectedMonth] = useState<number>();
  const [planUpdatedFlag, setPlanUpdatedFlag] = useState(false);
  const [aboutOpen, setAboutOpen] = useState(false);
  const [selectedEfGoalId, setSelectedEfGoalId] = useState<string>();
  const [efAmountVnd, setEfAmountVnd] = useState<number>();

  const transcriptRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useLayoutEffect(() => {
    const input = inputRef.current;
    if (!input) return;
    const resize = () => {
      input.style.height = "auto";
      input.style.height = `${Math.min(input.scrollHeight, 144)}px`;
    };
    resize();
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, [text, tab, cash.loading, state.loading]);

  const followTranscript = useRef(true);

  const active = state.data?.activePlan;
  const riskLevel = riskPreference ?? active?.requestedRiskLevel ?? 3;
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
          riskLevelExplicit: riskPreference !== undefined,
          clarificationId: opts?.clarificationId,
          preview: !(opts?.save ?? false),
          reviewedPreviewId: opts?.reviewedPreviewId,
        },
        opts?.save ?? false,
      ),
  );

  const solveAction = usePlannerAction((input: SolveInput, preview: boolean) => api.solve(input, preview));
  const combineAction = usePlannerAction(async (input: CombinePlanInput) => {
    try {
      return await api.combine(input);
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        state.reload();
        cash.reload();
        storedCombineSources.reload();
      }
      throw error;
    }
  });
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

  const allocateEfAction = usePlannerAction((input: AllocateEfSurplusInput) =>
    api.allocateEfSurplus(input),
  );

  const evolveAction = usePlannerAction(api.evolvePreview);
  const recalculateAction = usePlannerAction(api.evolveRecalculate);

  const currentCashflowSignature = cash.data
    ? `${cash.data.safeSurplusVnd}:${cash.data.periodBudgetVnd ?? cash.data.safeSurplusVnd}:${cash.data.emergencyFund.currentVnd}:${cash.data.emergencyFund.targetVnd}`
    : undefined;

  useEffect(() => {
    const el = transcriptRef.current;
    if (el && tab === "chat" && followTranscript.current) el.scrollTop = el.scrollHeight;
  }, [chat.data, chatResult, localTurn, sendChat.pending, sendChat.error, tab]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    try {
      const hasAny =
        Boolean(chatResult?.status === "PREVIEW") ||
        Object.values(structuredPreviews).some(Boolean) ||
        Boolean(combinedPreview);
      if (!hasAny) {
        window.sessionStorage.removeItem(previewStorageKey(sessionId));
        return;
      }
      const snapshot: PersistedWorkspacePreview = {
        chatResult: chatResult?.status === "PREVIEW" ? chatResult : undefined,
        structuredPreviews,
        combinedPreview,
        appliedPhasedPlan,
        appliedPhasedSource,
        previewSource,
        tabOverride,
        cashflowSignature: savedCashflowSignature ?? currentCashflowSignature,
      };
      window.sessionStorage.setItem(previewStorageKey(sessionId), JSON.stringify(snapshot));
    } catch {
      // Ignore quota/storage access errors.
    }
  }, [sessionId, chatResult, structuredPreviews, combinedPreview, appliedPhasedPlan, appliedPhasedSource, previewSource, tabOverride, savedCashflowSignature, currentCashflowSignature]);

  function selectTab(next: WorkspaceTab) {
    setTabOverride(next);
    setEfAmountVnd(undefined);
    if (next === "preview") setPlanUpdatedFlag(false);
  }

  async function submitMessage(
    message: string,
    opts?: { clarify?: boolean; save?: boolean; reviewedPreviewId?: string },
  ) {
    const trimmed = message.trim();
    if (!trimmed || sendChat.pending || solveAction.pending || allocateEfAction.pending || combineAction.pending) return;
    followTranscript.current = true;
    const turn = { text: trimmed, snapshot: chat.data };
    setLocalTurn(turn);
    if (text.trim() === trimmed) setEntry("");
    const confirmation = opts?.clarify !== false && pending?.quickOptions.includes(ASSESSMENT_CONFIRMATION)
      && trimmed.toLocaleLowerCase("vi") === ASSESSMENT_CONFIRMATION.toLocaleLowerCase("vi");
    const response = await sendChat.submit(trimmed, {
      clarificationId: opts?.clarify !== false ? pending?.clarificationId : undefined,
      save: opts?.save ?? Boolean(confirmation),
      reviewedPreviewId: opts?.reviewedPreviewId,
    });
    if (!response) {
      setLocalTurn({ ...turn, failed: true });
      setEntry((current) => current || trimmed);
      chat.reload();
      return;
    }
    setChatResult(response);
    setLocalTurn({ ...turn, response });
    if (response.status === "PREVIEW" || response.status === "NEEDS_CLARIFICATION") {
      setStructuredPreviews((current) => ({ ...current, chat: undefined }));
    }
    if (response.status === "PREVIEW") {
      setPreviewSource("chat");
      setAppliedPhasedPlan(undefined);
      setAppliedPhasedSource(undefined);
      setSavedCashflowSignature(currentCashflowSignature);
      setPlanUpdatedFlag(tab === "chat");
    }
    chat.reload();
    state.reload();
    storedCombineSources.reload();
  }

  const restoredPreview = chat.data?.preview;
  const chatPreview = chatResult?.status === "PREVIEW" ? chatResult
    : !chatResult && restoredPreview && restoredPreview.reviewedActivePlanId === (active?.planId ?? null) ? restoredPreview : undefined;
  const previewSources = (["saved", "sample", "chat", "combined"] as const).filter((source) =>
    source === "combined" ? Boolean(combinedPreview) : Boolean(structuredPreviews[source] || (source === "chat" && chatPreview)),
  );
  const visibleSource = previewSources.includes(previewSource) ? previewSource : previewSources[0];
  const localPreview = visibleSource && visibleSource !== "combined" ? structuredPreviews[visibleSource] : undefined;
  const sharedPreview = visibleSource === "combined" ? combinedPreview : undefined;
  const previewPlan = sharedPreview?.result.plan ?? localPreview?.plan ?? chatPreview;
  const isPreviewMode = tab === "preview";
  const displayPlan = isPreviewMode ? previewPlan : active?.simulation;
  const displayGoals = isPreviewMode
    ? sharedPreview?.result.goals ?? localPreview?.input.goals ?? chatPreview?.reviewedGoals ?? (chatPreview ? goalsFromPlan(chatPreview, active?.goals ?? []) : [])
    : active?.goals ?? [];
  const effectiveReviewedId = localPreview || sharedPreview ? undefined : chatPreview?.previewId;
  const activePlanId = active?.planId ?? null;
  const periodProposal = isPreviewMode
    ? (!localPreview && !sharedPreview ? chatPreview?.installmentProposal : undefined)
    : state.data?.installmentProposal;
  const displayPeriodProposal = periodProposal?.planId === active?.planId && periodProposal?.planVersion === active?.version
    ? periodProposal : undefined;
  const staleLocalPreview = Boolean(
    (localPreview && localPreview.input.expectedActivePlanId !== activePlanId)
    || (sharedPreview && sharedPreview.request.expectedActivePlanId !== activePlanId),
  );
  const previewTitle = sharedPreview ? "Kế hoạch chung · chưa lưu" : localPreview?.origin === "saved" ? "Bản thử chỉnh kế hoạch đã lưu"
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

  function showStructuredPreview(edit: PlanPreview, keepPhased?: EvolutionRecalculateResult) {
    setStructuredPreviews((current) => ({ ...current, [edit.origin]: edit }));
    setPreviewSource(edit.origin);
    setAppliedPhasedPlan(keepPhased);
    setAppliedPhasedSource(keepPhased ? edit.origin : undefined);
    setSavedCashflowSignature(currentCashflowSignature);
    selectTab("preview");
  }

  async function handleApplySafePlan(recalc: EvolutionRecalculateResult) {
    if (sharedPreview) {
      setAppliedPhasedPlan(recalc);
      setAppliedPhasedSource("combined");
      return;
    }
    const baseEdit = edit ?? savedPlanEdit();
    if (recalc.horizonDeltaMonths > 0 && baseEdit) {
      const nextInput: SolveInput = {
        ...baseEdit.input,
        goals: recalc.adjustedGoals,
        expectedActivePlanId: activePlanId,
      };
      const res = await solveAction.submit(nextInput, true);
      if (res?.status === "PREVIEW") {
        showStructuredPreview(
          {
            origin: isPreviewMode ? baseEdit.origin : "saved",
            input: nextInput,
            plan: res,
          },
          recalc,
        );
        return;
      }
    }
    if (!isPreviewMode && baseEdit && displayPlan) {
      showStructuredPreview(
        {
          origin: "saved",
          input: baseEdit.input,
          plan: displayPlan,
        },
        recalc,
      );
      return;
    }
    setAppliedPhasedPlan(recalc);
    setAppliedPhasedSource(visibleSource);
  }

  function displayedEdit(): PlanEdit | undefined {
    if (!isPreviewMode) return savedPlanEdit();
    if (sharedPreview) return;
    if (localPreview) return localPreview;
    if (!chatPreview?.reviewedGoals) return;
    return {
      origin: "chat",
      input: {
        goals: chatPreview.reviewedGoals,
        riskLevel: chatPreview.reviewedRiskLevel ?? chatPreview.effectiveRiskLevel,
        monthlyBudgetOverrideVnd: chatPreview.monthlyBudgetOverrideVnd ?? undefined,
        skipEmergencyFund: chatPreview.skipEmergencyFund ?? false,
        expectedActivePlanId: chatPreview.reviewedActivePlanId ?? null,
      },
    };
  }

  const combineOptions: CombineOption[] = (storedCombineSources.data ?? []).map(({ previewId, title }) => ({
    id: `task-${previewId}`, label: title, source: { kind: "task", previewId },
  }));
  for (const preview of Object.values(structuredPreviews)) {
    if (!preview?.input || preview.input.expectedActivePlanId !== activePlanId) continue;
    combineOptions.push({
      id: preview.origin,
      label: `${previewLabels[preview.origin]} · ${preview.input.goals.map((goal) => goal.title).join(", ")}`,
      source: {
        kind: "draft", goals: preview.input.goals, plannedMonthlyVnd: preview.plan.plannedMonthlyVnd,
        riskLevel: preview.input.riskLevel, skipEmergencyFund: preview.input.skipEmergencyFund,
      },
    });
  }
  const selectedCombineOptions = combineOptions.filter(({ id }) => combineSelection?.ids.includes(id));
  async function previewCombinedPlan() {
    if (!combineSelection) return;
    if (selectedCombineOptions.length !== (combineSelection.includeActive ? 1 : 2)) return;
    const request: CombinePlanInput = {
      includeActivePlan: combineSelection.includeActive,
      expectedActivePlanId: activePlanId,
      sources: selectedCombineOptions.map(({ source }) => source),
    };
    const result = await combineAction.submit(request);
    if (result?.plan.status === "PREVIEW") {
      setCombinedPreview({ request, result });
      setCombineSelection(undefined);
      setPreviewSource("combined");
      setAppliedPhasedPlan(undefined);
      setAppliedPhasedSource(undefined);
      setSavedCashflowSignature(currentCashflowSignature);
      selectTab("preview");
    }
  }

  const emergencyAllocation = isPreviewMode ? localPreview?.emergencyAllocation : undefined;
  const allocatedEfVnd = emergencyAllocation?.totalVnd ?? 0;
  const totalEfSurplus = Math.max(
    0,
    (cash.data?.emergencyFund.currentVnd ?? 0) - (cash.data?.emergencyFund.targetVnd ?? 0),
  );
  const remainingEfSurplus = Math.max(0, totalEfSurplus - allocatedEfVnd);
  const edit = displayedEdit();
  const eligibleEfGoals = (edit?.input.goals ?? []).filter(
    (g) => g.goalType !== "EMERGENCY" && g.targetAmountVnd > g.existingSavingsVnd,
  );
  const defaultEfGoal = [...eligibleEfGoals].sort((a, b) => a.horizonMonths - b.horizonMonths)[0];
  const effectiveEfGoalId = eligibleEfGoals.some((g) => g.goalId === selectedEfGoalId)
    ? selectedEfGoalId
    : defaultEfGoal?.goalId;
  const selectedEfGoal = eligibleEfGoals.find((g) => g.goalId === effectiveEfGoalId);
  const maxApplyAmount = selectedEfGoal && edit?.input.expectedActivePlanId === activePlanId
    ? Math.min(remainingEfSurplus, selectedEfGoal.targetAmountVnd - selectedEfGoal.existingSavingsVnd)
    : 0;
  const sliderStep =
    maxApplyAmount >= 2_000_000 && maxApplyAmount % 500_000 === 0
      ? 500_000
      : maxApplyAmount >= 100_000 && maxApplyAmount % 100_000 === 0
        ? 100_000
        : Math.min(100_000, Math.max(1, maxApplyAmount));
  const sliderMin = Math.min(sliderStep, maxApplyAmount);
  const effectiveApplyAmount =
    maxApplyAmount <= 0
      ? 0
      : Math.min(maxApplyAmount, Math.max(sliderMin, efAmountVnd ?? maxApplyAmount));

  async function handleAllocateEfSurplus() {
    if (!edit || !selectedEfGoal || effectiveApplyAmount <= 0) return;
    const result = await allocateEfAction.submit({
      ...edit.input,
      targetGoalId: selectedEfGoal.goalId,
      amountVnd: effectiveApplyAmount,
      alreadyAllocatedEfVnd: allocatedEfVnd,
      preview: true,
    });
    if (result?.plan.status !== "PREVIEW") return;
    showStructuredPreview({
      origin: edit.origin,
      input: { ...edit.input, goals: result.updatedGoals },
      plan: result.plan,
      emergencyAllocation: {
        totalVnd: allocatedEfVnd + result.appliedAmountVnd,
        before: emergencyAllocation ? emergencyAllocation.before : isPreviewMode ? localPreview ?? null : null,
        notice: `Đã thử dùng ${vnd(result.appliedAmountVnd)} từ phần dư quỹ khẩn cấp cho ${selectedEfGoal.title}.`,
      },
    });
  }

  function handleUndoEfSurplus() {
    if (!localPreview || !emergencyAllocation) return;
    setStructuredPreviews((current) => ({ ...current, [localPreview.origin]: emergencyAllocation.before ?? undefined }));
    selectTab(localPreview.origin === "saved" && !emergencyAllocation.before ? "saved" : "preview");
  }

  async function handleApplyTradeoff(option: Tradeoff) {
    if (option.type === "CUT_LEAKS") {
      selectTab("chat");
      await submitMessage(
        `Nếu mỗi tháng mình cắt bớt ${option.cutVnd} VND tiền chi linh hoạt thì sao?`,
        { clarify: false },
      );
      return;
    }
    if (!edit || edit.input.expectedActivePlanId !== activePlanId) return;
    const input = { ...edit.input, goals: applyTradeoffToGoals(option, edit.input.goals) };
    const res = await solveAction.submit(input, true);
    if (res?.status === "PREVIEW") {
      showStructuredPreview({ origin: edit.origin, input, plan: res, emergencyAllocation });
    }
  }

  async function savePreview() {
    if (staleLocalPreview) return;
    let saved;
    if (sharedPreview) {
      const result = await combineAction.submit({ ...sharedPreview.request, reviewToken: sharedPreview.result.reviewToken });
      saved = result?.plan;
    } else if (effectiveReviewedId) {
      saved = await sendChat.submit("Lưu kế hoạch này", {
        save: true,
        reviewedPreviewId: effectiveReviewedId,
      });
    } else if (localPreview) {
      saved = await solveAction.submit(localPreview.input, false);
    }
    if (saved?.status === "READY") {
      setCombinedPreview(undefined);
      setAppliedPhasedPlan(undefined);
      setAppliedPhasedSource(undefined);
      if (localPreview) {
        setStructuredPreviews((current) => ({ ...current, [localPreview.origin]: undefined }));
      }
      state.reload();
      chat.reload();
      storedCombineSources.reload();
      setChatResult(saved);
      selectTab("saved");
    }
  }

  function openChatWithPrompt(prompt: string) {
    setEntry(prompt);
    selectTab("chat");
    requestAnimationFrame(() => inputRef.current?.focus());
  }

  const periodBudgetConstrained =
    cash.data?.periodBudgetVnd != null &&
    displayPlan != null &&
    cash.data.periodBudgetVnd < displayPlan.plannedMonthlyVnd;
  const unusedSurplus =
    displayPlan && displayPlan.feasibility.status === "FEASIBLE" && !periodBudgetConstrained
      ? Math.max(0, displayPlan.budgetVnd - displayPlan.plannedMonthlyVnd)
      : 0;
  const acceleratableGoal = [...displayGoals]
    .filter((g) => g.goalType !== "EMERGENCY" && g.horizonMonths > 1)
    .sort((a, b) => b.horizonMonths - a.horizonMonths)[0];
  const acceleratableMonthly =
    acceleratableGoal && displayPlan
      ? (displayPlan.goalAllocations?.find((item) => item.goalId === acceleratableGoal.goalId)
          ?.plannedMonthlyVnd ?? 0)
      : 0;
  const suggestedFasterMonths =
    acceleratableGoal && acceleratableMonthly > 0 && unusedSurplus >= 500_000
      ? Math.max(
          1,
          Math.min(
            acceleratableGoal.horizonMonths - 1,
            Math.round(
              (acceleratableGoal.horizonMonths * acceleratableMonthly) /
                (acceleratableMonthly + unusedSurplus),
            ),
          ),
        )
      : null;

  const missingCashflow = cash.error instanceof ApiError && [404, 409].includes(cash.error.status);
  const lastPoint = displayPlan?.projectionSeries.at(-1);
  const selectedPoint =
    displayPlan?.projectionSeries.find((pt) => pt.month === selectedMonth) ?? lastPoint;
  const outstanding = cash.data?.uncategorizedReviewItems.length ?? 0;
  const hasCashflow = !!cash.data && !cash.error && outstanding === 0;
  const periodExtra = !isPreviewMode && active?.status === "DRAFT" && displayPlan
    ? Math.max(0, Math.min(state.data?.withdrawalCapacity?.availableNowVnd ?? 0, displayPlan.budgetVnd) - displayPlan.plannedMonthlyVnd)
    : 0;
  const busy = solveAction.pending || sendChat.pending || allocateEfAction.pending || prepareEdit.pending || combineAction.pending;
  const planNeedsAttention = !!displayPlan && displayPlan.feasibility.status !== "FEASIBLE";
  const echo = localTurn && (localTurn.failed || chat.data === localTurn.snapshot) ? localTurn : undefined;
  const adjustableGoal = displayGoals.find((goal) => goal.goalType !== "EMERGENCY");
  const adjustmentOptions = [
    { label: "Giảm chi hằng tháng", prompt: "Nếu mình giảm chi mua sắm 1 triệu mỗi tháng thì sao?" },
    ...(adjustableGoal ? [
      { label: "Kéo dài thời hạn", prompt: `Nếu kéo dài mục tiêu ${adjustableGoal.title} thêm 6 tháng thì sao?` },
      { label: "Đổi số tiền mục tiêu", prompt: `Mình muốn đổi số tiền mục tiêu ${adjustableGoal.title} thành ` },
      ...(eligibleEfGoals.length > 1 ? [{ label: "Ưu tiên một mục tiêu", prompt: `Nếu ưu tiên mục tiêu ${adjustableGoal.title} thì sao?` }] : []),
    ] : []),
  ];
  const chatExpression: Expression = busy || chat.loading ? "thinking"
    : sendChat.error || chat.error || (planUpdatedFlag && planNeedsAttention) ? "alert"
    : pending ? "thinking"
    : chatResult?.status === "READY" ? "happy" : "default";

  return (
    <PlannerScreen
      title="Lập kế hoạch"
      back="/app/cash-flow"
      compact
      fitContent={hasCashflow}
      footer={hasCashflow && tab !== "chat" && displayPlan && (
        <BottomBar>
          <Button
            disabled={busy || state.loading ||
              (isPreviewMode ? staleLocalPreview || (!effectiveReviewedId && !localPreview && !sharedPreview) : displayPlan.plannedMonthlyVnd === 0 && (!periodExtra || displayPlan.skipEmergencyFund))}
            onClick={() => isPreviewMode ? void savePreview() : router.push("/app/debit")}
          >
            {busy ? "Đang cập nhật…" : isPreviewMode
              ? sharedPreview ? "Lưu kế hoạch chung" : localPreview?.origin === "saved" ? "Lưu thay đổi vào kế hoạch"
                : localPreview?.origin === "sample" ? "Dùng bản mẫu làm kế hoạch" : "Lưu bản xem thử"
              : "Mô phỏng góp kỳ đầu"}
          </Button>
        </BottomBar>
      )}
    >
      {missingCashflow ? (
        <MissingCashflow />
      ) : (
        <RequestStatus loading={cash.loading && !cash.data} error={cash.error} retry={cash.reload} />
      )}

      {outstanding > 0 && <Card>
        <p>Còn {outstanding} giao dịch cần phân loại trước khi lập kế hoạch.</p>
        <Button href="/app/cash-flow">Phân loại giao dịch</Button>
      </Card>}
      {hasCashflow && cash.data && (
        <>
          <RequestStatus loading={state.loading && !state.data} error={state.error} retry={state.reload} />
          <PillTabs
            compact
            id={tabsId}
            label="Lập kế hoạch"
            value={tab}
            onChange={selectTab}
            tabs={[
              { value: "chat", label: "Trò chuyện" },
              { value: "saved", label: "Đã lưu" },
              { value: "preview", label: "Bản xem thử", updated: planUpdatedFlag },
            ]}
          />

          <div className="flex min-h-0 min-w-0 flex-1 flex-col">
            <section
              id={`${tabsId}-panel-chat`}
              role="tabpanel"
              aria-labelledby={`${tabsId}-tab-chat`}
              className={tab === "chat" ? "piggy-panel-enter flex min-h-0 flex-1 flex-col overflow-hidden rounded-card border border-line bg-white" : "hidden"}
            >
              <div className="flex shrink-0 flex-wrap items-center gap-1 border-b border-line bg-pink-25 px-2 py-1 [@media(max-height:380px)]:hidden">
                <div className="mr-auto flex min-w-0 items-center gap-2 pl-1">
                  <PiggyReaction expression={chatExpression} size={32} />
                  <strong className="text-sm font-semibold">Piggy AI</strong>
                </div>
                <select
                  aria-label="Mức rủi ro cho yêu cầu chat tiếp theo"
                  value={riskLevel}
                  onChange={(event) => setRiskLevel(Number(event.target.value))}
                  disabled={busy}
                  className="min-h-11 w-[116px] max-w-full rounded-btn border border-line bg-white px-1 text-xs font-semibold"
                >
                  {RISK_LEVELS.map((risk) => (
                    <option key={risk.level} value={risk.level}>{risk.level} · {risk.label}</option>
                  ))}
                </select>
                <button type="button" aria-label="Về trợ lý Piggy" onClick={() => setAboutOpen(true)} className="grid size-11 shrink-0 place-items-center rounded-full hover:bg-pink-50">
                  <span aria-hidden className="grid size-5 place-items-center rounded-full border border-visor-700 text-xs font-bold text-visor-700">i</span>
                </button>
              </div>

              <div
                ref={transcriptRef}
                onScroll={(event) => {
                  const el = event.currentTarget;
                  followTranscript.current = el.scrollHeight - el.scrollTop - el.clientHeight < 48;
                }}
                tabIndex={0}
                aria-label="Lịch sử trò chuyện"
                className="min-h-0 flex-1 space-y-3 overflow-y-auto bg-canvas/65 p-3 overscroll-y-contain focus-visible:-outline-offset-2"
              >
                <RequestStatus loading={chat.loading && !chat.data} error={chat.error} retry={chat.reload} />

                {!chat.loading && !chat.error && !chat.data?.messages.length && !echo && (
                  <AiBubble>
                    <div className="space-y-2 text-sm">
                      <p>Bạn muốn để dành cho mục tiêu nào, hay cần kiểm tra nguồn tiền cho một khoản bạn đang cân nhắc chi?</p>
                      <div className="flex flex-wrap gap-2">
                        <Button
                          size="sm"
                          variant="secondary"
                          fullWidth={false}
                          className="px-3"
                          disabled={busy || !state.data}
                          onClick={() => { selectTab("preview"); openSample(); }}
                        >
                          Thử mẫu đi Nhật & mua nhà
                        </Button>
                        <Button
                          size="sm"
                          variant="secondary"
                          fullWidth={false}
                          className="px-3"
                          disabled={busy || !state.data}
                          onClick={() => void submitMessage("Mai cần 3 triệu sửa laptop, giữ tiền học.", { clarify: false })}
                        >
                          Thử cân đối khoản sửa laptop 3 triệu
                        </Button>
                      </div>
                    </div>
                  </AiBubble>
                )}

                <div role="log" aria-label="Tin nhắn Piggy" className="space-y-3 empty:hidden">
                {(() => {
                  const messages = chat.data?.messages ?? [];
                  const latestIndexByCase = new Map<string, number>();
                  messages.forEach((m, i) => {
                    if (m.role !== "USER") {
                      const meta = extractExpenseMeta(m.content);
                      if (meta) latestIndexByCase.set(meta.caseId, i);
                    }
                  });
                  return messages.map((message, idx) => {
                    if (message.role === "USER") {
                      return (
                        <UserBubble key={idx} className={idx === messages.length - 1 ? "piggy-message-enter" : undefined}>
                          {message.content}
                        </UserBubble>
                      );
                    }
                    const meta = extractExpenseMeta(message.content);
                    const showCard = Boolean(meta && latestIndexByCase.get(meta.caseId) === idx);
                    return (
                      <AiBubble key={idx} className={idx === messages.length - 1 ? "piggy-message-enter" : undefined}>
                        <AssistantMessage
                          content={message.content}
                          sessionId={sessionId}
                          showExpenseCard={showCard}
                          onExpenseConfirmed={() => {
                            void Promise.all([state.reload(), cash.reload(), chat.reload()]);
                          }}
                        />
                      </AiBubble>
                    );
                  });
                })()}
                {echo && <div className="piggy-message-enter space-y-3">
                  <UserBubble>{echo.text}</UserBubble>
                  {echo.failed && <p className="mt-1 text-right text-xs text-danger-700">Chưa nhận được phản hồi</p>}
                  {echo.response && (
                    <AiBubble>
                      <AssistantMessage
                        content={JSON.stringify(echo.response)}
                        sessionId={sessionId}
                        showExpenseCard={Boolean(echo.response.status === "PRODUCT_QA" && echo.response.expenseCase)}
                        onExpenseConfirmed={() => {
                          void Promise.all([state.reload(), cash.reload(), chat.reload()]);
                        }}
                      />
                    </AiBubble>
                  )}
                </div>}
                </div>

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

                {pending && !busy && (
                  <div className="flex flex-wrap gap-1.5" aria-label="Trả lời nhanh">
                    {pending.quickOptions.map((option) => (
                      <Button
                        key={option}
                        variant="secondary"
                        size="sm"
                        fullWidth={false}
                        className="border-pink-200 px-3"
                        disabled={busy}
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

                {chatResult?.status === "PRODUCT_QA" && !chatResult.expenseCase && (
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
                  <div role="status" className="piggy-message-enter flex w-fit items-center gap-2 rounded-full bg-white px-3 py-2 text-xs text-muted">
                    <span aria-hidden="true" className="piggy-typing flex gap-1">
                      <span className="size-1.5 rounded-full bg-visor-700" />
                      <span className="size-1.5 rounded-full bg-visor-700" />
                      <span className="size-1.5 rounded-full bg-visor-700" />
                    </span>
                    Piggy đang xử lý…
                  </div>
                )}
                <ErrorNotice error={sendChat.error ?? solveAction.error ?? allocateEfAction.error} />
                {planUpdatedFlag && (
                  <p role="status" className="rounded-field bg-pink-50 px-3 py-2 text-xs font-medium text-pink-700">
                    Piggy đã cập nhật bản xem thử.
                  </p>
                )}
              </div>

              <div className="shrink-0 border-t border-line bg-white p-2.5">
                <form
                  className="flex items-end gap-2"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void submitMessage(text);
                  }}
                >
                  <div className="min-w-0 flex-1">
                    <textarea
                    ref={inputRef}
                    aria-label="Nhắn cho Piggy AI"
                    value={text}
                    onChange={(event) => setEntry(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229) {
                        event.preventDefault();
                        void submitMessage(text);
                      }
                    }}
                    rows={1}
                    placeholder="Nhắn cho Piggy AI…"
                    className="block min-h-12 max-h-36 w-full resize-none overflow-x-hidden overflow-y-auto rounded-field bg-visor-50 py-3 pr-10 pl-3 text-base leading-6 wrap-anywhere focus:ring-2 focus:ring-visor-400"
                    />
                  </div>
                  <Button
                    type="submit"
                    size="sm"
                    fullWidth={false}
                    className="px-4"
                    disabled={busy || !text.trim()}
                  >
                    Gửi
                  </Button>
                </form>
              </div>
            </section>

            <section
              id={`${tabsId}-panel-${tab}`}
              role="tabpanel"
              aria-labelledby={`${tabsId}-tab-${tab}`}
              tabIndex={0}
              className={tab !== "chat" ? "piggy-panel-enter min-h-0 flex-1 space-y-3 overflow-y-auto overscroll-y-contain focus-visible:-outline-offset-2" : "hidden"}
            >
              <ErrorNotice error={sendChat.error ?? solveAction.error ?? allocateEfAction.error ?? combineAction.error} />
              {tab === "saved" && active && (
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
              {((active && combineOptions.length > 0) || (isPreviewMode && combineOptions.length >= 2)) && (
                <div className="space-y-2">
                  {active && combineOptions.length > 0 && (
                    <Button variant="secondary" disabled={busy || state.loading || storedCombineSources.loading}
                      onClick={() => setCombineSelection({ includeActive: true, ids: [] })}>
                      Thêm mục tiêu vào kế hoạch đang dùng
                    </Button>
                  )}
                  {isPreviewMode && combineOptions.length >= 2 && (
                    <Button variant="secondary" disabled={busy || state.loading || storedCombineSources.loading}
                      onClick={() => setCombineSelection({ includeActive: false, ids: [] })}>
                      Gộp hai bản thử
                    </Button>
                  )}
                </div>
              )}
              {isPreviewMode && previewSources.length > 1 && (
                <PillTabs label="Chọn bản xem thử" value={visibleSource} onChange={(source) => {
                  setPreviewSource(source);
                  setAppliedPhasedPlan(undefined);
                  setAppliedPhasedSource(undefined);
                  setEfAmountVnd(undefined);
                }}
                  tabs={previewSources.map((source) => ({ value: source, label: previewLabels[source] }))} />
              )}
              {isPreviewMode && staleLocalPreview && (
                <Notice tone="warn">Kế hoạch đang dùng đã thay đổi. Hãy mở biểu mẫu và tính lại trước khi lưu.</Notice>
              )}
              {isPreviewMode && displayPlan && savedCashflowSignature && currentCashflowSignature && savedCashflowSignature !== currentCashflowSignature && (
                <Notice tone="info">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span>Dữ liệu thu chi hoặc quỹ dự phòng vừa thay đổi.</span>
                    {edit && (
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        fullWidth={false}
                        disabled={busy}
                        onClick={async () => {
                          const refreshed = await solveAction.submit({ ...edit.input, expectedActivePlanId: activePlanId }, true);
                          if (refreshed?.status === "PREVIEW") {
                            showStructuredPreview({
                              origin: edit.origin,
                              input: { ...edit.input, expectedActivePlanId: activePlanId },
                              plan: refreshed,
                            });
                          }
                        }}
                      >
                        Tính lại theo dòng tiền mới
                      </Button>
                    )}
                  </div>
                </Notice>
              )}
              {isPreviewMode && localPreview?.origin === "sample" && active && (
                <Notice tone="info">Lưu bản mẫu sẽ thay thế kế hoạch v{active.version} đang dùng.</Notice>
              )}
              {isPreviewMode && sharedPreview && (
                <Card className="space-y-2">
                  <h2 className="font-semibold">Ngân sách chung mỗi tháng</h2>
                  <Values rows={[
                    ["Dự định góp từ từng nguồn", sharedPreview.result.sourceMonthlyVnd.map(vnd).join(" + ")],
                    ["Tổng dự định góp ban đầu", vnd(sharedPreview.result.requestedMonthlyVnd)],
                    ["Khoản dư an toàn", vnd(sharedPreview.result.plan.safeSurplusVnd)],
                    ["Tổng góp sau khi tính chung", vnd(sharedPreview.result.plan.plannedMonthlyVnd)],
                  ]} />
                  {sharedPreview.result.budgetShortfallVnd > 0 && (
                    <Notice tone="warn">
                      Thiếu <strong>{vnd(sharedPreview.result.budgetShortfallVnd)}/tháng</strong> so với tổng dự định góp ban đầu.
                      Xem phần phân bổ bên dưới trước khi lưu.
                    </Notice>
                  )}
                  {active && !sharedPreview.request.includeActivePlan && (
                    <Notice tone="info">Lưu kế hoạch chung sẽ thay thế kế hoạch v{active.version} đang dùng.</Notice>
                  )}
                </Card>
              )}
              {!displayPlan ? (
                <Card className="flex flex-col items-center gap-3 py-6 text-center">
                  <PiggyReaction expression={busy ? "thinking" : "default"} size={84} />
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
                    onClick={() => selectTab(isPreviewMode ? "chat" : "preview")}
                  >
                    {isPreviewMode ? "Nhập mục tiêu trong chat" : "Mở bản xem thử"}
                  </Button>
                </Card>
              ) : (
                <>
                  <section className={cn("space-y-2.5 rounded-card border p-4", planNeedsAttention ? "border-warn-50 bg-warn-50" : isPreviewMode ? "border-visor-200 bg-visor-50" : "border-success-50 bg-success-50")}>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h2 className="text-sm font-semibold">{isPreviewMode ? previewTitle : "Kế hoạch đã lưu"} ({displayGoals.length} mục tiêu)</h2>
                      <Tag tone={isPreviewMode ? "white" : "success"}>{isPreviewMode ? "Mô phỏng" : `Đã lưu · v${active?.version}`}</Tag>
                    </div>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="w-full text-xs text-muted">Mức góp dài hạn mỗi tháng</p>
                      <p className="text-[clamp(1.25rem,7cqi,1.75rem)] leading-tight font-semibold wrap-anywhere tnum">{vnd(displayPlan.plannedMonthlyVnd)}</p>
                      <PiggyReaction expression={busy ? "thinking" : planNeedsAttention ? "alert" : isPreviewMode ? "default" : "happy"} />
                    </div>
                    <div className="rounded-field bg-white/75 px-3">
                      <Values rows={[
                        ["Cần góp dài hạn để đạt mục tiêu", vnd(displayPlan.totalMonthlyRequiredVnd)],
                        ["Ngân sách dài hạn dùng để tính", vnd(displayPlan.budgetVnd)],
                      ]} />
                    </div>
                    <p className="text-xs text-muted">Đây là mức góp đều theo kế hoạch dài hạn. Mức góp riêng tháng này có thể khác khi có chi phát sinh.</p>
                    <ContributionBudget periodBudgetVnd={state.data?.periodBudgetVnd ?? cash.data?.periodBudgetVnd}
                      availableNowVnd={state.data?.withdrawalCapacity?.availableNowVnd}
                      contributedVnd={state.data?.currentPeriodContributedVnd}
                      proposal={displayPeriodProposal} />
                    {periodExtra > 0 && <div className="space-y-2">
                      <p>Còn {vnd(periodExtra)} có thể góp kỳ này. {displayPlan.skipEmergencyFund ? "Bạn đã chọn bỏ qua trích quỹ." : "Mặc định Piggy sẽ trích phần dư vào quỹ khẩn cấp khi đủ mức giao dịch tối thiểu. Bạn sẽ thấy số tiền trên phiếu trước khi xác nhận."}</p>
                      <Button variant="secondary" disabled={displayGoals.length >= 20} onClick={() => {
                        const edit = savedPlanEdit();
                        if (edit) setEditor({ ...edit, input: { ...edit.input, goals: [...edit.input.goals,
                          { goalId: newIdentifier(), title: "", targetAmountVnd: 0, horizonMonths: 12, existingSavingsVnd: 0 }] } });
                      }}>Đặt mục tiêu mới</Button>
                      <Button href="/app/debit?surplus=accelerate">Đẩy nhanh mục tiêu hiện có</Button>
                    </div>}
                    {displayPlan.feasibility.status === "OVER_BUDGET" && (
                      <Notice tone="warn"><strong>Còn thiếu {vnd(displayPlan.feasibility.gapVnd)} mỗi tháng.</strong> Bạn có thể thử một cách điều chỉnh bên dưới.</Notice>
                    )}
                    {displayPlan.feasibility.status === "NO_SURPLUS" && (
                      <Notice tone="warn">Khoản dư an toàn hiện là {vnd(0)}. <Link href="/app/cash-flow" className="font-semibold underline">Kiểm tra thu chi</Link>.</Notice>
                    )}
                    <p className="text-xs text-muted">
                      Mức rủi ro áp dụng {displayPlan.effectiveRiskLevel}/5
                      {displayPlan.riskCapReason === "EMERGENCY_FUND_INSUFFICIENT" && " · Giới hạn vì quỹ khẩn cấp chưa đủ"}
                    </p>
                  </section>

                  {displayGoals.length > 0 && unusedSurplus >= 500_000 && (
                    <Card className="space-y-2.5 border border-visor-200 bg-visor-50/70">
                      <div className="space-y-1">
                        <h3 className="text-sm font-semibold text-visor-800">
                          Còn dư {vnd(unusedSurplus)}/tháng chưa phân bổ
                        </h3>
                        <p className="text-xs leading-relaxed text-muted">
                          Bạn muốn đặt thêm mục tiêu mới hay dùng phần tiền dư này góp thêm để về đích sớm hơn?
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <Button
                          type="button"
                          size="sm"
                          variant="secondary"
                          fullWidth={false}
                          disabled={busy}
                          onClick={() =>
                            openChatWithPrompt(
                              `Mình vẫn còn dư khoảng ${unusedSurplus} VND mỗi tháng, mình muốn thêm một mục tiêu nữa: `,
                            )
                          }
                        >
                          Đặt thêm mục tiêu
                        </Button>
                        {!sharedPreview &&
                          edit &&
                          acceleratableGoal &&
                          suggestedFasterMonths !== null &&
                          suggestedFasterMonths < acceleratableGoal.horizonMonths && (
                            <Button
                              type="button"
                              size="sm"
                              fullWidth={false}
                              disabled={busy}
                              onClick={async () => {
                                const baseEdit = edit;
                                const nextGoals = baseEdit.input.goals.map((g) =>
                                  g.goalId === acceleratableGoal.goalId
                                    ? { ...g, horizonMonths: suggestedFasterMonths }
                                    : g,
                                );
                                const nextInput: SolveInput = {
                                  ...baseEdit.input,
                                  goals: nextGoals,
                                  expectedActivePlanId: activePlanId,
                                };
                                const res = await solveAction.submit(nextInput, true);
                                if (res?.status === "PREVIEW") {
                                  showStructuredPreview({
                                    origin: isPreviewMode ? baseEdit.origin : "saved",
                                    input: nextInput,
                                    plan: res,
                                  });
                                }
                              }}
                            >
                              Đẩy nhanh «{acceleratableGoal.title}» còn {suggestedFasterMonths} tháng
                            </Button>
                          )}
                      </div>
                    </Card>
                  )}

                  {isPreviewMode &&
                    appliedPhasedPlan &&
                    (!appliedPhasedSource || !visibleSource || appliedPhasedSource === visibleSource) && (
                    <Card className="space-y-3 border border-success-200 bg-success-50/50">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0 space-y-1">
                          <Tag tone="success">Lộ trình ưu tiên quỹ dự phòng đang áp dụng</Tag>
                          <p className="text-xs leading-relaxed text-ink pt-0.5">
                            {appliedPhasedPlan.summaryVi}
                          </p>
                          <p className="text-[11px] leading-relaxed text-muted">
                            Lộ trình góp theo giai đoạn đang hiển thị để bạn đối chiếu trên bản xem thử. Khi bấm Lưu kế hoạch, hệ thống sẽ lưu kỳ hạn mục tiêu mới (nếu có điều chỉnh) cùng mức góp nền hằng tháng.
                          </p>
                        </div>
                        <Button
                          type="button"
                          size="sm"
                          variant="secondary"
                          fullWidth={false}
                          onClick={() => {
                            setAppliedPhasedPlan(undefined);
                            setAppliedPhasedSource(undefined);
                          }}
                        >
                          Bỏ lộ trình phân kỳ
                        </Button>
                      </div>
                      {appliedPhasedPlan.monthlySchedule.length > 0 && (
                        <PhasedContributionChart points={appliedPhasedPlan.monthlySchedule} />
                      )}
                    </Card>
                  )}

                  {displayGoals.length > 0 && (
                    <PlanEvolutionPanel
                      key={`${active?.planId ?? "preview"}-${displayPlan.plannedMonthlyVnd}-${riskLevel}-${displayGoals.map((g) => `${g.goalId}:${g.targetAmountVnd}:${g.horizonMonths}:${g.existingSavingsVnd}`).join("|")}`}
                      planId={!localPreview && !chatSim && active ? active.planId : null}
                      goals={displayGoals}
                      riskLevel={sharedPreview ? displayPlan.effectiveRiskLevel : (edit?.input.riskLevel ?? riskLevel)}
                      displayPlan={displayPlan}
                      onRunEvolve={evolveAction.submit}
                      onRunRecalculate={recalculateAction.submit}
                      onApplySafePlan={handleApplySafePlan}
                      pending={evolveAction.pending}
                      recalcPending={recalculateAction.pending}
                      error={evolveAction.error}
                      recalcError={recalculateAction.error}
                    />
                  )}

                  {displayGoals.length > 0 && (
                    <section className="space-y-2">
                      <h3 className="px-1 text-sm font-semibold">Mục tiêu <span className="text-xs text-muted">· {displayGoals.length}</span></h3>
                      {displayGoals.map((goal) => {
                        const allocation = displayPlan.goalAllocations?.find((item) => item.goalId === goal.goalId);
                        const completion = allocation?.expectedCompletionMonth ?? displayPlan.goalProjections?.find((item) => item.goalId === goal.goalId)?.expectedCompletionMonth;
                        return <Card key={goal.goalId} className="space-y-3 border border-line">
                          <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1.5">
                            <h4 className="min-w-0 text-base leading-tight font-semibold wrap-anywhere">{goal.title}</h4>
                            <p className="ml-auto text-right">
                              <span className="block text-[11px] text-muted">Số tiền mục tiêu</span>
                              <strong className="block text-lg leading-tight whitespace-nowrap tnum">{vnd(goal.targetAmountVnd)}</strong>
                            </p>
                          </div>
                          <dl className="grid grid-cols-2 items-start gap-2 border-t border-line pt-2.5 text-xs">
                            <div><dt className="text-muted">Kỳ hạn</dt><dd className="mt-0.5 font-semibold">{goal.horizonMonths} tháng</dd></div>
                            {allocation && <div><dt className="text-muted">Góp dài hạn mỗi tháng</dt><dd className="mt-0.5 font-semibold whitespace-nowrap tnum">{vnd(allocation.plannedMonthlyVnd)}</dd></div>}
                            {completion != null && <div><dt className="text-muted">Dự kiến đạt</dt><dd className="mt-0.5 font-semibold">Tháng {completion}</dd></div>}
                            {goal.existingSavingsVnd > 0 && <div><dt className="text-muted">Vốn ban đầu</dt><dd className="mt-0.5 font-semibold whitespace-nowrap tnum">{vnd(goal.existingSavingsVnd)}</dd></div>}
                          </dl>
                        </Card>;
                      })}
                    </section>
                  )}

                    {totalEfSurplus > 0 &&
                      (maxApplyAmount > 0 || emergencyAllocation) &&
                      (displayPlan.feasibility.status === "OVER_BUDGET" || allocatedEfVnd > 0) && (
                        <PlannerDetails title="Dùng phần dư quỹ khẩn cấp">
                        <div className="space-y-2.5 text-xs leading-relaxed">
                          <div className="space-y-1">
                            <p>
                              Dư {vnd(totalEfSurplus)} so với mục tiêu quỹ. Bạn có thể thử dùng một phần làm vốn ban đầu.
                            </p>
                          </div>

                          {emergencyAllocation && (
                            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-success-200 bg-success-50 px-2.5 py-2 text-success-700">
                              <span className="min-w-0 flex-1 font-medium">{emergencyAllocation.notice}</span>
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="secondary"
                                  fullWidth={false}
                                  className="shrink-0 px-2.5 py-1 text-[11px]"
                                  disabled={allocateEfAction.pending || solveAction.pending || sendChat.pending}
                                  onClick={handleUndoEfSurplus}
                                >
                                  Hoàn tác trích quỹ
                                </Button>
                            </div>
                          )}

                          {remainingEfSurplus > 0 && eligibleEfGoals.length > 0 && selectedEfGoal && maxApplyAmount > 0 && (
                            <>
                              <label className="flex flex-col gap-1.5 font-semibold">
                                Mục tiêu nhận phần dư
                                <select value={selectedEfGoal.goalId} disabled={busy} onChange={(event) => {
                                  setSelectedEfGoalId(event.target.value);
                                  setEfAmountVnd(undefined);
                                }} className="min-h-11 w-full rounded-field border border-line bg-white px-2">
                                  {eligibleEfGoals.map((goal) => <option key={goal.goalId} value={goal.goalId}>{goal.title}</option>)}
                                </select>
                              </label>

                              <div className="space-y-1.5 rounded-lg border border-line bg-white p-2.5">
                                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                                  <span className="font-medium text-ink">Số tiền muốn trích</span>
                                  <strong className="tnum text-pink-700">{vnd(effectiveApplyAmount)}</strong>
                                </div>
                                <input
                                  type="range"
                                  aria-label="Số tiền trích từ phần dư Quỹ khẩn cấp"
                                  min={sliderMin}
                                  max={maxApplyAmount}
                                  step={sliderStep}
                                  value={effectiveApplyAmount}
                                  disabled={allocateEfAction.pending || solveAction.pending || sendChat.pending}
                                  onChange={(e) => setEfAmountVnd(Number(e.target.value))}
                                  className="w-full cursor-pointer accent-pink-600"
                                />
                                <div className="flex flex-wrap items-center justify-between gap-1 text-xs text-muted">
                                  <span className="tnum">{vnd(sliderMin)}</span>
                                  <span className="tnum">Tối đa {vnd(maxApplyAmount)}</span>
                                </div>
                                <p className="text-[11px] text-muted">
                                  Quỹ khẩn cấp còn lại sau trích:{" "}
                                  <strong className="tnum">
                                    {vnd(cash.data.emergencyFund.currentVnd - allocatedEfVnd - effectiveApplyAmount)}
                                  </strong>{" "}
                                  (tối thiểu {vnd(cash.data.emergencyFund.targetVnd)})
                                </p>
                              </div>

                              <div className="flex flex-wrap items-center gap-2">
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="secondary"
                                  fullWidth={false}
                                  className="px-3.5"
                                  disabled={
                                    allocateEfAction.pending ||
                                    solveAction.pending ||
                                    sendChat.pending ||
                                    effectiveApplyAmount <= 0
                                  }
                                  onClick={() => void handleAllocateEfSurplus()}
                                >
                                  {allocateEfAction.pending
                                    ? "Đang tính lại kế hoạch…"
                                    : `Thử dùng ${vnd(effectiveApplyAmount)}`}
                                </Button>
                                {allocatedEfVnd > 0 && (
                                  <span className="text-[11px] text-muted">
                                    Còn dư khả dụng: <strong className="tnum">{vnd(remainingEfSurplus)}</strong>
                                  </span>
                                )}
                              </div>
                            </>
                          )}
                          <ErrorNotice error={allocateEfAction.error} />
                        </div>
                        </PlannerDetails>
                      )}

                  {/* 3-OPTION TRADEOFF CARDS */}
                  {displayPlan.feasibility.status === "OVER_BUDGET" &&
                    (displayPlan.tradeoffExplanations?.length ?? 0) > 0 && (
                      <PlannerDetails title="Cách giảm khoản thiếu" open>
                        <div className="space-y-2.5">
                          {displayPlan.tradeoffExplanations?.map((item, idx) => {
                            const option = displayPlan.feasibility.options[item.optionIndex];
                            return (
                              <div key={`${item.optionIndex}-${item.optionType}`} className="rounded-field border border-line bg-canvas p-3 space-y-2">
                                <div className="flex flex-wrap items-start justify-between gap-2">
                                  <div>
                                    <span className="text-xs font-bold text-visor-700">Phương án {idx + 1}</span>
                                    <h4 className="text-sm font-semibold">{item.title}</h4>
                                  </div>
                                  {option && (option.type === "CUT_LEAKS" ? isPreviewMode && !localPreview && !sharedPreview : edit) && (
                                    <Button
                                      type="button"
                                      size="sm"
                                      fullWidth={false}
                                      variant="secondary"
                                      disabled={solveAction.pending || sendChat.pending || allocateEfAction.pending}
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
                      </PlannerDetails>
                    )}

                  {/* GOAL x BUCKET ALLOCATION MATRIX */}
                  {(displayPlan.goalAllocations?.length ?? 0) > 0 && (
                    <PlannerDetails title="Phân bổ theo mục tiêu">
                      <div className="space-y-2.5">
                        {displayPlan.goalAllocations?.map((ga) => {
                          const goalInfo = displayGoals.find((g) => g.goalId === ga.goalId);
                          return (
                            <div key={ga.goalId} className="space-y-2.5 rounded-field border border-line bg-canvas p-3">
                              <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1.5">
                                <h4 className="min-w-0 text-base leading-tight font-semibold wrap-anywhere">{ga.title}</h4>
                                <p className="ml-auto text-right">
                                  <span className="block text-[11px] text-muted">Góp mỗi tháng</span>
                                  <strong className="block text-lg leading-tight whitespace-nowrap tnum">{vnd(ga.plannedMonthlyVnd)}</strong>
                                </p>
                              </div>
                              <p className="text-xs text-muted">Mức cần góp mỗi tháng <strong className="whitespace-nowrap text-ink tnum">{vnd(ga.requiredMonthlyVnd)}</strong></p>
                              {goalInfo && goalInfo.existingSavingsVnd > 0 && (
                                <p className="text-[11px] font-medium text-visor-700">
                                  Vốn ban đầu: <strong className="tnum">{vnd(goalInfo.existingSavingsVnd)}</strong>
                                </p>
                              )}
                              <ul className="divide-y divide-line rounded-lg bg-white px-2.5">
                                {ga.buckets.map((bucket) => (
                                  <li key={bucket.productId} className="grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-2 py-2 text-xs">
                                    <span className="min-w-0 wrap-anywhere" title={bucket.productName}>{compactProductName(bucket.productId, bucket.productName)}</span>
                                    <strong className="text-right whitespace-nowrap tnum">{vnd(bucket.monthlyVnd)}</strong>
                                  </li>
                                ))}
                              </ul>
                              {ga.expectedCompletionMonth != null && (
                                <p className="text-[11px] text-muted">
                                  Dự kiến hoàn thành vào tháng thứ {ga.expectedCompletionMonth}.
                                </p>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    </PlannerDetails>
                  )}

                  {/* 6 GENERIC PRODUCT GROUPS SUMMARY + LEGAL NOTICE */}
                  {displayPlan.allocationsByProduct.length > 0 && (
                    <PlannerDetails title="Phân bổ theo nhóm sản phẩm">
                      <ul className="divide-y divide-line text-sm">
                        {displayPlan.allocationsByProduct.map((item) => (
                          <li key={item.productId} className="flex flex-wrap items-center justify-between gap-2 py-2">
                            <div className="min-w-0">
                              <span className="block font-medium">{compactProductName(item.productId, item.name)}</span>
                            </div>
                            <span className="min-w-0 font-semibold wrap-anywhere tnum">
                              {vnd(item.monthlyVnd)} · {pct(item.ratio)}
                            </span>
                          </li>
                        ))}
                      </ul>
                      <details className="text-xs text-muted">
                        <summary className="min-h-11 cursor-pointer py-3 font-semibold text-visor-700">Xem điều kiện sản phẩm</summary>
                        <ul className="space-y-1">
                          {displayPlan.allocationsByProduct.map((item) => <li key={item.productId}>{productNames[item.productId] ?? item.name}{isFundProduct(item.productId) && ` · ${FUND_PARTNER_BADGE}`}</li>)}
                        </ul>
                        {displayPlan.allocationsByProduct.some((item) => isFundProduct(item.productId)) && <p className="mt-2">Khi đầu tư thật, bạn xem bản cáo bạch và đặt lệnh ở đối tác được cấp phép.</p>}
                      </details>
                    </PlannerDetails>
                  )}

                  {/* PROJECTION CHART */}
                  {selectedPoint && (
                    <PlannerDetails title="Giá trị ước tính theo tháng">
                      <label className="block text-sm font-semibold">
                        <span className="flex flex-wrap justify-between gap-1">Tháng dự phóng <strong className="text-visor-700">{selectedPoint.month ? `Tháng ${selectedPoint.month}` : "Ban đầu"}</strong></span>
                        <input type="range" min={0} max={displayPlan.projectionSeries.length - 1} step={1}
                          value={displayPlan.projectionSeries.indexOf(selectedPoint)}
                          aria-valuetext={selectedPoint.month ? `Tháng ${selectedPoint.month}` : "Ban đầu"}
                          onChange={(event) => setSelectedMonth(displayPlan.projectionSeries[Number(event.target.value)].month)}
                          className="h-10 w-full accent-visor-700" />
                      </label>
                      <SimulationChart
                        points={displayPlan.projectionSeries}
                        selectedMonth={selectedPoint.month}
                        goalProjections={displayPlan.goalProjections}
                        onSelect={setSelectedMonth}
                      />
                      <Values
                        rows={[
                          ["Tổng gốc dự kiến", vnd(selectedPoint.principalVnd)],
                          ["Giá trị kỳ vọng", vnd(selectedPoint.expectedVnd)],
                          ["Kịch bản bất lợi", vnd(selectedPoint.pessimisticVnd)],
                        ]}
                      />
                      {(selectedPoint.goalValues?.length ?? 0) > 0 && (
                        <div className="space-y-2 rounded-field border border-line bg-canvas p-3">
                          <h4 className="text-xs font-semibold text-ink">
                            Tiến độ từng mục tiêu tại {selectedPoint.month ? `Tháng ${selectedPoint.month}` : "Ban đầu"}
                          </h4>
                          <ul className="space-y-2">
                            {selectedPoint.goalValues?.map((gv) => (
                              <li key={gv.goalId} className="space-y-1 text-xs">
                                <div className="flex flex-wrap items-baseline justify-between gap-2">
                                  <span className="font-medium text-ink">{gv.title}</span>
                                  <span className="tnum text-muted">
                                    <strong className="text-ink">{vnd(gv.accumulatedVnd)}</strong> / {vnd(gv.targetAmountVnd)} ({pct(gv.progressRatio)})
                                  </span>
                                </div>
                                <div className="h-1.5 w-full overflow-hidden rounded-full bg-visor-100">
                                  <div
                                    className="h-full rounded-full bg-visor-700 transition-all"
                                    style={{ width: `${Math.min(100, Math.round(gv.progressRatio * 100))}%` }}
                                  />
                                </div>
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                      <PlannerDetails title="Giả định dự phóng">
                        <p className="text-xs leading-relaxed text-muted">Piggy ước tính từ số vốn ban đầu, lịch góp và mức sinh lời giả định của các nhóm sản phẩm. Giá trị thực tế có thể thay đổi.</p>
                        {displayPlan.allocationsByProduct.some((item) => item.annualReturn != null) && (
                          <Values rows={displayPlan.allocationsByProduct.flatMap((item): [string, string][] => item.annualReturn == null ? [] : [[productNames[item.productId] ?? item.name, `${pct(item.annualReturn)} / năm`]])} />
                        )}
                      </PlannerDetails>
                    </PlannerDetails>
                  )}
                  {isPreviewMode && !localPreview && !sharedPreview && displayGoals.length > 0 && (
                    <PlannerDetails title="Thử điều chỉnh">
                      <p className="text-xs text-muted">Chọn một gợi ý rồi sửa nội dung trong chat trước khi gửi.</p>
                      <div className="flex flex-wrap gap-2">
                        {adjustmentOptions.map((option) => <Button key={option.label} size="sm" variant="secondary" fullWidth={false} disabled={busy} onClick={() => {
                          setEntry(option.prompt);
                          selectTab("chat");
                          requestAnimationFrame(() => inputRef.current?.focus());
                        }}>{option.label}</Button>)}
                      </div>
                    </PlannerDetails>
                  )}
                </>
              )}
            </section>
          </div>
        </>
      )}

      {combineSelection && (
        <Sheet open onClose={() => setCombineSelection(undefined)}
          label={combineSelection.includeActive ? "Thêm mục tiêu vào kế hoạch đang dùng" : "Gộp hai bản thử"}>
          <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); void previewCombinedPlan(); }}>
            <h2 className="font-semibold">{combineSelection.includeActive ? "Thêm mục tiêu vào kế hoạch đang dùng" : "Gộp hai bản thử"}</h2>
            <p className="text-sm text-muted">
              {combineSelection.includeActive
                ? "Chọn một bản thử. Piggy sẽ giữ mục tiêu đang dùng và tính chung với mục tiêu mới."
                : "Chọn hai bản thử để tính các mục tiêu trên cùng khoản dư mỗi tháng."}
            </p>
            <fieldset disabled={combineAction.pending} className="space-y-2">
              <legend className="sr-only">Chọn bản thử</legend>
              {combineOptions.map(({ id, label }) => (
                <label key={id} className="flex min-h-11 items-center gap-2 rounded-field border border-line p-2 text-sm">
                  <input type={combineSelection.includeActive ? "radio" : "checkbox"} name="combine-source"
                    checked={combineSelection.ids.includes(id)}
                    disabled={!combineSelection.includeActive && combineSelection.ids.length >= 2 && !combineSelection.ids.includes(id)}
                    onChange={(event) => {
                      const checked = event.target.checked;
                      setCombineSelection((selection) => selection && {
                        ...selection,
                        ids: selection.includeActive ? [id] : checked ? [...selection.ids, id] : selection.ids.filter((item) => item !== id),
                      });
                    }} />
                  {label}
                </label>
              ))}
            </fieldset>
            <ErrorNotice error={combineAction.error} />
            <Button type="submit" disabled={combineAction.pending || selectedCombineOptions.length !== (combineSelection.includeActive ? 1 : 2)}>
              {combineAction.pending ? "Đang tính…" : "Tính trên ngân sách chung"}
            </Button>
          </form>
        </Sheet>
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
                  {RISK_LEVELS.map((pill) => <option key={pill.level} value={pill.level}>{pill.label}</option>)}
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

      <Sheet open={aboutOpen} onClose={() => setAboutOpen(false)} label="Về trợ lý Piggy">
        <div className="space-y-3 text-xs leading-relaxed text-ink">
          <div>
            <h2 className="text-base font-semibold">Về trợ lý Piggy</h2>
            <p className="mt-1 text-muted">
              Piggy ước tính mức góp từ khoản dư, thời hạn và mức rủi ro bạn chọn.
            </p>
          </div>
          <Notice tone="info">
            Các nhóm tài sản dùng để mô phỏng. Piggy không khuyến nghị mua, bán hoặc nắm giữ mã chứng khoán cụ thể.
          </Notice>
          <p className="text-muted">
            Khi đầu tư thật, bạn xem bản cáo bạch và xác nhận lệnh tại đối tác được cấp phép.
          </p>
          <Button type="button" variant="secondary" onClick={() => setAboutOpen(false)}>
            Đã hiểu
          </Button>
        </div>
      </Sheet>
    </PlannerScreen>
  );
}
