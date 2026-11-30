import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card, Notice } from "@/components/ui/primitives";
import { plannerApi, productNames, type Goal, type Optimization, type PlanOptions, type Roadmap } from "@/core/api/planner";
import { dec, pct, vnd } from "@/core/format";
import { ErrorNotice, inputClass, usePlannerAction, Values } from "./shared";

export function PlanAnalysis({ sessionId, goals, options }: { sessionId: string; goals: Goal[]; options: PlanOptions }) {
  const api = plannerApi(sessionId);
  const [goalId, setGoalId] = useState(goals[0].goalId);
  const [result, setResult] = useState<{ type: "roadmap"; data: Roadmap } | { type: "optimization"; data: Optimization }>();
  const roadmap = usePlannerAction(api.roadmap);
  const optimize = usePlannerAction(api.optimize);
  const goal = goals.find((item) => item.goalId === goalId) ?? goals[0];
  const busy = roadmap.pending || optimize.pending;
  const [action, setAction] = useState<"roadmap" | "optimization">();

  return (
    <section aria-label="Mô phỏng kế hoạch" className="flex flex-col gap-3">
      <Card className="flex flex-col gap-3">
        <h2 className="font-semibold">Mô phỏng theo mục tiêu</h2>
        <label className="flex flex-col gap-1.5 text-sm font-semibold">Mục tiêu mô phỏng
          <select className={inputClass} value={goal.goalId} disabled={busy} onChange={(event) => {
            setGoalId(event.target.value);
            setResult(undefined);
            setAction(undefined);
          }}>
            {goals.map((item) => <option key={item.goalId} value={item.goalId}>{item.title}</option>)}
          </select>
        </label>
        <Button variant="secondary" disabled={busy} onClick={async () => {
          setResult(undefined);
          setAction("roadmap");
          const data = await roadmap.submit(goal, options);
          if (data) setResult({ type: "roadmap", data });
        }}>{roadmap.pending ? "Đang tính lộ trình…" : "Xem lộ trình 3 pha"}</Button>
        <Button variant="secondary" disabled={busy} onClick={async () => {
          setResult(undefined);
          setAction("optimization");
          const data = await optimize.submit(goal, options);
          if (data) setResult({ type: "optimization", data });
        }}>{optimize.pending ? "Đang kiểm chứng…" : "Tối ưu lãi và kiểm chứng LP"}</Button>
        <ErrorNotice error={action === "roadmap" ? roadmap.error : action === "optimization" ? optimize.error : undefined} />
      </Card>
      {result?.type === "roadmap" && <RoadmapDetails data={result.data} />}
      {result?.type === "optimization" && <OptimizationDetails data={result.data} />}
    </section>
  );
}

function RoadmapDetails({ data }: { data: Roadmap }) {
  return (
    <Card className="flex flex-col gap-3" aria-live="polite">
      <h2 className="font-semibold">Lộ trình 3 pha</h2>
      {data.isWhatIfSimulation && <Notice tone="info">[Kịch bản giả định]</Notice>}
      <Values rows={[
        ["Ngân sách mô phỏng", vnd(data.monthlyBudgetVnd)],
        ["Quỹ khẩn cấp", `${vnd(data.efCurrentVnd)} / ${vnd(data.efTargetVnd)}`],
        ["Giá trị mục tiêu cuối kỳ", vnd(data.projectedGoalValueVnd)],
        [data.isFeasible ? "Khả thi theo mô phỏng" : "Còn thiếu tại ngày đích", data.isFeasible ? "Đạt mục tiêu" : vnd(data.shortfallVnd)],
        ...(data.glidePathStartMonth !== null ? [["Bắt đầu hạ cánh", `Tháng ${data.glidePathStartMonth}`] as [string, string]] : []),
      ]} />
      {(data.transitionMonthEfVnd > 0 || data.transitionMonthGoalVnd > 0) && <Notice tone="info">
        Kỳ hoàn tất quỹ góp {vnd(data.transitionMonthEfVnd)} vào quỹ và {vnd(data.transitionMonthGoalVnd)} vào mục tiêu trong kỳ hạn.
      </Notice>}
      {data.phases.length > 0 && <ol className="flex flex-col gap-2">
        {data.phases.map((phase) => (
          <li key={`${phase.phase}-${phase.startMonth}-${phase.endMonth}`} className="rounded-xl border border-line p-3 text-sm">
            <h3 className="font-semibold">{phase.name}</h3>
            <p>Tháng {phase.startMonth}{phase.endMonth !== phase.startMonth ? `–${phase.endMonth}` : ""} · {vnd(phase.monthlyContributionVnd)}/tháng</p>
            <p>Lợi suất giả định {dec(phase.annualRatePct)}%/năm</p>
            <Values rows={Object.entries(phase.allocations).map(([product, weight]) => [
              productNames[product] ?? product, pct(weight),
            ])} />
            <p className="text-xs text-muted">{phase.note}</p>
          </li>
        ))}
      </ol>}
      {data.suggestedExtendedHorizonMonths !== null && <p className="text-sm">Kỳ hạn tham khảo để xem thử: {data.suggestedExtendedHorizonMonths} tháng.</p>}
      {data.edgeCaseNotes.map((note, index) => <p className="text-xs text-muted" key={index}>{note}</p>)}
    </Card>
  );
}

function OptimizationDetails({ data }: { data: Optimization }) {
  const { certificate, metrics } = data;
  return (
    <Card className="flex flex-col gap-3" aria-live="polite">
      <h2 className="font-semibold">So sánh chiến lược</h2>
      <Values rows={[
        ["Ngân sách mô phỏng", vnd(data.monthlyBudgetVnd)],
        ["Mức góp mục tiêu dự kiến", vnd(data.monthlyPlannedVnd)],
        ["Mức góp cần thiết", vnd(data.monthlyRequiredVnd)],
        ["Phần dành cho quỹ khẩn cấp", vnd(data.emergencyReserveVnd)],
        ["Mức rủi ro áp dụng", data.effectiveRiskLevel],
      ]} />
      <div className="overflow-x-auto" tabIndex={0} aria-label="Bảng so sánh, cuộn ngang để xem đủ cột">
        <table className="w-full min-w-[31rem] text-left text-xs">
          <caption className="sr-only">So sánh dự phóng bốn chiến lược</caption>
          <thead><tr className="border-b border-line">
            <th scope="col" className="p-2">Chiến lược</th>
            <th scope="col" className="p-2 text-right">Giá trị dự phóng</th>
            <th scope="col" className="p-2 text-right">Thuế ước tính</th>
            <th scope="col" className="p-2 text-right">Giá trị ròng</th>
            <th scope="col" className="p-2 text-right">Kịch bản bất lợi</th>
          </tr></thead>
          <tbody>{data.strategies.map((item) => <tr key={item.strategy} className="border-b border-line">
            <th scope="row" className="p-2 font-semibold">
              {item.label}<br /><span className="font-normal text-muted">{dec(item.annualReturnPct)}%/năm</span>
            </th>
            <td className="p-2 text-right">{vnd(item.projectedValueVnd)}</td>
            <td className="p-2 text-right">{vnd(item.estimatedRedemptionTaxVnd)}</td>
            <td className="p-2 text-right font-semibold">{vnd(item.netProjectedValueVnd)}</td>
            <td className="p-2 text-right">{vnd(item.pessimisticValueVnd)}</td>
          </tr>)}</tbody>
        </table>
      </div>
      <p className="text-xs text-muted">Giá trị ròng đã tính thuế bán chứng chỉ quỹ giả định 0,1% khi có bán.</p>
      {data.optimizedAllocations.length > 0 && <Values rows={data.optimizedAllocations.map((item) => [
        productNames[item.productId] ?? item.name, `${vnd(item.monthlyVnd)} · ${pct(item.weight)}`,
      ])} />}
      <h3 className="font-semibold">6 nhóm chỉ số benchmark</h3>
      <Values rows={[
        ["Chênh lệch giá trị so với tiền mặt / tiết kiệm / bảng tĩnh",
          [metrics.wealthUpliftVsCashVnd, metrics.wealthUpliftVsSavingsVnd, metrics.wealthUpliftVsStaticVnd].map(vnd).join(" / ")],
        ["Kiểm chứng Pareto / chênh lệch LP",
          <>{certificate.isParetoEfficient ? "Đạt trên lưới 5%" : "Chưa đạt"} · {dec(certificate.optimalityGapBps)} bps</>],
        ["Tỷ số Calmar", metrics.calmarRatio == null ? "—" : dec(metrics.calmarRatio)],
        ["Tỷ lệ vốn phân bổ", pct(metrics.capitalUtilizationRatio)],
        ["Thời gian / mức góp tháng tiết kiệm so với tiền mặt",
          `${metrics.monthsSavedVsCash} tháng / ${vnd(metrics.monthlyContributionSavedVsCashVnd)}`],
        ["Độ phủ kịch bản bất lợi", pct(metrics.pessimisticCoverageRatio)],
      ]} />
      <Notice tone={certificate.constraintsPassed && certificate.isParetoEfficient ? "success" : "info"}>
        <strong>Chứng chỉ LP · {certificate.constraintsPassed ? "Đạt ràng buộc" : "Chưa đạt ràng buộc"}</strong>
        <p>{certificate.summary}</p>
        <p>Cận lợi suất {dec(certificate.lpMaxAnnualReturnPct)}%/năm · {certificate.dominatingCandidates}/{certificate.evaluatedCandidates} phương án trội hơn.</p>
      </Notice>
    </Card>
  );
}
