"use client";

import { useEffect, useRef, useState } from "react";
import { BottomBar, PiggyReaction } from "@/components/piggy";
import { Button } from "@/components/ui/Button";
import { Card, Checkbox, Notice, ProgressBar, Sheet, Tag } from "@/components/ui/primitives";
import { ApiError } from "@/core/api/client";
import {
  FUND_PARTNER_BADGE,
  isFundProduct,
  plannerApi,
  productNames,
  type AdvancePeriodResponse,
  type Draft,
  type InstallmentProposal,
} from "@/core/api/planner";
import { pct, vnd } from "@/core/format";
import { useApi } from "@/core/useApi";
import { expenseHref } from "@/lib/expense-navigation";
import { ContributionBudget } from "./ContributionBudget";
import {
  compactProductName,
  ErrorNotice,
  inputClass,
  PlannerDetails,
  PlannerScreen,
  RequestStatus,
  type SessionProps,
  usePlannerAction,
  Values,
} from "./shared";

const CONCERT_SHOCK_MEMO = "CK mua ve concert";
const CONCERT_SHOCK_AMOUNT = 3_000_000;
const REPLAN_CHAT = "/app/plan?view=chat&from=spending";

const shareBarColors = [
  "bg-visor-600",
  "bg-emerald-500",
  "bg-amber-500",
  "bg-sky-500",
  "bg-rose-400",
];

function formatMonthLabel(isoMonth?: string | null) {
  if (!isoMonth) return "Kỳ hiện tại";
  const parts = isoMonth.split("-");
  if (parts.length >= 2) return `Tháng ${parts[1]}/${parts[0]}`;
  return isoMonth;
}

function BeforeAfterProposalCard({
  proposal,
  currentPeriod,
  selected,
  onSelectForPeriod,
  onClearSelection,
}: {
  proposal: InstallmentProposal;
  currentPeriod: number;
  selected: boolean;
  onSelectForPeriod: () => void;
  onClearSelection: () => void;
}) {
  return (
    <Card className="space-y-3 border-2 border-visor-300 bg-visor-50/40 p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h3 className="text-sm font-semibold">Đề xuất góp kỳ {currentPeriod}</h3>
        <Tag tone={selected ? "success" : "info"}>
          {selected ? "Đã chọn" : "Bản xem thử"}
        </Tag>
      </div>

      {proposal.impactSummary && (
        <Notice tone="info" className="text-xs leading-relaxed">
          {proposal.impactSummary}
        </Notice>
      )}

      <div className="rounded-field border border-line bg-white px-3">
        <Values rows={[
          ["Mức góp dài hạn mỗi tháng", vnd(proposal.previousTotalVnd)],
          ["Đề xuất chỉ cho kỳ này", vnd(proposal.proposedTotalVnd)],
        ]} />
      </div>

      <div className="space-y-2">
        {proposal.changes.map((c) => {
          const delta = c.deltaVnd ?? c.proposedVnd - c.previousVnd;
          return (
            <div
              key={c.goalId}
              className={`space-y-1.5 rounded-xl border border-line p-3 text-xs ${
                c.isProtected ? "bg-emerald-50/50" : "bg-white"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-1.5">
                <span className="min-w-0 font-semibold wrap-anywhere text-ink">{c.title}</span>
                {c.isProtected && (
                  <Tag tone={delta >= 0 ? "success" : "info"}>
                    {delta >= 0 ? "Bảo vệ 100%" : "Ưu tiên tối đa"}
                  </Tag>
                )}
              </div>
              {c.impactNote && (
                <p className="text-[11px] leading-relaxed text-muted">{c.impactNote}</p>
              )}
              <div className="rounded-field bg-canvas px-2.5">
                <Values rows={[
                  ["Trước", vnd(c.previousVnd)],
                  ["Sau", vnd(c.proposedVnd)],
                  ["Thay đổi", delta === 0 ? "Giữ nguyên" : vnd(delta)],
                ]} />
              </div>
            </div>
          );
        })}
      </div>

      <div className="flex flex-wrap gap-2">
        {proposal.proposedTotalVnd > 0 && (
          selected ? (
            <Button size="sm" variant="secondary" fullWidth={false} className="px-4" onClick={onClearSelection}>
              Bỏ chọn phương án này
            </Button>
          ) : (
            <Button size="sm" fullWidth={false} className="px-4" onClick={onSelectForPeriod}>
              Chọn mức góp kỳ {currentPeriod}
            </Button>
          )
        )}
        <Button size="sm" variant="secondary" fullWidth={false} href={REPLAN_CHAT}>Trao đổi về các kỳ sau</Button>
      </div>
    </Card>
  );
}

export function ExecutionDashboard({ sessionId }: SessionProps) {
  const api = plannerApi(sessionId);
  const state = useApi(() => api.state(true), [sessionId]);
  const draftKey = `piggy.planner.confirmed-draft:${sessionId}`;
  const [submittedDraft, setSubmittedDraft] = useState<Draft | null>(() => {
    try {
      return JSON.parse(sessionStorage.getItem(draftKey) ?? "null") as Draft | null;
    } catch {
      return null;
    }
  });
  const [reviewDraft, setReviewDraft] = useState<Draft | null>(null);
  const [receipt, setReceipt] = useState<Awaited<ReturnType<typeof api.execute>>>();
  const receiptHeading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (receipt) receiptHeading.current?.focus();
  }, [receipt]);

  const [selectedProposalId, setSelectedProposalId] = useState<string | null>(null);
  const [advanceBanner, setAdvanceBanner] = useState<AdvancePeriodResponse | null>(null);
  const [simulatedNotice, setSimulatedNotice] = useState<string>();

  // Sandbox shock transaction state
  const [direction, setDirection] = useState<"OUTFLOW" | "INFLOW">("OUTFLOW");
  const [shockAmount, setShockAmount] = useState("3000000");
  const [shockMemo, setShockMemo] = useState(CONCERT_SHOCK_MEMO);
  const [shockOneOff, setShockOneOff] = useState(true);

  const [surplusMode, setSurplusMode] = useState<"accelerate" | "reserve">(() =>
    typeof window !== "undefined" && new URLSearchParams(window.location.search).get("surplus") === "accelerate" ? "accelerate" : "reserve");
  const prepareAction = usePlannerAction(async (planId: string, proposalId?: string) => {
    try {
      const draft = await api.draft(planId, proposalId, surplusMode);
      setReviewDraft(draft);
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) state.reload();
      throw error;
    }
  });

  const executeAction = usePlannerAction(async (draft: Draft) => {
    sessionStorage.setItem(draftKey, JSON.stringify(draft));
    setSubmittedDraft(draft);
    try {
      const receipt = await api.execute(draft);
      setReceipt(receipt);
      setReviewDraft(null);
      setAdvanceBanner(null);
      setSelectedProposalId(null);
      state.reload();
      return receipt;
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        sessionStorage.removeItem(draftKey);
        setSubmittedDraft(null);
        setReviewDraft(null);
        state.reload();
      }
      throw err;
    }
  });

  const advanceAction = usePlannerAction(async () => {
    const res = await api.advancePeriod();
    setAdvanceBanner(res);
    setSurplusMode("reserve");
    window.history.replaceState(null, "", window.location.pathname);
    setSimulatedNotice(undefined);
    setReceipt(undefined);
    sessionStorage.removeItem(draftKey);
    setSubmittedDraft(null);
    setSelectedProposalId(null);
    state.reload();
    return res;
  });

  const simulateAction = usePlannerAction(
    async (dir: "INFLOW" | "OUTFLOW", amountVnd: number, memo: string, oneOff?: boolean) => {
      const res = await api.simulate(dir, amountVnd, memo, oneOff);
      setSelectedProposalId(null);
      setSimulatedNotice(`Đã ghi ${dir === "OUTFLOW" ? "khoản chi" : "khoản thu"} ${vnd(amountVnd)} vào ví mô phỏng.`);
      state.reload();
      return res;
    },
  );

  if ((state.loading && !state.data) || state.error) {
    return (
      <PlannerScreen title="Góp tiền" back="/app/plan?view=plan">
        <RequestStatus loading={state.loading} error={state.error} retry={state.reload} />
      </PlannerScreen>
    );
  }

  if (!state.data) {
    return (
      <PlannerScreen title="Góp tiền" back="/app/plan?view=plan">
        <Notice tone="info">Chọn nguồn thu chi để bắt đầu lập kế hoạch.</Notice>
        <Button href="/app/data-source">Chọn nguồn thu chi</Button>
      </PlannerScreen>
    );
  }

  const data = state.data;
  const active = data.activePlan;

  if (!active) {
    return (
      <PlannerScreen title="Góp tiền" back="/app/plan?view=plan">
        <Notice tone="info">Bạn cần lưu kế hoạch trước khi góp.</Notice>
        <Button variant="secondary" href={expenseHref("contribution")}>Kiểm tra khoản chi gấp</Button>
        <Button href="/app/plan">Lập kế hoạch</Button>
      </PlannerScreen>
    );
  }

  const currentPeriod = data.currentPeriod ?? 1;
  const executedPeriods = data.executedPeriods ?? 0;
  const contributedVnd = data.currentPeriodContributedVnd ?? 0;
  const postContributionSpending = data.postContributionSpendingVnd ?? 0;
  const isDraft = active.status === "DRAFT" && postContributionSpending === 0;
  const periodBudget = data.periodBudgetVnd;
  const budgetOverrun = periodBudget == null ? 0 : Math.max(0, contributedVnd - periodBudget);
  const cap = data.withdrawalCapacity;
  const availableNowVnd = cap?.availableNowVnd;

  const activeProposal = isDraft && data.installmentProposal?.planId === active.planId
    ? data.installmentProposal : null;

  const isProposalSelected =
    Boolean(selectedProposalId) && activeProposal?.proposalId === selectedProposalId;

  const plannedTotalVnd = isProposalSelected && activeProposal
    ? activeProposal.proposedTotalVnd
    : active.simulation.plannedMonthlyVnd;
  const followsStressSchedule = active.simulation.stressScheduleMonth != null;
  const scheduledSkip = followsStressSchedule && plannedTotalVnd === 0;

  const scenarioAvailableVnd = activeProposal?.availableNowVnd ?? availableNowVnd;
  const canFundReserve = !active.simulation.skipEmergencyFund && Math.min(availableNowVnd ?? data.walletBalanceVnd, active.simulation.budgetVnd) > 0;
  const hasShortage = isDraft && scenarioAvailableVnd != null && plannedTotalVnd > scenarioAvailableVnd;
  const needsCapacity = isDraft && scenarioAvailableVnd == null;
  const savedDraft = submittedDraft?.planId === active.planId && submittedDraft.planVersion === active.version ? submittedDraft : null;
  const uncertain = savedDraft && !receipt && isDraft;
  const networkUncertain = executeAction.error instanceof ApiError && executeAction.error.status === 0;
  const busy = state.loading || prepareAction.pending || executeAction.pending || advanceAction.pending || simulateAction.pending;

  const goalProgress = data.goalProgress ?? [];
  const bucketBreakdowns = data.bucketBreakdowns ?? [];
  const isEmergencyOnlyBucket = (bucket: (typeof bucketBreakdowns)[number]) =>
    bucket.productId === "TUI_THAN_TAI" &&
    bucket.goalShares.length > 0 &&
    bucket.goalShares.every(
      (s) => s.goalId === "__emergency_fund__" || s.title.toLowerCase().includes("quỹ khẩn cấp"),
    );
  const goalBuckets = bucketBreakdowns.filter((b) => !isEmergencyOnlyBucket(b));
  const reserveBuckets = bucketBreakdowns.filter((b) => isEmergencyOnlyBucket(b));

  const handleCustomSimulate = (event: React.FormEvent) => {
    event.preventDefault();
    const numericAmount = Number(shockAmount.replace(/[^\d]/g, ""));
    if (!Number.isSafeInteger(numericAmount) || numericAmount <= 0 || !shockMemo.trim()) return;
    void simulateAction.submit(direction, numericAmount, shockMemo.trim(), direction === "OUTFLOW" ? shockOneOff : undefined);
  };

  return (
    <PlannerScreen
      key={currentPeriod}
      title="Góp tiền"
      subtitle={`Kỳ ${currentPeriod} · ${formatMonthLabel(data.simulatedMonth)}`}
      back="/app/plan?view=plan"
      footer={
        <BottomBar>
          {uncertain ? (
            <Button
              disabled={busy}
              onClick={() => void executeAction.submit(savedDraft)}
            >
              {executeAction.pending ? "Đang kiểm tra kết quả…" : "Kiểm tra kết quả góp"}
            </Button>
          ) : isDraft && scheduledSkip ? (
            <Button disabled={busy} onClick={() => void advanceAction.submit()}>
              {advanceAction.pending ? "Đang chuyển kỳ…" : "Mô phỏng kỳ tiếp theo"}
            </Button>
          ) : isDraft ? (
            needsCapacity ? (
              <Button href="/app/cash-flow?view=schedule&from=contribution" variant="secondary">Kiểm tra lịch thu chi</Button>
            ) : hasShortage || (plannedTotalVnd === 0 && !canFundReserve) ? (
              <div className="flex flex-wrap gap-2">
                <Button href="/app/plan?view=plan" variant="secondary">Xem lại kế hoạch</Button>
                {periodBudget != null && periodBudget < active.simulation.plannedMonthlyVnd && (
                  <Button disabled={busy} onClick={() => void advanceAction.submit()}>
                    {advanceAction.pending ? "Đang chuyển kỳ…" : "Mô phỏng kỳ tiếp theo"}
                  </Button>
                )}
              </div>
            ) : (
              <Button disabled={busy} onClick={() => void prepareAction.submit(active.planId, isProposalSelected ? activeProposal?.proposalId : undefined)}>
                {prepareAction.pending ? "Đang tạo phiếu…" : "Xem phiếu góp"}
              </Button>
            )
          ) : (
            <Button disabled={busy} onClick={() => void advanceAction.submit()}>
              {advanceAction.pending ? "Đang chuyển kỳ…" : "Mô phỏng kỳ tiếp theo"}
            </Button>
          )}
        </BottomBar>
      }
    >
      <ErrorNotice
        error={
          prepareAction.error ||
          (!reviewDraft && executeAction.error) ||
          advanceAction.error ||
          simulateAction.error
        }
      />

      {advanceBanner && (
        <Notice tone="info" role="status">
          <strong>Đã sang kỳ {advanceBanner.currentPeriod}</strong>
          <ul>{advanceBanner.movements?.map(m => <li key={m.transactionId}>{m.label}: {m.direction === "INFLOW" ? "+" : "−"}{vnd(m.amountVnd)}</li>)}</ul>
          Số dư ví sau thu chi: {vnd(advanceBanner.newWalletBalanceVnd)}.
        </Notice>
      )}
      {postContributionSpending > 0 && (
        <Notice tone={budgetOverrun > 0 ? "warn" : "info"} className="space-y-2">
          <p><strong>Đã ghi nhận {vnd(postContributionSpending)} chi phát sinh sau khi góp kỳ {currentPeriod}.</strong></p>
          <p>{budgetOverrun > 0
            ? `Số đã góp vượt ngân sách góp sau phát sinh ${vnd(budgetOverrun)}. Khoản đã góp vẫn được giữ trong các mục tiêu.`
            : "Khoản đã góp vẫn được giữ trong các mục tiêu. Bạn có thể nhờ Piggy xem lại các kỳ sau."}</p>
          <Button href={REPLAN_CHAT} size="sm" variant="secondary" fullWidth={false}>Trao đổi với Piggy</Button>
        </Notice>
      )}

      <Card tone="pink" className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">{isDraft ? (isProposalSelected ? "Mức góp đã chọn cho kỳ này" : "Có thể góp kỳ này") : "Đã góp kỳ này"}</h2>
          <Tag tone="white">Ví mô phỏng</Tag>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-[clamp(1.25rem,7cqi,1.75rem)] leading-tight font-semibold wrap-anywhere tnum">{isDraft ? (isProposalSelected ? vnd(plannedTotalVnd) : scenarioAvailableVnd == null ? "Chưa có ước tính" : vnd(scenarioAvailableVnd)) : vnd(contributedVnd)}</p>
          {!receipt && <PiggyReaction expression={busy || uncertain ? "thinking" : hasShortage ? "alert" : !isDraft ? "happy" : "default"} />}
        </div>
        {isDraft && (
          <Values rows={[[followsStressSchedule && !isProposalSelected ? "Mức góp theo lịch đã lưu" : "Mức góp dự kiến", vnd(plannedTotalVnd)]]} />
        )}
        {isDraft ? <>
            <ContributionBudget periodBudgetVnd={periodBudget} availableNowVnd={availableNowVnd}
              contributedVnd={contributedVnd} proposal={activeProposal} />
            {!followsStressSchedule && !activeProposal && availableNowVnd != null && Math.min(availableNowVnd, active.simulation.budgetVnd) > plannedTotalVnd && (
              <label className="block space-y-1 text-sm">Dùng tiền dư kỳ này
                <select className={inputClass} value={surplusMode} onChange={event => setSurplusMode(event.target.value === "accelerate" ? "accelerate" : "reserve")}>
                  <option value="reserve">{active.simulation.skipEmergencyFund ? "Giữ trong ví" : "Góp vào quỹ khẩn cấp"}</option>
                  <option value="accelerate">Chia đều để đẩy nhanh các mục tiêu</option>
                </select>
              </label>
            )}
            {isProposalSelected && activeProposal && (
              <p className="text-xs text-muted">Đang dùng mức góp đã điều chỉnh cho kỳ này.</p>
            )}
            {uncertain ? (
              <Notice tone="info">Bạn đã xác nhận phiếu góp. Kiểm tra kết quả để biết số tiền đã ghi vào ví.</Notice>
            ) : needsCapacity ? (
              <p className="text-xs text-muted">Kiểm tra lịch thu chi để biết có thể góp bao nhiêu.</p>
            ) : hasShortage ? (
              <Notice tone="warn" className="space-y-2 text-xs">
                <p><strong>{activeProposal?.budgetContext?.additionalPlannedExpenseVnd ? "Sau chi dự kiến, kỳ này" : "Kỳ này"} còn thiếu {vnd(plannedTotalVnd - (scenarioAvailableVnd ?? 0))} so với mức góp dài hạn.</strong> Bạn có thể chọn mức góp phù hợp hoặc xem lại kế hoạch.</p>
                <div className="flex flex-wrap gap-2">
                  {activeProposal && activeProposal.proposedTotalVnd > 0 && (
                    <Button
                      type="button"
                      size="sm"
                      fullWidth={false}
                      className="px-3.5"
                      disabled={busy}
                      onClick={() => setSelectedProposalId(activeProposal.proposalId)}
                    >
                      Dùng mức {vnd(activeProposal.proposedTotalVnd)}
                    </Button>
                  )}
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    fullWidth={false}
                    className="px-3.5"
                    disabled={busy}
                    href={REPLAN_CHAT}
                  >
                    Trao đổi với Piggy
                  </Button>
                </div>
              </Notice>
            ) : plannedTotalVnd === 0 ? (
              <Notice tone="info">{scheduledSkip ? "Lịch đã lưu bỏ qua kỳ góp này. Bạn có thể sang kỳ tiếp theo." : `Mức góp kỳ này là ${vnd(0)}.`}</Notice>
            ) : (
              <p className="text-xs text-success-700">{activeProposal?.budgetContext?.additionalPlannedExpenseVnd ? "Mức góp này nằm trong số còn lại sau chi dự kiến." : "Đủ tiền để góp kỳ này."}</p>
            )}
        </> : <p className="text-xs text-muted">Đã góp {executedPeriods} kỳ</p>}
      </Card>

      {receipt ? (
        <Card className="piggy-panel-enter space-y-2 border border-pink-200 bg-[linear-gradient(155deg,var(--color-pink-25),white_65%)]">
          <div className="flex items-center gap-3">
            <PiggyReaction expression="happy" size={56} />
            <h2 ref={receiptHeading} tabIndex={-1} className="min-w-0 text-sm font-semibold text-success-700">Đã góp kỳ {currentPeriod} trên ví mô phỏng</h2>
          </div>
          <PlannerDetails title="Chi tiết biên nhận">
            <Values rows={[["Số dư ví sau khi góp", vnd(receipt.newWalletBalanceVnd)]]} />
            <p className="text-xs break-all text-muted">Mã phiếu {receipt.draftId}</p>
            <ul className="divide-y divide-line">
              {receipt.transactions.map((tx) => (
                <li key={tx.transactionId} className="py-2">
                  <Values rows={[[productNames[tx.productId] ?? tx.productId, vnd(tx.amountVnd)]]} />
                  <p className="text-xs break-all text-muted">Mã giao dịch {tx.transactionId}</p>
                </li>
              ))}
            </ul>
          </PlannerDetails>
        </Card>
      ) : !isDraft && savedDraft && (
        <Button size="sm" variant="secondary" disabled={busy} onClick={() => void executeAction.submit(savedDraft)}>
          {executeAction.pending ? "Đang tải biên nhận…" : "Tải lại biên nhận"}
        </Button>
      )}

      <PlannerDetails title="Tiến độ mục tiêu">
        {goalProgress.length ? goalProgress.map((goal) => (
          <section key={goal.goalId} className="space-y-2 rounded-field border border-line p-3">
            <div className="flex items-start justify-between gap-2">
              <h3 className="min-w-0 text-sm font-semibold wrap-anywhere">{goal.title}</h3>
              <Tag tone={goal.progressRatio >= 1 ? "success" : "info"}>{pct(Math.min(1, goal.progressRatio))}</Tag>
            </div>
            <ProgressBar value={Math.min(1, goal.progressRatio)} />
            <p className="text-xs text-muted">
              <strong className="text-ink tnum">{vnd(goal.totalFundedVnd)}</strong> / {vnd(goal.targetAmountVnd)}
            </p>
            <details className="text-xs text-muted">
              <summary className="min-h-11 cursor-pointer py-3 font-semibold text-visor-700">Mức góp và phân bổ</summary>
              <Values rows={[
                [followsStressSchedule ? "Mức góp theo lịch" : "Góp dài hạn mỗi tháng", vnd(goal.plannedMonthlyVnd)],
                ["Thời hạn mục tiêu", `${goal.horizonMonths} tháng`],
                ...(goal.expectedCompletionMonth != null ? [["Dự kiến đạt", `Tháng ${goal.expectedCompletionMonth}`] as [string, string]] : []),
                ...goal.buckets.map((bucket): [string, string] => [bucket.productName, vnd(bucket.balanceVnd)]),
              ]} />
            </details>
          </section>
        )) : <Notice tone="info">Tiến độ sẽ cập nhật sau khi bạn góp trên ví mô phỏng.</Notice>}
      </PlannerDetails>

      <PlannerDetails title="Số dư theo nhóm">
        {!goalBuckets.length && <p className="text-xs text-muted">Chưa có khoản góp cho các mục tiêu.</p>}
        {goalBuckets.map((bucket) => (
          <section key={bucket.productId} className="space-y-2 rounded-field border border-line p-3">
            <div className="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-1">
              <h3 className="min-w-0 text-sm font-semibold wrap-anywhere">{compactProductName(bucket.productId, bucket.name)}</h3>
              <strong className="text-sm tnum">{vnd(bucket.totalBalanceVnd)}</strong>
            </div>
            {bucket.totalBalanceVnd > 0 && bucket.goalShares.length > 0 && (
              <div aria-hidden="true" className="flex h-1.5 overflow-hidden rounded-full bg-line">
                {bucket.goalShares.map((share, index) => (
                  <span key={share.goalId} className={shareBarColors[index % shareBarColors.length]}
                    style={{ width: `${share.balanceVnd / bucket.totalBalanceVnd * 100}%` }} />
                ))}
              </div>
            )}
            <details className="text-xs text-muted">
              <summary className="min-h-11 cursor-pointer py-3 font-semibold text-visor-700">Chi tiết số dư</summary>
              <Values rows={bucket.goalShares.map((share) => [
                share.title,
                `${vnd(share.balanceVnd)} (${pct(bucket.totalBalanceVnd ? share.balanceVnd / bucket.totalBalanceVnd : 0)})`,
              ])} />
              <p className="mt-1 font-medium">{bucket.name}</p>
              {bucket.isFundGroup && <p>{FUND_PARTNER_BADGE}</p>}
              {bucket.partnerHandoffNote && <p className="mt-1">{bucket.partnerHandoffNote}</p>}
            </details>
          </section>
        ))}
        {reserveBuckets.length > 0 && (
          <div className="border-t border-line pt-2">
            <h3 className="text-sm font-semibold">Quỹ khẩn cấp</h3>
            {reserveBuckets.map((bucket) => <details key={bucket.productId} className="text-xs text-muted">
              <summary className="min-h-11 cursor-pointer py-3 font-semibold text-visor-700">
                {compactProductName(bucket.productId, bucket.name)} · {vnd(bucket.totalBalanceVnd)}
              </summary>
              <p>{bucket.name}</p>
              {bucket.partnerHandoffNote && <p>{bucket.partnerHandoffNote}</p>}
            </details>)}
          </div>
        )}
      </PlannerDetails>

      <Button variant="secondary" size="sm" href={expenseHref("contribution")}>Kiểm tra khoản chi gấp</Button>
      <PlannerDetails title="Mô phỏng thu chi phát sinh">
        {!isDraft && (
          <Notice tone="info">Kỳ {currentPeriod} đã góp. Khoản chi phát sinh sẽ làm giảm số dư ví mô phỏng. Bạn có thể xem lại kế hoạch cho các kỳ sau trong chat.</Notice>
        )}

        <div className="grid gap-4">
          {/* Sandbox Shock Tx */}
          <form onSubmit={handleCustomSimulate} className="space-y-3 rounded-xl border border-line bg-bg/50 p-3">
            <h3 className="text-sm font-semibold">Thêm giao dịch mô phỏng</h3>

            <button
              type="button"
              disabled={busy || !!uncertain}
              onClick={() => {
                setDirection("OUTFLOW");
                setShockAmount(String(CONCERT_SHOCK_AMOUNT));
                setShockMemo(CONCERT_SHOCK_MEMO);
                setShockOneOff(true);
                void simulateAction.submit("OUTFLOW", CONCERT_SHOCK_AMOUNT, CONCERT_SHOCK_MEMO, true);
              }}
              className="min-h-11 w-full rounded-field border border-visor-200 bg-visor-50 px-3 py-2 text-left text-xs font-semibold hover:bg-visor-200 disabled:opacity-60"
            >
              Thử chi một lần {vnd(CONCERT_SHOCK_AMOUNT)} mua vé concert
            </button>

            <div className="grid grid-cols-2 gap-2 [&>*]:min-w-0">
              <select
                aria-label="Loại giao dịch"
                value={direction}
                onChange={(e) => setDirection(e.target.value as "OUTFLOW" | "INFLOW")}
                className={inputClass}
              >
                <option value="OUTFLOW">Chi tiền (-)</option>
                <option value="INFLOW">Nhận tiền (+)</option>
              </select>
              <input
                aria-label="Số tiền phát sinh"
                inputMode="numeric"
                value={shockAmount}
                onChange={(e) => setShockAmount(e.target.value)}
                placeholder="3000000"
                className={inputClass}
              />
            </div>

            <input
              aria-label="Nội dung giao dịch"
              value={shockMemo}
              onChange={(e) => setShockMemo(e.target.value)}
              placeholder="Ví dụ: CK mua ve concert"
              className={inputClass}
            />

            {direction === "OUTFLOW" && <Checkbox checked={shockOneOff} onChange={setShockOneOff}>
              <span className="text-xs text-muted">
                Khoản chi một lần
              </span>
            </Checkbox>}

            <Button type="submit" size="sm" variant="secondary" disabled={busy || !!uncertain}>
              {simulateAction.pending ? "Đang ghi…" : "Ghi vào ví mô phỏng"}
            </Button>
            {simulatedNotice && <Notice tone={budgetOverrun > 0 ? "warn" : "success"} role="status">
              {simulatedNotice}{budgetOverrun > 0 && ` Số đã góp vượt ngân sách kỳ này ${vnd(budgetOverrun)}.`}
            </Notice>}
          </form>

          <Button href={REPLAN_CHAT} size="sm" variant="ghost">Mở chat để xem lại kế hoạch</Button>
        </div>
      </PlannerDetails>

        {activeProposal && !uncertain && (
          <BeforeAfterProposalCard
            proposal={activeProposal}
            currentPeriod={currentPeriod}
            selected={isProposalSelected}
            onSelectForPeriod={() => setSelectedProposalId(activeProposal.proposalId)}
            onClearSelection={() => setSelectedProposalId(null)}
          />
        )}

      <Sheet open={!!reviewDraft} onClose={() => { if (!executeAction.pending) setReviewDraft(null); }} label={`Phiếu góp kỳ ${currentPeriod}`}>
        {reviewDraft && (
          <div className="space-y-3">
            <div>
              <h2 className="text-lg font-semibold">Phiếu góp kỳ {currentPeriod}</h2>
              <p className="text-sm text-muted">Khoản này sẽ được trích từ ví mô phỏng.</p>
            </div>
            <p className="text-[clamp(1.25rem,7cqi,1.75rem)] leading-tight font-semibold wrap-anywhere tnum">{vnd(reviewDraft.totalVnd)}</p>
            {!!reviewDraft.extraAllocations?.length && <div>
              <p className="font-semibold">Phân bổ tiền dư kỳ này</p>
              <Values rows={reviewDraft.extraAllocations.map(a => [a.title, vnd(a.amountVnd)])} />
            </div>}
            <Values rows={reviewDraft.transfers.map((transfer) => [productNames[transfer.productId] ?? transfer.productId, vnd(transfer.amountVnd)])} />
            {reviewDraft.transfers.some((transfer) => isFundProduct(transfer.productId)) && (
              <p className="text-xs text-muted">{FUND_PARTNER_BADGE}</p>
            )}
            {availableNowVnd != null && (
              <Values rows={[["Còn có thể góp sau lần này", vnd(Math.max(0, availableNowVnd - reviewDraft.totalVnd))]]} />
            )}
            {networkUncertain ? (
              <Notice tone="warn" role="alert">Chưa nhận được kết quả. Bạn có thể kiểm tra lại bằng phiếu này.</Notice>
            ) : <ErrorNotice error={executeAction.error} />}
            <Button disabled={executeAction.pending} onClick={() => void executeAction.submit(reviewDraft)}>
              {executeAction.pending ? "Đang kiểm tra kết quả…" : networkUncertain ? "Kiểm tra kết quả góp" : `Xác nhận góp ${vnd(reviewDraft.totalVnd)}`}
            </Button>
          </div>
        )}
      </Sheet>
    </PlannerScreen>
  );
}
