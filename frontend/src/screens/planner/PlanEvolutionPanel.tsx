"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { PhasedContributionChart, StressTrajectoryChart } from "@/components/charts";
import { Button } from "@/components/ui/Button";
import { Card, Notice, Tag } from "@/components/ui/primitives";
import { ApiError } from "@/core/api/client";
import type {
  EvolutionApplyInput,
  EvolutionMonthlyTracePoint,
  EvolutionPreviewInput,
  EvolutionRecalculateInput,
  EvolutionRecalculateResult,
  EvolutionResult,
  Goal,
  ScenarioComparisonItem,
  Simulation,
  StressScenarioResult,
} from "@/core/api/planner";
import { vnd } from "@/core/format";
import { cn } from "@/lib/cn";
import { ErrorNotice, PlannerDetails } from "./shared";

interface PlanEvolutionPanelProps {
  planId: string | null;
  goals: Goal[];
  riskLevel: number;
  displayPlan: Simulation;
  onRunEvolve: (input: EvolutionPreviewInput) => Promise<EvolutionResult | undefined>;
  onRunRecalculate: (input: EvolutionRecalculateInput) => Promise<EvolutionRecalculateResult | undefined>;
  onSaveRecommendation: (input: EvolutionApplyInput) => Promise<void>;
  onRefreshInputs: () => void;
  pending: boolean;
  recalcPending: boolean;
  savePending: boolean;
  error: Error | undefined;
  recalcError: Error | undefined;
  saveError: Error | undefined;
}

const scenarioNames: Record<string, string> = {
  INC_DROP_TEMP_TWO_M: "Thu nhập giảm hai tháng",
  INC_DROP_SHARP_ONE_M: "Thu nhập giảm mạnh",
  INC_DELAY_BONUS: "Thu nhập phụ giảm hai tháng",
  INC_GAP_SWITCH: "Gián đoạn thu nhập 1 tháng",
  UNEXP_MEDICAL: "Chi phí khám chữa bệnh",
  UNEXP_VEHICLE_HOME: "Chi phí sửa xe, đồ dùng",
  UNEXP_FAMILY_SUPPORT: "Hỗ trợ người thân",
  UNEXP_DOUBLE_HIT: "Hai khoản chi đột xuất",
  FIX_RENT_UTILITY: "Tiền nhà, điện nước tăng",
  FIX_LIVING_INFLATION: "Chi phí sinh hoạt tăng",
  FIX_OBLIGATION_NEW: "Thêm khoản chi định kỳ",
  FIX_LIFESTYLE_SPIKE: "Chi tiêu vượt dự tính",
  SEA_TET_SPEND: "Chi tiêu dịp Tết",
  SEA_YEAR_END_EVENTS: "Chi tiêu dịp cuối năm",
  SEA_TRAVEL_HOLIDAY: "Chi phí đi lại dịp lễ",
};

function scenarioName(scenario: { scenarioId: string; titleVi: string }) {
  return scenarioNames[scenario.scenarioId] ?? scenario.titleVi;
}

function scenarioStatus(scenario: StressScenarioResult) {
  switch (scenario.outcomeStatus) {
    case "RECOVERABLE": return "Có thể góp bù";
    case "DELAYED": return (scenario.goalShortfallVnd ?? 0) >= 5_000_000 ? "Nguy cơ vỡ kế hoạch" : "Chậm mục tiêu";
    case "CRITICAL": return scenario.unpaidExpenseVnd ? "Thiếu tiền chi" : "Thiếu khoản góp đã khóa";
    default: return scenario.passed ? "Giữ tiến độ" : "Thiếu tiền chi";
  }
}

function scenarioTagTone(scenario: StressScenarioResult): "success" | "warn" | "danger" {
  if (scenario.outcomeStatus === "UNAFFECTED" || scenario.outcomeStatus === "RECOVERABLE") return "success";
  if (scenario.outcomeStatus === "CRITICAL" || (scenario.outcomeStatus === "DELAYED" && (scenario.goalShortfallVnd ?? 0) >= 5_000_000)) {
    return "danger";
  }
  return "warn";
}

function comparisonImpact(scenario: ScenarioComparisonItem) {
  const unpaid = scenario.safeTrace.reduce<EvolutionMonthlyTracePoint | undefined>(
    (worst, point) => (point.outstandingExpenseVnd ?? 0) > (worst?.outstandingExpenseVnd ?? 0) ? point : worst,
    undefined,
  );
  const missedLock = scenario.safeTrace.some((point) =>
    Object.values(point.contributionReasons ?? {}).includes("LOCKED_COMMITMENT"),
  );
  if (unpaid?.outstandingExpenseVnd) {
    return `Tháng ${unpaid.monthIndex} còn ${vnd(unpaid.outstandingExpenseVnd)} chưa trả.${missedLock ? " Khoản góp đã khóa cũng bị thiếu." : ""}`;
  }
  if (scenario.unpaidExpenseVnd) return `Còn ${vnd(scenario.unpaidExpenseVnd)} chưa trả.`;
  if (scenario.outcomeStatus === "CRITICAL") return "Không góp đủ khoản đã khóa.";
  if (scenario.goalShortfallVnd) return `Còn thiếu ${vnd(scenario.goalShortfallVnd)} so với mục tiêu trong thời gian mô phỏng.`;
  if (scenario.recoveryMonths) return `Dự kiến góp bù đủ sau ${scenario.recoveryMonths} tháng.`;
  if (scenario.outcomeStatus === "DELAYED") return "Chậm tiến độ so với kế hoạch.";
  return scenario.safePassed ? "Giữ được tiến độ góp." : "Không đủ tiền để chi.";
}

function recommendationSummary(result: EvolutionRecalculateResult, addedReserve: number) {
  switch (result.adaptivePolicy) {
    case null: return "Chưa có phương án đáp ứng các cam kết của kế hoạch.";
    case "KEEP": return "Giữ mức góp hiện tại.";
    case "ADAPT": return "Giảm góp trong tháng thiếu tiền.";
    case "RECOVER": return "Giảm góp khi thiếu tiền, rồi góp bù khi có tiền dư.";
    case "RESERVE": return `Thử góp thêm ${vnd(addedReserve)} vào quỹ dự phòng.`;
    default: return result.summaryVi;
  }
}

function ScenarioTrace({ baseline, recommendation }: {
  baseline: EvolutionMonthlyTracePoint[];
  recommendation?: EvolutionMonthlyTracePoint[];
}) {
  return (
    <PlannerDetails title="Xem tất cả các tháng">
      <p className="text-xs text-muted">
        Tiền còn dùng và quỹ dự phòng là số cuối tháng {recommendation ? "khi dùng phương án mới" : "khi giữ lịch cũ"}.
      </p>
      <ol aria-label="Số tiền từng tháng" className="divide-y divide-line rounded-field border border-line">
        {baseline.map((base, index) => {
          const proposed = recommendation?.[index];
          const point = proposed ?? base;
          const unpaid = point.outstandingExpenseVnd ?? 0;
          const amounts = [
            { label: "Theo lịch, nếu không có biến cố", amount: base.plannedContributionVnd },
            { label: "Có biến cố, giữ lịch cũ", amount: base.actualContributionVnd },
            ...(proposed ? [{ label: "Có biến cố, dùng phương án mới", amount: proposed.actualContributionVnd }] : []),
            { label: "Tiền còn dùng", amount: point.closingAvailableCashVnd },
            { label: "Quỹ dự phòng khả dụng", amount: point.efBalanceVnd },
            ...(unpaid > 0 ? [{ label: "Chưa trả", amount: unpaid, warning: true }] : []),
          ];
          return (
            <li key={point.monthIndex} className="space-y-2 p-3">
              <p className="text-xs font-semibold">Tháng {point.monthIndex}</p>
              <dl className="space-y-1 text-xs">
                {amounts.map((item) => (
                  <div key={item.label} className="grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-2">
                    <dt className={"warning" in item ? "font-semibold text-danger-700" : "text-muted"}>{item.label}</dt>
                    <dd className="text-right font-semibold tnum">{item.amount == null ? "—" : vnd(item.amount)}</dd>
                  </div>
                ))}
              </dl>
            </li>
          );
        })}
      </ol>
    </PlannerDetails>
  );
}

export function PlanEvolutionPanel({
  planId,
  goals,
  riskLevel,
  displayPlan,
  onRunEvolve,
  onRunRecalculate,
  onSaveRecommendation,
  onRefreshInputs,
  pending,
  recalcPending,
  savePending,
  error,
  recalcError,
  saveError,
}: PlanEvolutionPanelProps) {
  const recommendation = useRef<HTMLHeadingElement>(null);
  const [result, setResult] = useState<EvolutionResult>();
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [expandedChartId, setExpandedChartId] = useState<string>();
  const [recalcResult, setRecalcResult] = useState<EvolutionRecalculateResult>();
  const [compareScenarioId, setCompareScenarioId] = useState<string>();
  const [lastAction, setLastAction] = useState<"check" | "recalculate" | "save">();

  const basePayload: EvolutionPreviewInput = {
    planId,
    goals,
    riskLevel,
    skipEmergencyFund: displayPlan.skipEmergencyFund ?? false,
    monthlyBudgetOverrideVnd: displayPlan.monthlyBudgetOverrideVnd ?? null,
  };
  const picked = (result?.stressScenarios ?? [])
    .filter((scenario) => selectedIds.includes(scenario.scenarioId))
    .map(({ scenarioId, startMonth, magnitudeBand, titleVi }) => ({ scenarioId, startMonth, magnitudeBand, titleVi }));

  async function handleRunCheck() {
    setLastAction("check");
    setRecalcResult(undefined);
    const res = await onRunEvolve(basePayload);
    if (!res) return;
    if (needsRefresh) onRefreshInputs();
    setResult(res);
    setSelectedIds((res.stressScenarios ?? [])
      .filter((scenario) => !scenario.passed || (scenario.outcomeStatus && scenario.outcomeStatus !== "UNAFFECTED"))
      .map((scenario) => scenario.scenarioId));
    setExpandedChartId(undefined);
  }

  async function handleRecalculate() {
    if (!result || selectedIds.length === 0) return;
    setLastAction("recalculate");
    setRecalcResult(undefined);
    const rec = await onRunRecalculate({
      ...basePayload,
      expectedSnapshotVersion: result.snapshotVersion,
      selectedScenarios: picked,
    });
    if (rec) {
      setRecalcResult(rec);
      setCompareScenarioId(rec.scenarioComparisons[0]?.scenarioId);
      requestAnimationFrame(() => recommendation.current?.focus());
    }
  }

  async function handleSave() {
    if (!recalcResult?.recommendationVersion || !picked.length) return;
    setLastAction("save");
    await onSaveRecommendation({
      ...basePayload,
      expectedSnapshotVersion: recalcResult.snapshotVersion,
      expectedRecommendationVersion: recalcResult.recommendationVersion,
      selectedScenarios: picked,
    });
  }

  function toggleSelected(id: string) {
    setSelectedIds((prev) => prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]);
    setRecalcResult(undefined);
  }

  const actionError = lastAction === "check" ? error : lastAction === "recalculate" ? recalcError : saveError;
  const needsRefresh = actionError instanceof ApiError && actionError.status === 409;
  const scenarios = result?.stressScenarios ?? [];
  const affectedCount = scenarios.filter((scenario) => !scenario.passed ||
    (scenario.outcomeStatus && scenario.outcomeStatus !== "UNAFFECTED")).length;
  const evidenceOnly = recalcResult?.adaptivePolicy === null;
  const addedReserve = recalcResult?.recommendedAdditionalEfVnd ?? recalcResult?.efNeededVnd ?? 0;
  const comparisons = recalcResult?.scenarioComparisons ?? [];
  const activeComparison = comparisons.find((scenario) => scenario.scenarioId === compareScenarioId) ?? comparisons[0];
  const saved = planId ? displayPlan.savedStressPlan : null;

  return (
    <Card className="min-w-0 space-y-4 border border-visor-200">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <h3 className="text-sm font-semibold">Thử kế hoạch khi có biến cố</h3>
          {!result && <p className="text-xs text-muted">Nếu thu nhập giảm hoặc có khoản chi gấp, bạn còn góp được bao nhiêu?</p>}
        </div>
        <Button
          type="button"
          size="sm"
          variant="secondary"
          fullWidth={false}
          disabled={pending || recalcPending || savePending || goals.length === 0}
          onClick={() => void handleRunCheck()}
        >
          {pending ? "Đang thử…" : result || needsRefresh ? "Thử lại" : "Thử các tình huống"}
        </Button>
      </div>

      {needsRefresh
        ? <Notice tone="warn" role="alert">Thu chi hoặc kế hoạch đã thay đổi. Bấm “Thử lại” để cập nhật.</Notice>
        : <ErrorNotice error={actionError} />}

      {saved && (
        <PlannerDetails title="Phương án ứng phó đã lưu">
          <p className="text-sm">{saved.summaryVi}</p>
          <ul className="list-disc space-y-1 pl-4 text-xs">
            {saved.scenarioSummariesVi.map((summary) => <li key={summary}>{summary}</li>)}
          </ul>
          <p className="text-xs text-muted">{saved.startPeriod
            ? `Phiếu góp dùng lịch dưới đây từ kỳ ${saved.startPeriod} đến kỳ ${saved.startPeriod + saved.monthlySchedule.length - 1}. Sức góp được kiểm tra khi mở phiếu.`
            : "Hãy thử lại và lưu phương án để cập nhật phiếu góp."}</p>
          <PhasedContributionChart points={saved.monthlySchedule} />
          {!!saved.residualRisks.length && (
            <ul className="list-disc space-y-1 pl-4 text-xs">
              {saved.residualRisks.map((risk) => <li key={risk}>{risk}</li>)}
            </ul>
          )}
        </PlannerDetails>
      )}

      {result && (
        <>
          <div className="space-y-3 border-t border-line pt-3">
            <h4 className="text-sm font-semibold">
              {result.reasonCode === "BASELINE_INFEASIBLE" ? "Số tiền hiện có chưa đủ để theo kế hoạch." :
                !scenarios.length ? result.summaryVi :
                  affectedCount === 0 ? "Giữ tiến độ trong các tình huống đã thử." :
                    `${affectedCount} trong ${scenarios.length} tình huống làm thiếu tiền chi hoặc chậm mục tiêu.`}
            </h4>
            {scenarios.length > 0 && (
              <fieldset className="min-w-0 space-y-2">
                <Notice tone="info" className="text-xs leading-relaxed">
                  <strong>Piggy đã gợi ý các tình huống này dựa trên lịch sử giao dịch của bạn.</strong> Chọn tình huống để tính lại.
                </Notice>
                <legend className="sr-only">Chọn tình huống muốn tính lại.</legend>
                {scenarios.map((scenario) => {
                  const checked = selectedIds.includes(scenario.scenarioId);
                  const chartOpen = expandedChartId === scenario.scenarioId;
                  const name = scenarioName(scenario);
                  return (
                    <div key={scenario.scenarioId} className={cn("min-w-0 rounded-field border p-3", checked ? "border-visor-400 bg-visor-50/50" : "border-line")}>
                      <label className="flex cursor-pointer items-start gap-2.5 text-sm font-semibold">
                        <input
                          type="checkbox"
                          checked={checked}
                          disabled={pending || recalcPending || savePending}
                          onChange={() => toggleSelected(scenario.scenarioId)}
                          aria-label={`Chọn kịch bản ${name}`}
                          className="mt-0.5 size-4 shrink-0 accent-visor-700"
                        />
                        <span className="min-w-0 wrap-anywhere">{name}</span>
                      </label>
                      <div className="ml-[26px] mt-1.5 space-y-1.5 text-xs">
                        <p className="font-medium text-ink">{scenario.eventSummaryVi}</p>
                        {scenario.whyRelevantVi && (
                          <p className="leading-relaxed text-visor-700">{scenario.whyRelevantVi}</p>
                        )}
                        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                          <Tag tone={scenarioTagTone(scenario)}>{scenarioStatus(scenario)}</Tag>
                          {scenario.efDeficitVnd > 0
                            ? <span>Chưa trả đến {vnd(scenario.efDeficitVnd)} trong một tháng</span>
                            : scenario.goalShortfallVnd && scenario.outcomeStatus === "DELAYED"
                              ? <span>Thiếu {vnd(scenario.goalShortfallVnd)} so với mục tiêu</span>
                              : null}
                        </div>
                        {scenario.monthlyTrace.length > 0 && (
                          <button
                            type="button"
                            aria-expanded={chartOpen}
                            aria-controls={`trace-${scenario.scenarioId}`}
                            onClick={() => setExpandedChartId(chartOpen ? undefined : scenario.scenarioId)}
                            className="min-h-8 text-left font-semibold text-visor-700 underline underline-offset-2"
                          >
                            {chartOpen ? "Ẩn số tiền từng tháng" : "Xem số tiền từng tháng"}
                          </button>
                        )}
                      </div>
                      {scenario.monthlyTrace.length > 0 && (
                        <div id={`trace-${scenario.scenarioId}`} hidden={!chartOpen} className="space-y-3 border-t border-line pt-3">
                          {chartOpen && <>
                            <StressTrajectoryChart baselineTrace={scenario.monthlyTrace} safetyTargetVnd={0} scenarioTitle={name} />
                            <ScenarioTrace baseline={scenario.monthlyTrace} />
                          </>}
                        </div>
                      )}
                    </div>
                  );
                })}
                <Button type="button" size="sm" disabled={recalcPending || pending || savePending || needsRefresh || selectedIds.length === 0}
                  onClick={() => void handleRecalculate()}>
                  {recalcPending ? "Đang tính…" : selectedIds.length > 0 ? `Tính lại với ${selectedIds.length} tình huống` : "Tính lại kế hoạch"}
                </Button>
              </fieldset>
            )}
          </div>

          {recalcResult && (
            <section className="min-w-0 space-y-3 rounded-field border border-visor-200 bg-visor-50/40 p-3">
              <div className="space-y-1.5">
                <h4 ref={recommendation} tabIndex={-1} className="text-sm font-semibold">{evidenceOnly ? "Kết quả kiểm thử" : "Phương án mô phỏng"}</h4>
                {!!recalcResult.candidatesEvaluated && (
                  <p className="rounded-field border border-visor-200 bg-white px-2.5 py-2 text-xs leading-relaxed text-visor-800">
                    Piggy đã thử nghiệm và chấm điểm <strong>{recalcResult.candidatesEvaluated} phương án kế hoạch</strong>
                    {recalcResult.simulationsRun ? ` (${recalcResult.simulationsRun} lượt mô phỏng dòng tiền)` : ""} trước khi chọn phương án tối ưu này.
                  </p>
                )}
                <p className="text-sm">{recommendationSummary(recalcResult, addedReserve)}</p>
                <p className="text-xs text-muted">Kế hoạch hiện tại chưa thay đổi.</p>
              </div>

              {recalcResult.baselineInfeasible && <Notice tone="warn">Kế hoạch hiện tại thiếu tiền ngay cả khi chưa có biến cố.</Notice>}
              <ul className="divide-y divide-line text-xs">
                {comparisons.map((scenario) => {
                  const statusTone =
                    scenario.outcomeStatus === "RECOVERABLE" || scenario.outcomeStatus === "UNAFFECTED"
                      ? "success"
                      : scenario.outcomeStatus === "CRITICAL"
                        ? "danger"
                        : "warn";
                  const statusLabel =
                    scenario.outcomeStatus === "RECOVERABLE"
                      ? "Phục hồi đủ"
                      : scenario.outcomeStatus === "UNAFFECTED"
                        ? "An toàn"
                        : scenario.outcomeStatus === "CRITICAL"
                          ? "Không đủ tiền"
                          : "Giảm thiếu hụt";
                  return (
                    <li key={scenario.scenarioId} className="space-y-1 py-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="font-semibold">{scenarioName(scenario)}</p>
                        <Tag tone={statusTone}>{statusLabel}</Tag>
                      </div>
                      <p className={scenario.outcomeStatus === "CRITICAL" ? "text-danger-700" : "text-muted"}>{comparisonImpact(scenario)}</p>
                    </li>
                  );
                })}
              </ul>

              {activeComparison && (
                <PlannerDetails title="Số tiền từng tháng">
                  {comparisons.length > 1 && (
                    <label className="block space-y-1 text-xs font-semibold">
                      <span>Tình huống</span>
                      <select className="w-full rounded-field border border-line bg-white px-2 py-2 text-sm"
                        value={activeComparison.scenarioId} onChange={(event) => setCompareScenarioId(event.target.value)}>
                        {comparisons.map((scenario) => <option key={scenario.scenarioId} value={scenario.scenarioId}>{scenarioName(scenario)}</option>)}
                      </select>
                    </label>
                  )}
                  <StressTrajectoryChart
                    key={`cmp-${activeComparison.scenarioId}-${recalcResult.snapshotVersion}`}
                    baselineTrace={activeComparison.baselineTrace}
                    recommendedTrace={evidenceOnly ? undefined : activeComparison.safeTrace}
                    safetyTargetVnd={0}
                    scenarioTitle={scenarioName(activeComparison)}
                  />
                  <ScenarioTrace baseline={activeComparison.baselineTrace}
                    recommendation={evidenceOnly ? undefined : activeComparison.safeTrace} />
                </PlannerDetails>
              )}
              {!evidenceOnly && recalcResult.monthlySchedule.length > 0 && (
                <PlannerDetails title="Mức góp nếu không có biến cố">
                  <PhasedContributionChart points={recalcResult.monthlySchedule} />
                  {!!recalcResult.baseGoalOutcomes?.length && <ul className="divide-y divide-line text-xs">
                    {recalcResult.baseGoalOutcomes.map((goal) => (
                      <li key={goal.goalId} className="space-y-1 py-2">
                        <p className="font-semibold wrap-anywhere">{goal.title} · Tháng {goal.evaluatedMonth}</p>
                        {goal.principalBalanceVnd != null && (
                          <p>Vốn gốc theo lịch <strong className="tnum">{vnd(goal.principalBalanceVnd)}</strong></p>
                        )}
                        <p>Tổng dự kiến gồm lãi <strong className="tnum">{vnd(goal.projectedBalanceVnd)}</strong></p>
                        {!!goal.principalShortfallVnd && (
                          <p className="text-warn-800">Còn thiếu {vnd(goal.principalShortfallVnd)} nếu lãi chưa được ghi nhận.</p>
                        )}
                      </li>
                    ))}
                  </ul>}
                </PlannerDetails>
              )}
              <div className="flex flex-wrap gap-2">
                {recalcResult.recommendationVersion && (
                  <Button type="button" size="sm" fullWidth={false} disabled={savePending || needsRefresh}
                    onClick={() => void handleSave()}>
                    {savePending ? "Đang lưu…" : "Lưu và áp dụng lịch góp"}
                  </Button>
                )}
                <Button type="button" size="sm" variant="secondary" fullWidth={false} disabled={savePending}
                  onClick={() => setRecalcResult(undefined)}>
                  Đóng kết quả
                </Button>
              </div>
            </section>
          )}

          {result.opportunities.length > 0 && (
            <PlannerDetails title="Nếu có thêm thu nhập">
              <ul className="divide-y divide-line">
                {result.opportunities.map((opp) => (
                  <li key={opp.scenarioId} className="space-y-1.5 py-2 text-xs">
                    <p className="font-semibold">
                      {opp.eventAmountVnd != null && opp.eventStartMonth != null
                        ? `Giả sử có thêm ${vnd(opp.eventAmountVnd)} ở tháng ${opp.eventStartMonth}`
                        : opp.titleVi}
                    </p>
                    {opp.extraSafeContributionVnd > 0 && <p>Có thể góp thêm {vnd(opp.extraSafeContributionVnd)} cho mục tiêu.</p>}
                    <p className="text-muted">Khoản thu giả định chưa được tính vào kế hoạch.</p>
                    <Link href="/app/cash-flow" className="inline-block py-1 font-semibold text-visor-700 underline">Cập nhật thu nhập</Link>
                  </li>
                ))}
              </ul>
            </PlannerDetails>
          )}

          {(result.disclaimersVi.length > 0 || !!recalcResult?.residualRisks?.length) && (
            <PlannerDetails title="Lưu ý khi xem mô phỏng">
              <ul className="list-disc space-y-1 pl-4 text-xs text-muted">
                {[...new Set([...result.disclaimersVi, ...(recalcResult?.residualRisks ?? [])])].map((note) => <li key={note}>{note}</li>)}
              </ul>
            </PlannerDetails>
          )}
        </>
      )}
    </Card>
  );
}
