"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { PhasedContributionChart, StressTrajectoryChart } from "@/components/charts";
import { Button } from "@/components/ui/Button";
import { Card, Notice, Tag } from "@/components/ui/primitives";
import { ApiError } from "@/core/api/client";
import type {
  EvolutionMonthlyTracePoint,
  EvolutionOutcome,
  EvolutionPreviewInput,
  EvolutionRecalculateInput,
  EvolutionRecalculateResult,
  EvolutionResult,
  Goal,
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
  pending: boolean;
  recalcPending: boolean;
  error: Error | undefined;
  recalcError: Error | undefined;
}

const GROUP_LABEL_VI: Record<StressScenarioResult["group"], string> = {
  INCOME: "Thu nhập",
  UNEXPECTED: "Chi đột xuất",
  FIXED_COST: "Chi cố định",
  SEASONAL: "Mùa vụ",
};

const outcomeLabels: Record<EvolutionOutcome, string> = {
  UNAFFECTED: "Giữ tiến độ",
  RECOVERABLE: "Có thể góp bù",
  DELAYED: "Thiếu ở mốc mục tiêu",
  CRITICAL: "Thiếu cho cam kết bắt buộc",
};

function ScenarioTrace({ trace }: { trace: EvolutionMonthlyTracePoint[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[320px] text-left text-xs">
        <thead><tr>
          <th scope="col">Tháng</th><th scope="col">Tiền còn dùng</th><th scope="col">Quỹ dự phòng khả dụng</th>
          <th scope="col">Đã góp</th><th scope="col">Chưa trả</th>
        </tr></thead>
        <tbody>{trace.map((point) => <tr key={point.monthIndex} className="border-t border-line">
          <th scope="row" className="py-1">{point.monthIndex}</th>
          <td>{point.closingAvailableCashVnd == null ? "—" : vnd(point.closingAvailableCashVnd)}</td>
          <td>{vnd(point.efBalanceVnd)}</td>
          <td>{point.actualContributionVnd == null ? "—" : vnd(point.actualContributionVnd)}</td>
          <td>{vnd(point.outstandingExpenseVnd ?? 0)}</td>
        </tr>)}</tbody>
      </table>
    </div>
  );
}

export function PlanEvolutionPanel({
  planId,
  goals,
  riskLevel,
  displayPlan,
  onRunEvolve,
  onRunRecalculate,
  pending,
  recalcPending,
  error,
  recalcError,
}: PlanEvolutionPanelProps) {
  const recommendation = useRef<HTMLDivElement>(null);
  const [result, setResult] = useState<EvolutionResult>();
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [expandedChartId, setExpandedChartId] = useState<string>();
  const [recalcResult, setRecalcResult] = useState<EvolutionRecalculateResult>();
  const [compareScenarioId, setCompareScenarioId] = useState<string>();
  const [staleWarning, setStaleWarning] = useState<string>();

  const basePayload: EvolutionPreviewInput = {
    planId,
    goals,
    riskLevel,
    skipEmergencyFund: displayPlan.skipEmergencyFund ?? false,
    monthlyBudgetOverrideVnd: displayPlan.monthlyBudgetOverrideVnd ?? null,
  };

  async function handleRunCheck() {
    setStaleWarning(undefined);
    setRecalcResult(undefined);
    const res = await onRunEvolve(basePayload);
    if (res) {
      setResult(res);
      const scenarios = res.stressScenarios ?? [];
      const failedIds = scenarios.filter((s) => !s.passed || (s.outcomeStatus && s.outcomeStatus !== "UNAFFECTED")).map((s) => s.scenarioId);
      setSelectedIds(failedIds);
      setExpandedChartId(undefined);
    } else if (error instanceof ApiError && error.status === 409) {
      setStaleWarning("Dữ liệu hoặc kế hoạch vừa thay đổi. Bạn hãy bấm kiểm tra lại nhé.");
    }
  }

  async function handleRecalculate() {
    if (!result || selectedIds.length === 0) return;
    setStaleWarning(undefined);
    const scenarios = result.stressScenarios ?? [];
    const picked = scenarios
      .filter((s) => selectedIds.includes(s.scenarioId))
      .map((s) => ({
        scenarioId: s.scenarioId,
        startMonth: s.startMonth,
        magnitudeBand: s.magnitudeBand,
        titleVi: s.titleVi,
      }));
    const rec = await onRunRecalculate({
      ...basePayload,
      expectedSnapshotVersion: result.snapshotVersion,
      selectedScenarios: picked,
    });
    if (rec) {
      setRecalcResult(rec);
      setCompareScenarioId(rec.scenarioComparisons[0]?.scenarioId);
      requestAnimationFrame(() => recommendation.current?.focus());
    } else if (recalcError instanceof ApiError && recalcError.status === 409) {
      setStaleWarning("Dữ liệu vừa thay đổi. Hãy bấm kiểm tra lại để đồng bộ kịch bản.");
    }
  }

  function toggleSelected(id: string) {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]));
    setRecalcResult(undefined);
  }

  const staleNotice =
    staleWarning ||
    (error instanceof ApiError && error.status === 409
      ? "Dữ liệu tài chính hoặc kế hoạch vừa thay đổi. Bạn hãy bấm kiểm tra lại."
      : undefined);

  const scenarios = result?.stressScenarios ?? [];
  const evidenceOnly = recalcResult?.adaptivePolicy === null;
  const activeComparison =
    recalcResult?.scenarioComparisons.find((c) => c.scenarioId === compareScenarioId) ??
    recalcResult?.scenarioComparisons[0];

  return (
    <Card className="space-y-3 border border-visor-200 bg-white">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 space-y-0.5">
          <h3 className="text-sm font-semibold text-ink">Thử kế hoạch với biến cố</h3>
          <p className="text-xs leading-relaxed text-muted">
            Xem tiền còn dùng và quỹ dự phòng khi thu nhập giảm hoặc chi phí tăng.
          </p>
        </div>
        <Button
          type="button"
          size="sm"
          variant="secondary"
          fullWidth={false}
          disabled={pending || recalcPending || goals.length === 0}
          onClick={() => void handleRunCheck()}
        >
          {pending ? "Đang thử…" : result ? "Thử lại" : "Thử các tình huống"}
        </Button>
      </div>

      {staleNotice ? <Notice tone="warn">{staleNotice}</Notice> : <ErrorNotice error={error ?? recalcError} />}

      {result && (
        <div className="space-y-3 border-t border-line pt-3">
          {/* Bước 1: Tóm tắt kết quả trên P0 */}
          <div className="space-y-2">
            <h4 className="text-sm font-semibold">
              {result.summaryVi}
            </h4>
            {scenarios.length > 0 && <>
              <p className="text-xs text-muted">Chọn tình huống bạn muốn ưu tiên.</p>
              <Button type="button" size="sm" fullWidth={false}
                disabled={recalcPending || pending || selectedIds.length === 0}
                onClick={() => void handleRecalculate()}>
                {recalcPending ? "Đang tính…" : `Tính phương án (${selectedIds.length} tình huống)`}
              </Button>
            </>}
          </div>

          {/* Danh sách 3-4 kịch bản để user xem tác động & tự tick */}
          {scenarios.length > 0 && (
            <div className="space-y-2">
              {scenarios.map((sc) => {
                const checked = selectedIds.includes(sc.scenarioId);
                const chartOpen = expandedChartId === sc.scenarioId;
                return (
                  <div
                    key={sc.scenarioId}
                    className={cn(
                      "space-y-2 rounded-field border p-3 text-xs transition-colors",
                      !sc.passed
                        ? checked
                          ? "border-visor-400 bg-visor-50/40"
                          : "border-danger-200 bg-danger-50/30"
                        : checked
                          ? "border-visor-300 bg-visor-50/30"
                          : "border-line bg-canvas",
                    )}
                  >
                    <div className="flex items-start gap-2.5">
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={recalcPending}
                        onChange={() => toggleSelected(sc.scenarioId)}
                        aria-label={`Chọn kịch bản ${sc.titleVi}`}
                        className="mt-0.5 size-4 shrink-0 cursor-pointer accent-visor-700"
                      />
                      <div className="min-w-0 flex-1 space-y-1.5">
                        <div className="flex flex-wrap items-center justify-between gap-1.5">
                          <span className="font-semibold text-ink">{sc.titleVi}</span>
                          <div className="flex items-center gap-1.5">
                            <Tag tone="white">{GROUP_LABEL_VI[sc.group]}</Tag>
                            <Tag tone={sc.outcomeStatus === "UNAFFECTED" ? "success" : "warn"}>
                              {sc.outcomeStatus ? outcomeLabels[sc.outcomeStatus] : sc.passed ? "Đủ chi" : "Thiếu tiền"}
                            </Tag>
                          </div>
                        </div>

                        <div className="space-y-1 rounded-lg bg-white px-2.5 py-2 border border-line">
                          <p className="text-ink">
                            <span className="font-semibold">Tình huống:</span> {sc.eventSummaryVi}
                          </p>
                          <p className="text-muted">
                            Quỹ dự phòng khả dụng thấp nhất {vnd(Math.max(0, sc.minEfBalanceVnd))}
                            {sc.firstFailMonth != null && ` · Từ tháng thứ ${sc.firstFailMonth}`}
                          </p>
                          <p className="text-muted">{sc.impactSummaryVi}</p>
                        </div>

                        <div className="flex items-center justify-end">
                          <button
                            type="button"
                            onClick={() => setExpandedChartId(chartOpen ? undefined : sc.scenarioId)}
                            className="text-[11px] font-semibold text-visor-700 hover:underline"
                          >
                            {chartOpen ? "Thu gọn biểu đồ" : "Xem diễn biến theo tháng"}
                          </button>
                        </div>
                      </div>
                    </div>

                    {chartOpen && sc.monthlyTrace.length > 0 && (
                      <div className="border-t border-line pt-2">
                        <StressTrajectoryChart
                          key={`${sc.scenarioId}-${result.snapshotVersion}`}
                          baselineTrace={sc.monthlyTrace}
                          safetyTargetVnd={0}
                          scenarioTitle={sc.titleVi}
                        />
                        <ScenarioTrace trace={sc.monthlyTrace} />
                      </div>
                    )}
                  </div>
                );
              })}

            </div>
          )}

          {recalcResult && (
            <div ref={recommendation} tabIndex={-1} className="space-y-3 rounded-field border border-visor-200 bg-white p-3">
              <h4 className="text-sm font-semibold">{evidenceOnly ? "Kết quả kiểm thử" : "Phương án đề xuất"}</h4>
              <p className="text-xs text-ink">{recalcResult.summaryVi}</p>
              <p className="text-xs text-muted">Lịch mô phỏng. Kế hoạch nền lưu riêng và không tự đổi khi xảy ra biến cố.</p>
              {!evidenceOnly && (
                <p className="text-xs text-ink">
                  Góp thêm quỹ trong mô phỏng: {vnd(recalcResult.recommendedAdditionalEfVnd ?? recalcResult.efNeededVnd)}.
                </p>
              )}
              {!!recalcResult.residualRisks?.length && (
                <Notice tone="warn">
                  <ul className="list-disc space-y-1 pl-4">
                    {recalcResult.residualRisks.map((risk) => <li key={risk}>{risk}</li>)}
                  </ul>
                </Notice>
              )}
              {recalcResult.monthlySchedule.length > 0 && (
                <PlannerDetails title="Mức góp trong điều kiện bình thường">
                  <PhasedContributionChart points={recalcResult.monthlySchedule} />
                  {!!recalcResult.baseGoalOutcomes?.length && <ul className="space-y-1 text-xs">
                    {recalcResult.baseGoalOutcomes.map((goal) => <li key={goal.goalId}>
                      {goal.title} · {goal.deadlineVerified ? "Hạn" : "Mốc đánh giá"} tháng {goal.evaluatedMonth}
                      {" · "}{vnd(goal.projectedBalanceVnd)}
                    </li>)}
                  </ul>}
                </PlannerDetails>
              )}
              <ul className="space-y-2">
                {recalcResult.scenarioComparisons.map((scenario) => (
                  <li key={scenario.scenarioId} className="rounded-field bg-canvas p-2.5 text-xs">
                    <p className="font-semibold">{scenario.titleVi}</p>
                    <p>{scenario.outcomeStatus ? outcomeLabels[scenario.outcomeStatus] : scenario.safePassed ? "Đủ chi" : "Thiếu tiền"}
                    {" · "}Quỹ dự phòng khả dụng thấp nhất {vnd(scenario.safeMinEfVnd)}.</p>
                    {!!scenario.recoveryMonths && <p>Tiến độ phục hồi sau {scenario.recoveryMonths} tháng.</p>}
                  </li>
                ))}
              </ul>
              {activeComparison && (
                <PlannerDetails title={evidenceOnly ? "Diễn biến theo tình huống" : "Diễn biến trước và sau theo tình huống"}>
                  <div className="flex flex-wrap gap-1.5">
                    {recalcResult.scenarioComparisons.map((scenario) => (
                      <button key={scenario.scenarioId} type="button"
                        aria-pressed={scenario.scenarioId === activeComparison.scenarioId}
                        onClick={() => setCompareScenarioId(scenario.scenarioId)}
                        className={cn("rounded-full border px-2.5 py-1.5 text-xs",
                          scenario.scenarioId === activeComparison.scenarioId
                            ? "border-visor-700 bg-visor-700 text-white" : "border-line bg-canvas")}>
                        {scenario.titleVi}
                      </button>
                    ))}
                  </div>
                  <StressTrajectoryChart
                    key={`cmp-${activeComparison.scenarioId}-${recalcResult.snapshotVersion}`}
                    baselineTrace={activeComparison.baselineTrace}
                    recommendedTrace={evidenceOnly ? undefined : activeComparison.safeTrace}
                    safetyTargetVnd={0}
                    scenarioTitle={activeComparison.titleVi}
                  />
                  <ScenarioTrace trace={activeComparison.safeTrace} />
                </PlannerDetails>
              )}
              <Button size="sm" variant="secondary" fullWidth={false} onClick={() => setRecalcResult(undefined)}>
                Giữ kế hoạch hiện tại
              </Button>
            </div>
          )}

          {/* Cơ hội tăng thu nhập (rút gọn nếu có tín hiệu) */}
          {result.opportunities.length > 0 && (
            <PlannerDetails title="Nếu bạn có thêm thu nhập bất ngờ">
              <div className="space-y-2">
                {result.opportunities.map((opp) => (
                  <div key={opp.scenarioId} className="space-y-1 rounded-lg border border-success-100 bg-white p-2.5 text-xs">
                    <span className="font-semibold text-ink">{opp.titleVi}</span>
                    <p className="leading-relaxed text-ink">
                      {opp.actionableSummaryVi ||
                        `Có thể trích thêm ${vnd(opp.extraSafeContributionVnd)} để tăng tốc mục tiêu.`}
                    </p>
                    <p className="text-[11px] text-muted">
                      {opp.conditionVi}{" "}
                      <Link href="/app/cash-flow" className="font-semibold text-visor-700 underline">
                        Cập nhật thu nhập
                      </Link>
                    </p>
                  </div>
                ))}
              </div>
            </PlannerDetails>
          )}

          <PlannerDetails title="Lưu ý & phạm vi mô phỏng">
            <ul className="list-disc space-y-1 pl-4 text-xs text-muted">
              {result.disclaimersVi.map((d) => (
                <li key={d}>{d}</li>
              ))}
            </ul>
          </PlannerDetails>
        </div>
      )}
    </Card>
  );
}
