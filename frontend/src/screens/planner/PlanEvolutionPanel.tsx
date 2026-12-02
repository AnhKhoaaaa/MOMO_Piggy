"use client";

import { useState } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/Button";
import { Card, Notice, Tag } from "@/components/ui/primitives";
import { ApiError } from "@/core/api/client";
import type { EvolutionResult, Goal, Simulation } from "@/core/api/planner";
import { vnd } from "@/core/format";
import { ErrorNotice, PlannerDetails, Values } from "./shared";

interface PlanEvolutionPanelProps {
  planKey: string;
  planId: string | null;
  goals: Goal[];
  riskLevel: number;
  displayPlan: Simulation;
  onRunEvolve: (input: {
    planId?: string | null;
    goals?: Goal[];
    riskLevel?: number;
    skipEmergencyFund?: boolean;
    monthlyBudgetOverrideVnd?: number | null;
    expectedSnapshotVersion?: string | null;
  }) => Promise<EvolutionResult | undefined>;
  pending: boolean;
  error: Error | undefined;
}

const SOURCE_LABELS: Record<string, string> = {
  BASE: "Cơ sở",
  MANDATORY_RULE: "Bắt buộc",
  AI: "AI sinh",
  RULE_FALLBACK: "Quy tắc",
};

const STATUS_BADGE: Record<
  EvolutionResult["status"],
  { label: string; tone: "success" | "white" | "warn" }
> = {
  recommended: { label: "Có đề xuất bền hơn P0", tone: "success" },
  unchanged: { label: "Giữ nguyên P0", tone: "white" },
  review_required: { label: "Cần rà soát", tone: "warn" },
  unavailable: { label: "Chưa khả dụng", tone: "warn" },
};

export function PlanEvolutionPanel({
  planId,
  goals,
  riskLevel,
  displayPlan,
  onRunEvolve,
  pending,
  error,
}: Omit<PlanEvolutionPanelProps, "planKey">) {
  const [result, setResult] = useState<EvolutionResult>();
  const [staleWarning, setStaleWarning] = useState<string>();

  async function handleRunCheck(checkVersion = false) {
    setStaleWarning(undefined);
    const res = await onRunEvolve({
      planId,
      goals,
      riskLevel,
      skipEmergencyFund: displayPlan.skipEmergencyFund ?? false,
      monthlyBudgetOverrideVnd: displayPlan.monthlyBudgetOverrideVnd ?? null,
      expectedSnapshotVersion: checkVersion ? result?.snapshotVersion ?? null : null,
    });
    if (res) {
      setResult(res);
    } else if (error instanceof ApiError && error.status === 409) {
      setStaleWarning("Dữ liệu hoặc kế hoạch đã thay đổi. Vui lòng bấm «Kiểm thử kế hoạch» lại.");
    }
  }

  const staleNotice =
    staleWarning ||
    (error instanceof ApiError && error.status === 409
      ? "Dữ liệu tài chính hoặc kế hoạch vừa thay đổi. Hãy bấm kiểm thử lại trên bản mới nhất."
      : undefined);

  const badge = result ? STATUS_BADGE[result.status] : null;
  const p0 = result?.baselineEvaluation ?? null;
  const rec = result?.recommendedEvaluation ?? null;
  const deltas = result?.comparisonDeltas ?? null;

  return (
    <Card className="space-y-3 border border-visor-200 bg-white">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 space-y-0.5">
          <h3 className="text-sm font-semibold text-ink">Kiểm thử sức chống chịu (Xem trước)</h3>
          <p className="text-xs leading-relaxed text-muted">
            Mô phỏng biến cố bất lợi và cơ hội thu nhập theo tháng trên bản sao chỉ đọc, chưa thay đổi kế hoạch đã lưu.
          </p>
        </div>
        <Button
          type="button"
          size="sm"
          variant="secondary"
          fullWidth={false}
          disabled={pending || goals.length === 0}
          onClick={() => void handleRunCheck(false)}
        >
          {pending ? "Đang kiểm thử…" : result ? "Kiểm thử lại" : "Kiểm thử kế hoạch"}
        </Button>
      </div>

      {staleNotice ? <Notice tone="warn">{staleNotice}</Notice> : <ErrorNotice error={error} />}

      {result && badge && (
        <div className="space-y-3 border-t border-line pt-3">
          <div className="flex flex-wrap items-center gap-2">
            <Tag tone={badge.tone}>{badge.label}</Tag>
            {result.fallbackUsed && <Tag tone="white">Đã dùng quy tắc dự phòng</Tag>}
            <span className="ml-auto text-[11px] text-muted">
              {result.roundsCompleted} vòng · {result.simulationsRun} mô phỏng · {result.horizonMonths} tháng
            </span>
          </div>

          <p className="text-xs leading-relaxed text-ink">{result.summaryVi}</p>

          {p0 && (
            <div className="grid gap-2 sm:grid-cols-2">
              <div className="rounded-field border border-line bg-canvas p-2.5 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <strong className="text-xs text-ink">Kế hoạch gốc P0</strong>
                  <Tag tone={p0.passedAllHardGates ? "success" : "warn"}>
                    {p0.passedAllHardGates ? "Qua gate cứng" : "Vi phạm gate"}
                  </Tag>
                </div>
                <Values
                  rows={[
                    ["Góp tháng đầu", vnd(displayPlan.plannedMonthlyVnd)],
                    ["Thiếu hụt dự phòng tệ nhất", vnd(p0.worstAdverseEfShortfallVnd)],
                    [
                      "Tháng đầu bị ảnh hưởng",
                      p0.firstAffectedMonth != null ? `Tháng ${p0.firstAffectedMonth}` : "Không",
                    ],
                  ]}
                />
              </div>

              {rec && deltas && (
                <div className="rounded-field border border-visor-200 bg-visor-50/70 p-2.5 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <strong className="text-xs text-visor-700">Đề xuất cải tiến</strong>
                    <Tag tone="success">Qua toàn bộ gate</Tag>
                  </div>
                  <Values
                    rows={[
                      [
                        "Chênh lệch góp tháng 1",
                        `${deltas.firstMonthContributionDeltaVnd >= 0 ? "+" : ""}${vnd(deltas.firstMonthContributionDeltaVnd)}`,
                      ],
                      ["Thiếu hụt dự phòng tệ nhất", vnd(rec.worstAdverseEfShortfallVnd)],
                      ["Giảm thiếu hụt dự phòng", vnd(deltas.worstEfShortfallReductionVnd)],
                    ]}
                  />
                  {result.recommendedPhasedSummary && (
                    <p className="text-[11px] font-medium text-visor-700">
                      {result.recommendedPhasedSummary.descriptionVi}
                    </p>
                  )}
                </div>
              )}
            </div>
          )}

          {p0 && p0.adverseEvaluations.length > 0 && (
            <PlannerDetails title={`Kịch bản bất lợi đã kiểm thử (${p0.adverseEvaluations.length})`}>
              <ul className="space-y-2 text-xs">
                {(rec ?? p0).adverseEvaluations.map((ev) => {
                  const baseEv = p0.adverseEvaluations.find((item) => item.scenarioId === ev.scenarioId);
                  return (
                    <li key={ev.scenarioId} className="rounded-lg border border-line bg-canvas p-2.5 space-y-1">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-ink">{ev.titleVi}</span>
                        <Tag tone="white">{SOURCE_LABELS[ev.source] ?? ev.source}</Tag>
                      </div>
                      <p className="text-muted">
                        Dự phòng thấp nhất:{" "}
                        <strong className="text-ink tnum">{vnd(ev.minEfBalanceVnd)}</strong>
                        {baseEv && rec && baseEv.worstEfShortfallVnd !== ev.worstEfShortfallVnd && (
                          <>
                            {" "}
                            · Thiếu hụt:{" "}
                            <span className="line-through tnum">{vnd(baseEv.worstEfShortfallVnd)}</span>{" "}
                            → <strong className="text-success-700 tnum">{vnd(ev.worstEfShortfallVnd)}</strong>
                          </>
                        )}
                      </p>
                      {ev.gateViolations.map((g) => (
                        <p key={`${ev.scenarioId}-${g.gateCode}`} className="text-danger-700">
                          {g.messageVi}
                        </p>
                      ))}
                    </li>
                  );
                })}
              </ul>
            </PlannerDetails>
          )}

          {result.opportunities.length > 0 && (
            <div className="space-y-2 rounded-field border border-success-200 bg-success-50/70 p-3">
              <div className="flex items-center justify-between gap-2">
                <strong className="text-xs font-semibold text-success-700">
                  Cơ hội có điều kiện (tách khỏi điểm chống chịu)
                </strong>
                <Tag tone={result.opportunities[0].evidenceStatus === "HYPOTHESIS" ? "white" : "warn"}>
                  {result.opportunities[0].evidenceStatus === "HYPOTHESIS" ? "Giả thuyết" : "Giả định"}
                </Tag>
              </div>
              {result.opportunities.map((opp) => (
                <div key={opp.scenarioId} className="space-y-1 rounded-lg bg-white p-2.5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-ink">{opp.titleVi}</span>
                    <span className="text-[11px] text-muted">{SOURCE_LABELS[opp.source] ?? opp.source}</span>
                  </div>
                  <p className="text-muted">{opp.conditionVi}</p>
                  <p className="font-medium text-ink">
                    Góp bổ sung an toàn: <strong className="tnum">{vnd(opp.extraSafeContributionVnd)}</strong>
                    {opp.monthsSaved > 0 && ` · Rút ngắn khoảng ${opp.monthsSaved} tháng`}
                  </p>
                  {opp.confirmationPromptVi && (
                    <p className="text-[11px] text-visor-700">
                      {opp.confirmationPromptVi}{" "}
                      <Link href="/app/cash-flow" className="font-semibold underline">
                        Cập nhật nguồn thu
                      </Link>
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}

          {result.disclaimersVi.length > 0 && (
            <ul className="space-y-0.5 text-[11px] leading-relaxed text-muted">
              {result.disclaimersVi.map((note) => (
                <li key={note}>• {note}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Card>
  );
}
