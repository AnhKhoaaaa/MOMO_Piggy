"use client";

import { useState } from "react";
import { AiBubble, BottomBar, Mascot, UserBubble } from "@/components/piggy";
import { Button } from "@/components/ui/Button";
import { Card, Checkbox, KV, Notice, ProgressBar, Tag } from "@/components/ui/primitives";
import { ApiError } from "@/core/api/client";
import {
  FUND_PARTNER_BADGE,
  isFundProduct,
  plannerApi,
  type AdvancePeriodResponse,
  type InstallmentProposal,
  type PlanningResult,
  type PlannerTrace,
} from "@/core/api/planner";
import { pct, vnd } from "@/core/format";
import { useApi } from "@/core/useApi";
import {
  ErrorNotice,
  inputClass,
  PlannerScreen,
  PlannerTraceDetails,
  RequestStatus,
  type SessionProps,
  usePlannerAction,
  Values,
} from "./shared";

const CONCERT_SHOCK_MEMO = "CK mua ve concert";
const CONCERT_SHOCK_AMOUNT = 3_000_000;
const REPLAN_PRESET_PROMPT =
  "Tháng này mình phát sinh thêm 3 triệu tiền chi tiêu. Đừng làm ảnh hưởng mục tiêu đi Nhật nhé.";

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
  isDraft,
  selected,
  onSelectForPeriod,
  onClearSelection,
  onApplyV2,
  applyingV2,
}: {
  proposal: InstallmentProposal;
  currentPeriod: number;
  isDraft: boolean;
  selected: boolean;
  onSelectForPeriod: () => void;
  onClearSelection: () => void;
  onApplyV2: () => void;
  applyingV2: boolean;
}) {
  return (
    <Card className="space-y-3 border-2 border-visor-300 bg-visor-50/40 p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="text-[11px] font-bold uppercase tracking-wider text-visor-700">
            Phương án AI điều chỉnh kỳ đóng góp
          </p>
          <p className="mt-0.5 text-sm font-bold text-ink">
            So sánh Trước vs. Sau ({formatMonthLabel(proposal.month)})
          </p>
        </div>
        <Tag tone={selected ? "success" : "info"}>
          {selected ? `Đã chọn cho Kỳ ${currentPeriod}` : "Chờ xác nhận"}
        </Tag>
      </div>

      {proposal.impactSummary && (
        <Notice tone="info" className="text-xs leading-relaxed">
          {proposal.impactSummary}
        </Notice>
      )}

      <div className="grid grid-cols-3 gap-2 rounded-xl border border-line bg-white p-3 text-xs">
        <div>
          <p className="text-muted">Trước biến cố</p>
          <p className="mt-0.5 font-bold text-ink">{vnd(proposal.previousTotalVnd)}</p>
        </div>
        <div>
          <p className="text-muted">Đề xuất kỳ này</p>
          <p className="mt-0.5 font-bold text-visor-700">{vnd(proposal.proposedTotalVnd)}</p>
        </div>
        <div>
          <p className="text-muted">Khả dụng ví</p>
          <p className="mt-0.5 font-bold text-ink">{vnd(proposal.availableNowVnd)}</p>
        </div>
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
                <span className="font-semibold text-ink">{c.title}</span>
                {c.isProtected && (
                  <Tag tone={delta >= 0 ? "success" : "info"}>
                    {delta >= 0 ? "Bảo vệ 100%" : "Ưu tiên tối đa"}
                  </Tag>
                )}
              </div>
              {c.impactNote && (
                <p className="text-[11px] leading-relaxed text-muted">{c.impactNote}</p>
              )}
              <div className="grid grid-cols-3 gap-1.5 rounded-lg bg-canvas/80 px-2.5 py-2 text-[11px]">
                <div>
                  <span className="block text-muted">Trước</span>
                  <span className="tnum font-medium text-ink whitespace-nowrap">{vnd(c.previousVnd)}</span>
                </div>
                <div>
                  <span className="block text-muted">Sau</span>
                  <strong className="tnum text-ink whitespace-nowrap">{vnd(c.proposedVnd)}</strong>
                </div>
                <div className="text-right">
                  <span className="block text-muted">Thay đổi</span>
                  <strong
                    className={`tnum whitespace-nowrap ${
                      delta === 0 ? "text-emerald-700" : delta < 0 ? "text-amber-700" : "text-emerald-700"
                    }`}
                  >
                    {delta === 0 ? "Giữ nguyên" : vnd(delta)}
                  </strong>
                </div>
              </div>
            </div>
          );
        })}
      </div>

      <div className="flex flex-wrap gap-2">
        {isDraft && (
          selected ? (
            <Button size="sm" variant="secondary" fullWidth={false} className="px-4" onClick={onClearSelection}>
              Bỏ chọn phương án này
            </Button>
          ) : (
            <Button size="sm" fullWidth={false} className="px-4" onClick={onSelectForPeriod}>
              Áp dụng điều chỉnh cho Kỳ {currentPeriod}
            </Button>
          )
        )}
        <Button
          size="sm"
          variant="secondary"
          fullWidth={false}
          className="px-4"
          disabled={applyingV2}
          onClick={onApplyV2}
        >
          {applyingV2 ? "Đang cập nhật v2..." : "Cập nhật kế hoạch v2 (các tháng sau)"}
        </Button>
      </div>
    </Card>
  );
}

export function ExecutionDashboard({ sessionId }: SessionProps) {
  const api = plannerApi(sessionId);
  const state = useApi(() => api.state(true), [sessionId]);

  const [selectedProposalId, setSelectedProposalId] = useState<string | null>(null);
  const [liveProposal, setLiveProposal] = useState<InstallmentProposal | null>(null);
  const [receiptBanner, setReceiptBanner] = useState<string | null>(null);
  const [advanceBanner, setAdvanceBanner] = useState<AdvancePeriodResponse | null>(null);
  const [replanExplanation, setReplanExplanation] = useState<string | null>(null);
  const [replanTrace, setReplanTrace] = useState<PlannerTrace | null>(null);
  const [v2Notice, setV2Notice] = useState<string | null>(null);

  // Sandbox shock transaction state
  const [direction, setDirection] = useState<"OUTFLOW" | "INFLOW">("OUTFLOW");
  const [shockAmount, setShockAmount] = useState("3000000");
  const [shockMemo, setShockMemo] = useState(CONCERT_SHOCK_MEMO);
  const [shockOneOff, setShockOneOff] = useState(true);

  // AI replan chat state (multi-turn inside Step 4)
  const [replanText, setReplanText] = useState(REPLAN_PRESET_PROMPT);
  const [replanMessages, setReplanMessages] = useState<
    { role: "USER" | "ASSISTANT"; text: string; trace?: PlannerTrace | null }[]
  >([]);

  const executeAction = usePlannerAction(async (planId: string, proposalId?: string | null) => {
    try {
      const draft = await api.draft(planId, proposalId ?? undefined);
      const receipt = await api.execute(draft);
      setReceiptBanner(
        `Đã thực thi ${vnd(receipt.debitedWalletVnd)} vào các kênh tích lũy mô phỏng. Số dư ví còn ${vnd(receipt.newWalletBalanceVnd)}.`,
      );
      setAdvanceBanner(null);
      setSelectedProposalId(null);
      setLiveProposal(null);
      state.reload();
      return receipt;
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        state.reload();
      }
      throw err;
    }
  });

  const advanceAction = usePlannerAction(async () => {
    const res = await api.advancePeriod();
    setAdvanceBanner(res);
    setReceiptBanner(null);
    setSelectedProposalId(null);
    setLiveProposal(null);
    setReplanExplanation(null);
    setReplanTrace(null);
    setReplanMessages([]);
    setV2Notice(null);
    state.reload();
    return res;
  });

  const simulateAction = usePlannerAction(
    async (dir: "INFLOW" | "OUTFLOW", amountVnd: number, memo: string, oneOff: boolean) => {
      const res = await api.simulate(dir, amountVnd, memo, oneOff);
      setReceiptBanner(null);
      if (res.installmentProposal) {
        setLiveProposal(res.installmentProposal);
        setSelectedProposalId(res.installmentProposal.proposalId);
      }
      state.reload();
      return res;
    },
  );

  const replanAction = usePlannerAction(async (rawText: string, riskLevel: number) => {
    setReplanMessages((prev) => [...prev, { role: "USER", text: rawText }]);
    const res: PlanningResult = await api.generate(
      { rawText, riskLevel, preview: true },
      false,
    );
    const replyText =
      "aiExplanation" in res && res.aiExplanation
        ? res.aiExplanation
        : "clarificationQuestion" in res && res.clarificationQuestion
          ? res.clarificationQuestion
          : "Đã tính lại phương án cho kỳ hiện tại.";
    const replyTrace = "trace" in res && res.trace ? res.trace : null;
    setReplanExplanation(replyText);
    setReplanTrace(replyTrace);
    setReplanMessages((prev) => [...prev, { role: "ASSISTANT", text: replyText, trace: replyTrace }]);
    if (res.status === "PREVIEW" && res.installmentProposal) {
      setLiveProposal(res.installmentProposal);
      setSelectedProposalId(res.installmentProposal.proposalId);
    }
    state.reload();
    return res;
  });

  const applyV2Action = usePlannerAction(async (proposalId?: string) => {
    const res = await api.applyShockV2(proposalId);
    setV2Notice(
      res.status === "READY"
        ? (res.aiExplanation || "Đã cập nhật kế hoạch mới sau biến cố.")
        : "Đã cập nhật kế hoạch cho các kỳ tiếp theo.",
    );
    setSelectedProposalId(null);
    setLiveProposal(null);
    state.reload();
    return res;
  });

  if (state.loading || state.error) {
    return (
      <PlannerScreen title="Thực thi & Theo dõi" back="/app/plan">
        <RequestStatus loading={state.loading} error={state.error} retry={state.reload} />
      </PlannerScreen>
    );
  }

  if (!state.data) {
    return (
      <PlannerScreen title="Thực thi & Theo dõi" back="/app/plan">
        <Notice tone="info">
          Bạn chưa có dữ liệu dòng tiền và kế hoạch nào trong phiên hiện tại. Hãy chọn nguồn dữ liệu ở Bước 1 hoặc lập kế hoạch ở Bước 3 trước khi thực thi.
        </Notice>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Button href="/app/data-source">Bắt đầu từ Bước 1 · Chọn dữ liệu →</Button>
          <Button href="/app/plan" variant="secondary">Tới Bước 3 · Lập kế hoạch AI</Button>
        </div>
      </PlannerScreen>
    );
  }

  const data = state.data;
  const active = data.activePlan;

  if (!active) {
    return (
      <PlannerScreen title="Thực thi & Theo dõi" back="/app/plan">
        <Notice tone="info">
          Bạn chưa chốt kế hoạch phân bổ nào. Hãy quay lại bước lập kế hoạch để chốt phương án đầu tiên.
        </Notice>
        <Button href="/app/plan">Lập &amp; chốt kế hoạch ngay</Button>
      </PlannerScreen>
    );
  }

  const currentPeriod = data.currentPeriod ?? 1;
  const executedPeriods = data.executedPeriods ?? 0;
  const isDraft = active.status === "DRAFT";
  const cap = data.withdrawalCapacity;
  const availableNowVnd = cap?.availableNowVnd ?? data.walletBalanceVnd;

  const activeProposal =
    liveProposal && liveProposal.planId === active.planId
      ? liveProposal
      : data.installmentProposal && data.installmentProposal.planId === active.planId
        ? data.installmentProposal
        : null;

  const isProposalSelected =
    Boolean(selectedProposalId) && activeProposal?.proposalId === selectedProposalId;

  const plannedTotalVnd = isProposalSelected && activeProposal
    ? activeProposal.proposedTotalVnd
    : active.simulation.plannedMonthlyVnd;

  const hasShortage = isDraft && plannedTotalVnd > availableNowVnd;

  const positiveAllocations = active.simulation.allocationsByProduct.filter(
    (item) => item.monthlyVnd > 0,
  );
  const savingsItems = positiveAllocations.filter((item) => !isFundProduct(item.productId));
  const fundItems = positiveAllocations.filter((item) => isFundProduct(item.productId));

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
    if (!Number.isFinite(numericAmount) || numericAmount <= 0 || !shockMemo.trim()) return;
    simulateAction.run(direction, numericAmount, shockMemo.trim(), shockOneOff);
  };

  const handleReplanSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    if (!replanText.trim()) return;
    replanAction.run(replanText.trim(), active.requestedRiskLevel ?? 3);
  };

  return (
    <PlannerScreen
      title="Thực thi Sandbox & Theo dõi 2 chiều"
      subtitle={`Kỳ ${currentPeriod} · ${formatMonthLabel(data.simulatedMonth)} · Kế hoạch v${active.version}`}
      back="/app/plan"
      footer={
        isDraft ? (
          <BottomBar sticky={false}>
            <Button
              disabled={executeAction.pending || hasShortage}
              onClick={() =>
                executeAction.run(active.planId, isProposalSelected ? activeProposal?.proposalId : null)
              }
            >
              {executeAction.pending
                ? "Đang thực thi sandbox..."
                : `Xác nhận thực thi Kỳ ${currentPeriod} (${vnd(plannedTotalVnd)})`}
            </Button>
          </BottomBar>
        ) : (
          <BottomBar sticky={false}>
            <Button disabled={advanceAction.pending} onClick={() => advanceAction.run()}>
              {advanceAction.pending
                ? "Đang chuyển tháng..."
                : `Qua tháng tiếp theo (Kỳ ${currentPeriod + 1}) →`}
            </Button>
          </BottomBar>
        )
      }
    >
      <ErrorNotice
        error={
          executeAction.error ||
          advanceAction.error ||
          simulateAction.error ||
          replanAction.error ||
          applyV2Action.error
        }
      />

      {receiptBanner && <Notice tone="success">{receiptBanner}</Notice>}
      {advanceBanner && (
        <Notice tone="info">
          Đã chuyển sang <strong>Kỳ {advanceBanner.currentPeriod}</strong> ({formatMonthLabel(advanceBanner.simulatedMonth)}). Ví sandbox đã nhận thêm{" "}
          <strong>{vnd(advanceBanner.creditedVnd)}</strong> thu nhập mới · Tổng số dư{" "}
          <strong>{vnd(advanceBanner.newWalletBalanceVnd)}</strong>.
        </Notice>
      )}
      {v2Notice && <Notice tone="success">{v2Notice}</Notice>}

      {/* 1. Sandbox Period Control Card */}
      <Card className="space-y-4 p-4">
        <div className="space-y-3">
          <div className="flex items-center gap-3">
            <Mascot expression="happy" size={48} />
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-1.5">
                <Tag tone={isDraft ? "info" : "success"}>
                  Kỳ {currentPeriod} · {formatMonthLabel(data.simulatedMonth)}
                </Tag>
                <Tag tone="visor">Đã thực thi {executedPeriods} kỳ</Tag>
                <Tag tone={isDraft ? "warn" : "success"}>
                  {isDraft ? "Chờ thực thi" : "Đã thực thi"}
                </Tag>
              </div>
              <h2 className="mt-1 text-base font-bold text-ink">
                Ví Sandbox &amp; Phân bổ Kỳ {currentPeriod}
              </h2>
            </div>
          </div>

          <div className="rounded-xl border border-line bg-bg/70 p-3 text-xs space-y-1">
            <div className="flex items-baseline justify-between gap-2">
              <span className="text-muted">Số dư ví hiện tại</span>
              <strong className="tnum text-base font-extrabold text-ink">{vnd(data.walletBalanceVnd)}</strong>
            </div>
            <div className="flex items-baseline justify-between gap-2">
              <span className="font-medium text-ink">Khả dụng để góp kỳ này</span>
              <strong className="tnum text-sm font-bold text-visor-700">{vnd(availableNowVnd)}</strong>
            </div>
            <p className="pt-0.5 text-[11px] leading-relaxed text-muted">
              Đã trừ phần giữ lại cho chi cố định, chi sinh hoạt trong tháng và bù khoản chi phát sinh (số dư còn lại trong ví không bị trích).
            </p>
          </div>
        </div>

        {isDraft ? (
          <div className="space-y-3 rounded-xl border border-line bg-bg/60 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-bold uppercase tracking-wider text-muted">
                Khoản trích dự kiến Kỳ {currentPeriod}
              </p>
              <span className="text-sm font-bold text-visor-700">{vnd(plannedTotalVnd)}</span>
            </div>

            {isProposalSelected && activeProposal && (
              <Notice tone="info" className="text-xs">
                Đang áp dụng phương án điều chỉnh: giữ nguyên mục tiêu ưu tiên và giảm tổng trích kỳ này từ{" "}
                <strong>{vnd(activeProposal.previousTotalVnd)}</strong> xuống{" "}
                <strong>{vnd(activeProposal.proposedTotalVnd)}</strong>.
              </Notice>
            )}

            {hasShortage && (
              <Notice tone="warn" className="space-y-2 text-xs">
                <p>
                  Khả dụng để góp kỳ này ({vnd(availableNowVnd)}) thấp hơn mức kế hoạch tháng ({vnd(plannedTotalVnd)}) do chi phát sinh trong kỳ.
                </p>
                <div className="flex flex-wrap gap-2">
                  {activeProposal && (
                    <Button
                      type="button"
                      size="sm"
                      fullWidth={false}
                      className="px-3.5"
                      onClick={() => setSelectedProposalId(activeProposal.proposalId)}
                    >
                      Giảm góp Kỳ {currentPeriod} xuống {vnd(activeProposal.proposedTotalVnd)}
                    </Button>
                  )}
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    fullWidth={false}
                    className="px-3.5"
                    disabled={advanceAction.pending}
                    onClick={() => advanceAction.run()}
                  >
                    {advanceAction.pending ? "Đang chuyển..." : `Bỏ qua kỳ này → Kỳ ${currentPeriod + 1}`}
                  </Button>
                </div>
              </Notice>
            )}

            <div className="grid gap-3">
              <div className="rounded-xl border border-line bg-white p-3">
                <p className="text-xs font-bold text-ink">Kênh tích lũy &amp; thanh khoản</p>
                <div className="mt-2 space-y-1.5">
                  {savingsItems.length ? (
                    savingsItems.map((item) => (
                      <KV key={item.productId} label={item.name} value={vnd(item.monthlyVnd)} />
                    ))
                  ) : (
                    <p className="text-xs text-muted">Chưa có phân bổ kỳ này.</p>
                  )}
                </div>
              </div>

              <div className="rounded-xl border border-line bg-white p-3">
                <div className="flex flex-wrap items-center justify-between gap-1">
                  <p className="text-xs font-bold text-ink">Nhóm quỹ đầu tư</p>
                  <Tag tone="visor">{FUND_PARTNER_BADGE}</Tag>
                </div>
                <div className="mt-2 space-y-1.5">
                  {fundItems.length ? (
                    fundItems.map((item) => (
                      <KV key={item.productId} label={item.name} value={vnd(item.monthlyVnd)} />
                    ))
                  ) : (
                    <p className="text-xs text-muted">Không phân bổ nhóm quỹ ở mức rủi ro hiện tại.</p>
                  )}
                </div>
              </div>
            </div>

            <div className="flex flex-wrap justify-end gap-2 pt-1">
              <Button
                size="sm"
                fullWidth={false}
                className="px-5"
                disabled={executeAction.pending || hasShortage}
                onClick={() =>
                  executeAction.run(active.planId, isProposalSelected ? activeProposal?.proposalId : null)
                }
              >
                {executeAction.pending
                  ? "Đang thực thi..."
                  : `Xác nhận thực thi Kỳ ${currentPeriod}`}
              </Button>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50/70 p-3">
            <div className="text-xs text-emerald-950">
              <p className="font-bold">Kỳ {currentPeriod} đã thực thi xong!</p>
              <p className="mt-0.5 text-emerald-800">
                Bạn có thể sang Kỳ {currentPeriod + 1} để nhận thu nhập tháng mới và thử tình huống phát sinh chi tiêu.
              </p>
            </div>
            <Button
              size="sm"
              fullWidth={false}
              className="px-4"
              disabled={advanceAction.pending}
              onClick={() => advanceAction.run()}
            >
              {advanceAction.pending ? "Đang sang tháng..." : `Qua tháng tiếp theo (Kỳ ${currentPeriod + 1}) →`}
            </Button>
          </div>
        )}
      </Card>

      {/* 2. Two-Way Visual Tracking */}
      <div className="grid gap-4">
        {/* Top: By Goal */}
        <Card className="space-y-3 p-4">
          <div>
            <p className="text-[11px] font-bold uppercase tracking-wider text-muted">
              Theo dõi chiều 1
            </p>
            <h3 className="text-base font-bold text-ink">Tiến độ theo từng Mục tiêu</h3>
          </div>

          {goalProgress.length ? (
            <div className="space-y-3">
              {goalProgress.map((g) => (
                <div key={g.goalId} className="space-y-2 rounded-xl border border-line bg-bg/50 p-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="text-sm font-bold text-ink">{g.title}</p>
                      <p className="text-xs text-muted">
                        Mục tiêu: {vnd(g.targetAmountVnd)} · Góp {vnd(g.plannedMonthlyVnd)}/tháng
                      </p>
                    </div>
                    <Tag tone={g.progressRatio >= 1 ? "success" : "info"}>
                      {pct(Math.min(1, g.progressRatio))}
                    </Tag>
                  </div>

                  <ProgressBar value={Math.min(1, g.progressRatio)} />

                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
                    <span>
                      Đã tích lũy: <strong className="text-ink">{vnd(g.totalFundedVnd)}</strong>
                    </span>
                    <span>
                      Dự kiến đạt: {g.expectedCompletionMonth ? `Tháng thứ ${g.expectedCompletionMonth}` : `${g.horizonMonths} tháng`}
                    </span>
                  </div>

                  {g.buckets.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {g.buckets.map((b) => (
                        <span
                          key={b.productId}
                          className="rounded-full border border-line bg-white px-2.5 py-0.5 text-[11px] text-ink"
                        >
                          {b.productName}: <strong>{vnd(b.balanceVnd)}</strong>
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <Notice tone="info" className="text-xs">
              Thực thi kỳ đầu tiên để bắt đầu tích lũy và xem tiến độ từng mục tiêu.
            </Notice>
          )}
        </Card>

        {/* Bottom: By Bucket / Asset Group */}
        <Card className="space-y-3 p-4">
          <div>
            <p className="text-[11px] font-bold uppercase tracking-wider text-muted">
              Theo dõi chiều 2
            </p>
            <h3 className="text-base font-bold text-ink">Số dư theo từng Nhóm quỹ / Kênh</h3>
          </div>

          {goalBuckets.length ? (
            <div className="space-y-3">
              {goalBuckets.map((bucket) => (
                <div key={bucket.productId} className="space-y-2 rounded-xl border border-line bg-bg/50 p-3">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-bold text-ink">{bucket.name}</p>
                      {bucket.isFundGroup && (
                        <div className="mt-1 flex flex-wrap items-center gap-1.5">
                          <Tag tone="visor">{FUND_PARTNER_BADGE}</Tag>
                        </div>
                      )}
                    </div>
                    <p className="text-sm font-extrabold text-ink">{vnd(bucket.totalBalanceVnd)}</p>
                  </div>

                  {bucket.totalBalanceVnd > 0 && bucket.goalShares.length > 0 && (
                    <>
                      <div className="flex h-2 w-full overflow-hidden rounded-full bg-line">
                        {bucket.goalShares.map((share, idx) => {
                          const widthPct = Math.max(
                            4,
                            Math.round((share.balanceVnd / bucket.totalBalanceVnd) * 100),
                          );
                          return (
                            <div
                              key={share.goalId}
                              style={{ width: `${widthPct}%` }}
                              className={shareBarColors[idx % shareBarColors.length]}
                              title={`${share.title}: ${vnd(share.balanceVnd)}`}
                            />
                          );
                        })}
                      </div>
                      <div className="space-y-1 pt-0.5">
                        {bucket.goalShares.map((share, idx) => {
                          const ratio = bucket.totalBalanceVnd > 0 ? share.balanceVnd / bucket.totalBalanceVnd : 0;
                          return (
                            <div key={share.goalId} className="flex items-center justify-between text-xs">
                              <span className="flex items-center gap-1.5 text-muted">
                                <span
                                  className={`inline-block h-2 w-2 rounded-full ${
                                    shareBarColors[idx % shareBarColors.length]
                                  }`}
                                />
                                {share.title}
                              </span>
                              <span className="font-semibold text-ink">
                                {vnd(share.balanceVnd)} ({pct(ratio)})
                              </span>
                            </div>
                          );
                        })}
                      </div>
                    </>
                  )}

                  {bucket.partnerHandoffNote && (
                    <p className="text-[11px] leading-relaxed text-muted">{bucket.partnerHandoffNote}</p>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <Notice tone="info" className="text-xs">
              Chưa có số dư tại các kênh tích lũy mục tiêu. Nhấn xác nhận thực thi kỳ này để xem phân bổ theo từng kênh.
            </Notice>
          )}

          {reserveBuckets.length > 0 && (
            <div className="space-y-2 border-t border-line pt-3">
              <div className="flex items-center justify-between gap-2">
                <p className="text-xs font-bold text-ink">Lớp dự phòng · Quỹ khẩn cấp</p>
                <Tag tone="success">Tách riêng khỏi mục tiêu</Tag>
              </div>
              {reserveBuckets.map((bucket) => (
                <div key={bucket.productId} className="space-y-1 rounded-xl border border-line bg-emerald-50/40 p-3">
                  <div className="flex items-baseline justify-between gap-2">
                    <p className="min-w-0 flex-1 text-xs font-semibold text-ink">{bucket.name}</p>
                    <strong className="tnum shrink-0 whitespace-nowrap text-sm font-extrabold text-ink">{vnd(bucket.totalBalanceVnd)}</strong>
                  </div>
                  <p className="text-[11px] text-muted">
                    Quỹ dự phòng ban đầu được bảo vệ riêng, không tính gộp vào tiến độ mục tiêu phía trên.
                  </p>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      {/* 3. Shock Simulator & AI Replan */}
      <Card className="space-y-4 p-4">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <p className="text-[11px] font-bold uppercase tracking-wider text-visor-700">
              Theo dõi &amp; Điều chỉnh khi có biến cố
            </p>
            <h3 className="text-base font-bold text-ink">
              Mô phỏng chi tiêu phát sinh &amp; Nhờ Piggy AI tính lại
            </h3>
          </div>
          {!isDraft && (
            <Tag tone="warn">Hãy sang Kỳ {currentPeriod + 1} để thử điều chỉnh kỳ mới</Tag>
          )}
        </div>

        <div className="grid gap-4">
          {/* Sandbox Shock Tx */}
          <form onSubmit={handleCustomSimulate} className="space-y-3 rounded-xl border border-line bg-bg/50 p-3">
            <div className="flex items-center justify-between gap-2">
              <p className="text-xs font-bold text-ink">1. Tạo giao dịch phát sinh trên ví Sandbox</p>
            </div>

            <button
              type="button"
              disabled={simulateAction.pending}
              onClick={() => {
                setDirection("OUTFLOW");
                setShockAmount(String(CONCERT_SHOCK_AMOUNT));
                setShockMemo(CONCERT_SHOCK_MEMO);
                setShockOneOff(true);
                simulateAction.run("OUTFLOW", CONCERT_SHOCK_AMOUNT, CONCERT_SHOCK_MEMO, true);
              }}
              className="w-full rounded-xl border border-visor-300 bg-visor-50 px-3 py-2 text-left text-xs font-semibold text-visor-900 transition hover:bg-visor-100 disabled:opacity-60"
            >
              Thử biến cố nhanh: &ldquo;CK mua vé concert · 3.000.000đ&rdquo; (Chi 1 lần)
            </button>

            <div className="grid grid-cols-2 gap-2">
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

            <Checkbox checked={shockOneOff} onChange={setShockOneOff}>
              <span className="text-xs text-muted">
                Khoản chi phát sinh 1 lần (không làm giảm thu nhập nhàn rỗi các tháng sau)
              </span>
            </Checkbox>

            <Button type="submit" size="sm" variant="secondary" disabled={simulateAction.pending}>
              {simulateAction.pending ? "Đang ghi giao dịch..." : "Ghi giao dịch vào ví Sandbox"}
            </Button>
          </form>

          {/* AI Replan Multi-turn Chat */}
          <form onSubmit={handleReplanSubmit} className="space-y-3 rounded-xl border border-line bg-bg/50 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-bold text-ink">2. Trao đổi với Piggy AI &amp; tính lại</p>
              <Button href="/app/plan" size="sm" variant="ghost" fullWidth={false} className="h-auto px-2 py-0.5 text-[11px]">
                Mở toàn khung Chat AI →
              </Button>
            </div>

            <button
              type="button"
              disabled={replanAction.pending}
              onClick={() => {
                setReplanText(REPLAN_PRESET_PROMPT);
                replanAction.run(REPLAN_PRESET_PROMPT, active.requestedRiskLevel ?? 3);
              }}
              className="w-full rounded-xl border border-visor-300 bg-white px-3 py-2 text-left text-xs font-semibold text-ink transition hover:border-visor-400 hover:bg-visor-50 disabled:opacity-60"
            >
              Gợi ý: &ldquo;Phát sinh thêm 3 triệu, đừng ảnh hưởng mục tiêu đi Nhật&rdquo;
            </button>

            {replanMessages.length > 0 && (
              <div className="max-h-72 space-y-2 overflow-y-auto rounded-xl border border-line bg-canvas/60 p-2.5">
                {replanMessages.map((msg, idx) =>
                  msg.role === "USER" ? (
                    <UserBubble key={idx}>{msg.text}</UserBubble>
                  ) : (
                    <div key={idx} className="space-y-1.5">
                      <AiBubble>
                        <p className="whitespace-pre-line text-xs leading-relaxed">{msg.text}</p>
                      </AiBubble>
                      <PlannerTraceDetails trace={msg.trace} />
                    </div>
                  ),
                )}
              </div>
            )}

            <textarea
              aria-label="Yêu cầu điều chỉnh kế hoạch"
              rows={2}
              value={replanText}
              onChange={(e) => setReplanText(e.target.value)}
              placeholder="Nhắn tiếp cho Piggy về mục tiêu muốn bảo vệ hoặc điều chỉnh..."
              className={inputClass}
            />

            <Button type="submit" size="sm" disabled={replanAction.pending || !replanText.trim()}>
              {replanAction.pending ? "Piggy đang tính lại..." : "Nhờ Piggy AI tính lại kế hoạch"}
            </Button>

            {replanMessages.length === 0 && replanExplanation && (
              <div className="space-y-2">
                <AiBubble>{replanExplanation}</AiBubble>
                <PlannerTraceDetails trace={replanTrace} />
              </div>
            )}
          </form>
        </div>

        {activeProposal && (
          <BeforeAfterProposalCard
            proposal={activeProposal}
            currentPeriod={currentPeriod}
            isDraft={isDraft}
            selected={isProposalSelected}
            onSelectForPeriod={() => setSelectedProposalId(activeProposal.proposalId)}
            onClearSelection={() => setSelectedProposalId(null)}
            onApplyV2={() => applyV2Action.run(activeProposal.proposalId)}
            applyingV2={applyV2Action.pending}
          />
        )}
      </Card>

      <div className="rounded-xl border border-line bg-white p-3">
        <p className="mb-2 text-xs font-bold text-muted">Số liệu tóm tắt kỳ này</p>
        <Values
          rows={[
            ["Tổng mục tiêu đang chạy", `${active.goals.length} mục tiêu`],
            ["Tiền nhàn rỗi dự kiến", vnd(active.simulation.safeSurplusVnd)],
            ["Mức trích kế hoạch", vnd(plannedTotalVnd)],
            [
              "Trạng thái tổng thể",
              active.simulation.feasibility.status === "FEASIBLE" ? "Khả thi" : "Cần đánh đổi",
            ],
          ]}
        />
      </div>
    </PlannerScreen>
  );
}
