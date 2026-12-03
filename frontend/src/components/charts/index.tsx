"use client";
import { useId, useState } from "react";
import type { FundSegment, MonthFlow, ProjectionPoint } from "@/core/types";
import { dec, pct, vnd } from "@/core/format";
import type { EvolutionMonthlyTracePoint, MonthlySchedulePoint, Simulation } from "@/core/api/planner";
import { cn } from "@/lib/cn";

const compactAmount = new Intl.NumberFormat("vi-VN", { notation: "compact", maximumFractionDigits: 1 });

/* ---------- Thu/chi 3 tháng (US2.02) ---------- */
type CashflowColumn = { month: string; direction: "INFLOW" | "OUTFLOW" };

export function CashflowBars({ months, getBreakdown }: {
  months: MonthFlow[];
  getBreakdown?: (column: CashflowColumn) => { label: string; amountVnd: number }[] | undefined;
}) {
  const tooltipId = useId();
  const [hovered, setHovered] = useState<CashflowColumn>();
  const [focused, setFocused] = useState<CashflowColumn>();
  const [tapped, setTapped] = useState<CashflowColumn>();
  const selected = hovered ?? focused ?? tapped;
  const selectedMonth = months.find((month) => month.id === selected?.month);
  const rows = selected && getBreakdown?.(selected);
  const max = Math.max(...months.map((m) => Math.max(m.income, m.spend + m.shock)), 1);
  const H = 96;
  const label = months
    .map((m) => `${m.label} thu ${vnd(m.income)}, chi ${vnd(m.spend + m.shock)}`)
    .join(". ");
  return (
    <div role={getBreakdown ? "group" : "img"} aria-label={getBreakdown ? "Nguồn thu và nhóm chi theo tháng" : label}
      onPointerLeave={() => setHovered(undefined)}
      onKeyDown={(event) => { if (event.key === "Escape") { setHovered(undefined); setFocused(undefined); setTapped(undefined); } }}
      className="relative grid gap-1 pt-2"
      style={{ gridTemplateColumns: `repeat(${Math.max(1, months.length)}, minmax(0, 1fr))` }}>
      {months.map((m) => (
        <div key={m.id} className="flex min-w-0 flex-col items-center gap-1">
          <div className="flex w-full items-end justify-center gap-px border-b border-line">
            {(["INFLOW", "OUTFLOW"] as const).map((direction) => {
              const income = direction === "INFLOW";
              const amount = income ? m.income : m.spend + m.shock;
              const active = selected?.month === m.id && selected.direction === direction;
              const columnKey = { month: m.id, direction };
              const column = <>
                <span aria-hidden="true" className="text-center text-[10px] leading-tight font-semibold whitespace-nowrap tnum">{compactAmount.format(amount)}</span>
                <span className="piggy-chart-bar flex w-[min(100%,1.5rem)] flex-col justify-end overflow-hidden rounded-t" style={{ height: amount / max * H }}>
                  {!income && m.shock > 0 && <span className="w-full shrink-0 bg-pink-400" style={{ height: m.shock / max * H }} />}
                  <span className={cn("w-full flex-1", income ? "bg-visor-200" : "bg-ink")} />
                </span>
              </>;
              const className = cn("flex min-w-0 basis-9 flex-col items-center justify-end gap-1 rounded-t-md", active && "bg-visor-50");
              return getBreakdown
                ? <button key={direction} type="button" style={{ minHeight: H + 22 }} className={className}
                    aria-label={`${income ? "Thu" : "Chi"} ${m.label} · ${vnd(amount)}`}
                    aria-describedby={active ? tooltipId : undefined}
                    onPointerEnter={(event) => { if (event.pointerType === "mouse") setHovered(columnKey); }}
                    onFocus={(event) => { if (event.currentTarget.matches(":focus-visible")) setFocused(columnKey); }}
                    onBlur={() => { setFocused(undefined); setTapped(undefined); }}
                    onClick={() => { if (!hovered && !focused) setTapped(active ? undefined : columnKey); }}>
                    {column}
                  </button>
                : <span key={direction} className={className} style={{ minHeight: H + 22 }}>{column}</span>;
            })}
          </div>
          <span className="text-[11px] text-muted">{m.label}</span>
        </div>
      ))}
      {selected && selectedMonth && (
        <div id={tooltipId} role="tooltip" className="piggy-chart-tooltip pointer-events-none absolute inset-x-0 bottom-full z-10 mx-auto w-full max-w-72 rounded-field border border-line bg-ink px-3 py-2.5 text-xs text-white shadow-bubble">
          <div className="flex flex-wrap justify-between gap-x-2 font-semibold">
            <span>{selected.direction === "INFLOW" ? "Nguồn thu" : "Khoản chi"} · {selectedMonth.label}</span>
            <span className="tnum">{vnd(selected.direction === "INFLOW" ? selectedMonth.income : selectedMonth.spend + selectedMonth.shock)}</span>
          </div>
          {rows?.length ? (
            <dl className="mt-1.5 space-y-1 border-t border-white/20 pt-1.5 text-visor-50">
              {rows.map((row) => <div key={row.label} className="flex flex-wrap justify-between gap-x-2">
                <dt>{row.label}</dt><dd className="ml-auto font-medium tnum">{vnd(row.amountVnd)}</dd>
              </div>)}
            </dl>
          ) : <p className="mt-1 text-visor-50">{rows ? "Chưa có giao dịch." : "Chưa có chi tiết theo nhóm."}</p>}
        </div>
      )}
    </div>
  );
}

export function Legend({ items }: { items: { label: string; className: string; dashed?: boolean }[] }) {
  return (
    <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
      {items.map((i) => (
        <span key={i.label} className="flex items-center gap-1 text-[11px] text-muted">
          <span className={cn(i.dashed ? "h-0 w-3.5 border-t-2 border-dashed" : "size-2.5 rounded-[3px]", i.className)} />
          {i.label}
        </span>
      ))}
    </span>
  );
}

export function SimulationChart({
  points,
  selectedMonth,
  onSelect,
}: {
  points: Simulation["projectionSeries"];
  selectedMonth: number;
  goalProjections?: Simulation["goalProjections"];
  onSelect?: (month: number) => void;
}) {
  const [hovering, setHovering] = useState(false);
  const months = points.at(-1)?.month ?? 0;
  const width = 340;
  const height = 148;
  const max = Math.max(1, ...points.map((p) => Math.max(p.principalVnd, p.expectedVnd, p.pessimisticVnd)));
  const monthX = (month: number) => 4 + (width - 8) * month / Math.max(1, months);
  const valueY = (value: number) => height - 8 - (height - 16) * value / max;
  const series = [
    { key: "principalVnd", label: "Vốn gốc dự kiến", color: "#6856ba", style: "bg-[#6856ba]", dash: "" },
    { key: "expectedVnd", label: "Tổng dự kiến", color: "#b71967", style: "bg-[#b71967]", dash: "" },
    { key: "pessimisticVnd", label: "Bất lợi", color: "#655878", style: "border-[#655878]", dash: "5 4" },
  ] as const;
  const visibleSeries = series.filter((line) =>
    line.key !== "pessimisticVnd" || points.some((point) => point.pessimisticVnd !== point.expectedVnd),
  );
  const selected = points.find((point) => point.month === selectedMonth);
  const ticks = [...new Set([0, ...points.filter((_, i) => i % Math.max(1, Math.ceil((points.length - 1) / 5)) === 0).map((point) => point.month), months])];

  function selectAt(event: React.PointerEvent<SVGSVGElement>) {
    if (!onSelect || !points.length) return;
    const bounds = event.currentTarget.getBoundingClientRect();
    const position = (event.clientX - bounds.left) * width / bounds.width;
    const month = (position - 4) / (width - 8) * months;
    onSelect(points.reduce((near, point) => Math.abs(point.month - month) < Math.abs(near.month - month) ? point : near).month);
  }
  return <div className="space-y-2">
    <Legend items={visibleSeries.map((line) => ({ label: line.label, className: line.style, dashed: !!line.dash }))} />
    <div className="relative">
    <svg role="img" aria-label="Biểu đồ vốn gốc và tổng giá trị dự kiến theo tháng"
      onPointerMove={onSelect ? selectAt : undefined} onPointerDown={onSelect ? selectAt : undefined}
      onPointerEnter={onSelect ? (event) => setHovering(event.pointerType === "mouse") : undefined}
      onPointerLeave={onSelect ? () => setHovering(false) : undefined}
      viewBox={`0 0 ${width} ${height}`} className={cn("w-full", onSelect && "cursor-crosshair")}>
      {[0, 0.5, 1].map((ratio) => <line key={ratio} x1={4} x2={width - 4} y1={valueY(max * ratio)}
        y2={valueY(max * ratio)} stroke="#ddd8e8" />)}
      <line x1={monthX(selectedMonth)} x2={monthX(selectedMonth)} y1={6} y2={height - 8} stroke="#ccc3db" />
      {visibleSeries.map((line) => <polyline key={line.key} fill="none" stroke={line.color} strokeWidth="2"
        strokeDasharray={line.dash || undefined}
        points={points.map((p) => `${monthX(p.month)},${valueY(p[line.key])}`).join(" ")} />)}
      {selected && visibleSeries.map((line) => <circle key={line.key} cx={monthX(selected.month)} cy={valueY(selected[line.key])} r={3} fill={line.color} stroke="white" />)}
    </svg>
    {hovering && selected && <div aria-hidden="true" className={cn("pointer-events-none absolute top-1 z-10 w-60 max-w-[82%] rounded-field border border-visor-200 bg-white/95 p-2.5 text-[11px] shadow-bubble", selectedMonth <= months / 2 ? "right-1" : "left-1")}>
      <div className="flex items-center justify-between gap-2">
        <strong className="text-ink">{selected.month ? `Tháng ${selected.month}` : "Ban đầu"}</strong>
        <span className="text-[10px] font-semibold text-visor-700 tnum">{vnd(selected.expectedVnd)}</span>
      </div>
      <div className="mt-1 space-y-0.5 text-[10px] text-muted">
        <p className="flex justify-between gap-2"><span>Vốn gốc dự kiến ở mốc này</span><strong className="text-ink tnum">{vnd(selected.principalVnd)}</strong></p>
        <p className="flex justify-between gap-2"><span>Tổng dự kiến</span><strong className="text-[#b71967] tnum">{vnd(selected.expectedVnd)}</strong></p>
      </div>
      {(selected.goalValues?.length ?? 0) > 0 && (
        <div className="mt-1.5 space-y-1.5 border-t border-line pt-1.5">
          <p className="text-[10px] font-semibold text-ink">Tiến độ dự kiến</p>
          {selected.goalValues?.map((gv) => {
            const done = gv.progressRatio >= 0.99;
            return (
              <div key={gv.goalId} className="space-y-0.5">
                <div className="flex items-center justify-between gap-1.5 text-[10px]">
                  <span className="truncate font-medium text-ink">{gv.title}</span>
                  <span className={cn("shrink-0 font-semibold tnum", done ? "text-success-700" : "text-visor-700")}>
                    {pct(gv.progressRatio)}{done ? " · Đạt đích" : ""}
                  </span>
                </div>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-visor-100">
                  <div
                    className={cn("h-full rounded-full transition-all", done ? "bg-success-600" : "bg-visor-700")}
                    style={{ width: `${Math.min(100, Math.round(gv.progressRatio * 100))}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>}
    </div>
    <div className="flex justify-between text-[10px] text-muted">{ticks.map((month) => <span key={month}>{month === 0 ? "Ban đầu" : `T${month}`}</span>)}</div>
  </div>;
}

/* ---------- Mức góp mục tiêu theo tháng khi gặp biến cố (Idea #15) ---------- */
export function simulatedGoalContribution(point: EvolutionMonthlyTracePoint) {
  return point.actualContributionVnd ?? point.plannedContributionVnd;
}

export function StressTrajectoryChart({
  baselineTrace,
  recommendedTrace,
  scenarioTitle,
  startMonth,
}: {
  baselineTrace: EvolutionMonthlyTracePoint[];
  recommendedTrace?: EvolutionMonthlyTracePoint[] | null;
  safetyTargetVnd: number;
  scenarioTitle: string;
  startMonth?: number;
}) {
  const contribOf = simulatedGoalContribution;
  const baselineLabel = "Giữ kế hoạch gốc";
  const recommendationLabel = "Sau điều chỉnh";

  const [selectedIdx, setSelectedIdx] = useState<number>(() => {
    if (!baselineTrace.length) return 0;
    const eventIdx = baselineTrace.findIndex((point) => point.monthIndex === startMonth);
    if (eventIdx >= 0) return eventIdx;
    let worst = 0;
    baselineTrace.forEach((pt, idx) => {
      if (contribOf(pt) < contribOf(baselineTrace[worst])) worst = idx;
    });
    return worst;
  });

  if (!baselineTrace.length) return null;

  const width = 340;
  const height = 148;
  const padL = 34;
  const padR = 10;
  const padT = 12;
  const padB = 18;
  const allContribs = [
    0,
    ...baselineTrace.map(contribOf),
    ...(recommendedTrace?.map(contribOf) ?? []),
  ];
  const minVal = 0;
  const maxVal = Math.max(1_000_000, ...allContribs);
  const span = Math.max(1, maxVal - minVal);
  const months = baselineTrace.length;
  const xAt = (idx: number) =>
    months === 1 ? (padL + width - padR) / 2 : padL + ((width - padL - padR) * idx) / (months - 1);
  const yAt = (val: number) => height - padB - ((height - padT - padB) * (val - minVal)) / span;
  const maxIncome = Math.max(...baselineTrace.map((pt) => pt.incomeVnd));

  const safeIdx = Math.min(baselineTrace.length - 1, Math.max(0, selectedIdx));
  const basePt = baselineTrace[safeIdx];
  const recPt = recommendedTrace?.[safeIdx];

  function selectAt(event: React.PointerEvent<SVGSVGElement>) {
    if (months <= 1) return;
    const bounds = event.currentTarget.getBoundingClientRect();
    const pos = ((event.clientX - bounds.left) * width) / bounds.width;
    const ratio = Math.min(1, Math.max(0, (pos - padL) / (width - padL - padR)));
    setSelectedIdx(Math.round(ratio * (months - 1)));
  }

  return (
    <div className="space-y-2">
      <Legend
        items={[
          { label: baselineLabel, className: recommendedTrace ? "border-[#655878]" : "bg-[#655878]", dashed: !!recommendedTrace },
          ...(recommendedTrace ? [{ label: recommendationLabel, className: "bg-[#16a34a]" }] : []),
          { label: "Tháng biến cố", className: "bg-[#b71967]" },
        ]}
      />
      <div className="relative rounded-field border border-line bg-white p-2">
        <svg
          role="img"
          aria-label={`Biểu đồ mức góp mục tiêu theo tháng trong kịch bản ${scenarioTitle}`}
          viewBox={`0 0 ${width} ${height}`}
          className="w-full cursor-crosshair"
          onPointerMove={selectAt}
          onPointerDown={selectAt}
        >
          {[0, 0.5, 1].map((ratio) => {
            const val = Math.round(maxVal * ratio);
            const y = yAt(val);
            return (
              <g key={ratio}>
                <line x1={padL} x2={width - padR} y1={y} y2={y} stroke="#ebe6f3" strokeDasharray={ratio === 0 ? undefined : "3 3"} />
                <text x={padL - 4} y={y + 3} textAnchor="end" fontSize="9" fill="#655878">
                  {val === 0 ? "0" : compactAmount.format(val)}
                </text>
              </g>
            );
          })}
          <line x1={xAt(safeIdx)} x2={xAt(safeIdx)} y1={padT - 4} y2={height - padB} stroke="#ccc3db" />
          <polyline
            fill="none"
            stroke="#655878"
            strokeWidth={recommendedTrace ? "2" : "2.4"}
            strokeDasharray={recommendedTrace ? "5 4" : undefined}
            points={baselineTrace.map((pt, i) => `${xAt(i)},${yAt(contribOf(pt))}`).join(" ")}
          />
          {recommendedTrace && (
            <polyline
              fill="none"
              stroke="#16a34a"
              strokeWidth="2.6"
              points={recommendedTrace.map((pt, i) => `${xAt(i)},${yAt(contribOf(pt))}`).join(" ")}
            />
          )}
          {baselineTrace.map((pt, i) => {
            const isShock = pt.monthIndex === startMonth || pt.unexpectedExpenseVnd > 0 || (pt.monthIndex > 1 && pt.incomeVnd < maxIncome);
            const recommendationPoint = recommendedTrace?.[i];
            const yVal = contribOf(recommendationPoint ?? pt);
            if (isShock) {
              return (
                <circle
                  key={`shock-${pt.monthIndex}`}
                  cx={xAt(i)}
                  cy={yAt(yVal)}
                  r={3.8}
                  fill="#b71967"
                  stroke="white"
                  strokeWidth="1.2"
                />
              );
            }
            if (recommendationPoint && yVal > contribOf(pt)) {
              return (
                <circle
                  key={`catchup-${pt.monthIndex}`}
                  cx={xAt(i)}
                  cy={yAt(yVal)}
                  r={3.2}
                  fill="#16a34a"
                  stroke="white"
                  strokeWidth="1.2"
                />
              );
            }
            return null;
          })}
          {baselineTrace.map((pt, i) => (
            (i === 0 || i === months - 1 || i % 2 === 1) && (
              <text key={`tick-${pt.monthIndex}`} x={xAt(i)} y={height - 4} textAnchor="middle" fontSize="9" fill="#655878">
                T{pt.monthIndex}
              </text>
            )
          ))}
          <circle cx={xAt(safeIdx)} cy={yAt(contribOf(basePt))} r={3.5} fill="#655878" stroke="white" />
          {recPt && <circle cx={xAt(safeIdx)} cy={yAt(contribOf(recPt))} r={4} fill="#16a34a" stroke="white" />}
        </svg>
      </div>
      <div className="space-y-2 rounded-field border border-line bg-white p-3 text-xs">
        <label className="flex flex-wrap items-center justify-between gap-2">
          <span className="font-semibold">Mô phỏng tháng {basePt.monthIndex}</span>
          <select className="rounded-field border border-line bg-white px-2 py-1.5"
            aria-label="Chọn tháng xem biểu đồ biến cố" value={safeIdx} onChange={(event) => setSelectedIdx(Number(event.target.value))}>
            {baselineTrace.map((point, index) => <option key={point.monthIndex} value={index}>Tháng {point.monthIndex}</option>)}
          </select>
        </label>
        {basePt.unexpectedExpenseVnd > 0 && (
          <p className="font-medium text-danger-700">Phát sinh chi đột xuất {vnd(basePt.unexpectedExpenseVnd)}</p>
        )}
        {basePt.monthIndex > 1 && basePt.incomeVnd < maxIncome && (
          <p className="font-medium text-danger-700">Thu nhập tháng này giảm còn {vnd(basePt.incomeVnd)}</p>
        )}
        <dl className="grid gap-x-4 gap-y-2 min-[350px]:grid-cols-2">
          <div className="min-w-0">
            <dt className="text-muted">Mức góp theo kế hoạch gốc</dt>
            <dd className="mt-0.5 font-semibold wrap-anywhere tnum">{vnd(basePt.plannedContributionVnd)}</dd>
          </div>
          <div className="min-w-0">
            <dt className="text-muted">Góp được khi giữ kế hoạch gốc</dt>
            <dd className="mt-0.5 font-semibold wrap-anywhere tnum">{vnd(contribOf(basePt))}</dd>
          </div>
          {recPt && (
            <div className="min-w-0">
              <dt className="text-muted">Góp được sau điều chỉnh</dt>
              <dd className="mt-0.5 font-semibold text-success-700 wrap-anywhere tnum">{vnd(contribOf(recPt))}</dd>
            </div>
          )}
          <div className="min-w-0">
            <dt className="text-muted">Tiền còn dùng cuối tháng</dt>
            <dd className="mt-0.5 font-semibold wrap-anywhere tnum">
              {(recPt?.closingAvailableCashVnd ?? basePt.closingAvailableCashVnd) == null
                ? "—"
                : vnd((recPt?.closingAvailableCashVnd ?? basePt.closingAvailableCashVnd) as number)}
            </dd>
          </div>
          <div className="min-w-0">
            <dt className="text-muted">Quỹ dự phòng khả dụng</dt>
            <dd className="mt-0.5 font-semibold wrap-anywhere tnum">{vnd(recPt ? recPt.efBalanceVnd : basePt.efBalanceVnd)}</dd>
          </div>
        </dl>
      </div>
    </div>
  );
}

export function PhasedContributionChart({ points }: { points: MonthlySchedulePoint[] }) {
  const [selectedIdx, setSelectedIdx] = useState(0);
  if (!points.length) return null;

  const safeIdx = Math.min(points.length - 1, Math.max(0, selectedIdx));
  const active = points[safeIdx];
  const maxTotal = Math.max(1, ...points.map((p) => p.totalContributionVnd));
  const chartHeight = 96;

  return (
    <div className="space-y-2">
      <Legend
        items={[
          { label: "Góp quỹ dự phòng", className: "bg-[#16a34a]" },
          { label: "Góp mục tiêu", className: "bg-[#6856ba]" },
        ]}
      />
      <div
        className="grid items-end gap-0.5 pt-2"
        style={{ gridTemplateColumns: `repeat(${points.length}, minmax(0, 1fr))` }}
      >
        {points.map((pt, idx) => {
          const efH = (pt.efContributionVnd / maxTotal) * chartHeight;
          const goalH = (pt.goalContributionVnd / maxTotal) * chartHeight;
          const isSelected = idx === safeIdx;
          return (
            <button
              key={pt.monthIndex}
              type="button"
              onClick={() => setSelectedIdx(idx)}
              className={cn(
                "flex flex-col items-center gap-1 rounded-md px-0.5 py-1 transition-colors",
                isSelected ? "bg-visor-50 ring-1 ring-visor-400" : "hover:bg-canvas",
              )}
              aria-label={`Tháng ${pt.monthIndex}: góp quỹ ${vnd(pt.efContributionVnd)}, góp mục tiêu ${vnd(pt.goalContributionVnd)}`}
            >
              <span
                className="flex w-full max-w-5 flex-col justify-end overflow-hidden rounded-t bg-visor-50"
                style={{ height: chartHeight }}
              >
                {pt.goalContributionVnd > 0 && (
                  <span className="w-full bg-[#6856ba]" style={{ height: Math.max(3, goalH) }} />
                )}
                {pt.efContributionVnd > 0 && (
                  <span className="w-full bg-[#16a34a]" style={{ height: Math.max(3, efH) }} />
                )}
              </span>
              <span className={cn("text-[10px]", isSelected ? "font-bold text-visor-800" : "text-muted")}>
                T{pt.monthIndex}
              </span>
            </button>
          );
        })}
      </div>
      <div className="rounded-lg border border-line bg-white px-2.5 py-2 text-xs space-y-1">
        <div className="flex flex-wrap items-center justify-between gap-2 font-semibold">
          <span>Tổng góp tháng {active.monthIndex}</span>
          <span className="text-visor-800 tnum">{vnd(active.totalContributionVnd)}</span>
        </div>
        <div className="flex flex-wrap justify-between gap-x-3 text-muted">
          <span>Góp quỹ dự phòng</span>
          <strong className={cn("tnum", active.efContributionVnd > 0 ? "text-success-700" : "text-ink")}>
            {vnd(active.efContributionVnd)}
          </strong>
        </div>
        <div className="flex flex-wrap justify-between gap-x-3 text-muted">
          <span>Góp mục tiêu</span>
          <strong className="text-visor-800 tnum">{vnd(active.goalContributionVnd)}</strong>
        </div>
        <div className="flex flex-wrap justify-between gap-x-3 text-muted">
          <span>Quỹ dự phòng khả dụng cuối tháng</span>
          <strong className="text-ink tnum">{vnd(active.efBalanceBaseVnd)}</strong>
        </div>
      </div>
    </div>
  );
}

/* ---------- Gốc & lãi theo giai đoạn (US6.06) ---------- */
export function PlanChart({
  points, target, termMonths, t1Month, t1Date, landingMonth, landingDate, tooltip,
}: {
  points: ProjectionPoint[]; target: number; termMonths: number; t1Month: number; t1Date: string; landingMonth: number; landingDate: string;
  tooltip?: { month: number; lines: string[] };
}) {
  const W = 342, H = 200;
  const x = (m: number) => (m / termMonths) * W;
  const y = (v: number) => H - (v / target) * H;
  const [active, setActive] = useState<number | null>(tooltip?.month ?? null);
  const principal = points.map((p) => `${x(p.month)},${y(p.principal)}`).join(" ");
  const value = points.map((p) => `${x(p.month)},${y(p.value)}`).join(" ");
  const valueBack = [...points].reverse().map((p) => `${x(p.month)},${y(p.principal)}`).join(" ");
  const activePt = active === null ? null : points.reduce((a, p) => (Math.abs(p.month - active) < Math.abs(a.month - active) ? p : a), points[0]);
  const ticks = [0, 12, 24, 36, termMonths].filter((v, i, a) => a.indexOf(v) === i);

  return (
    <div className="flex flex-col gap-1">
      <div className="relative h-7 text-[11px] leading-tight text-muted">
        <span className="absolute -translate-x-1/2" style={{ left: `${(t1Month / termMonths) * 100}%` }}>T1 · {t1Date}</span>
        <span className="absolute max-w-16 -translate-x-1/2 text-center" style={{ left: `${(landingMonth / termMonths) * 100}%` }}>Hạ cánh · {landingDate}</span>
      </div>
      <div className="relative">
        {activePt && tooltip && activePt.month === tooltip.month && (
          <div aria-hidden className="pointer-events-none absolute top-[25%] left-1/2 z-10 -translate-x-1/2 rounded-[10px] bg-ink px-2 py-1.5 text-[10px] leading-[1.45] whitespace-nowrap text-white">
            {tooltip.lines.map((l) => (
              <div key={l}>{l}</div>
            ))}
          </div>
        )}
        <svg
          role="img"
          aria-label={`Biểu đồ gốc và lãi theo tháng; dự phóng cuối kỳ so với mục tiêu`}
          viewBox={`0 -8 ${W} ${H + 16}`}
          className="w-full"
          onPointerMove={(e) => {
            const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
            setActive(Math.round(((e.clientX - r.left) / r.width) * termMonths));
          }}
        >
          <rect x={0} y={0} width={x(t1Month)} height={H} fill="#FFE9F2" />
          <rect x={x(landingMonth)} y={0} width={W - x(landingMonth)} height={H} fill="#F3F1FD" />
          <line x1={0} y1={H / 2} x2={W} y2={H / 2} stroke="#E6E3EF" />
          <polygon points={`0,${H} ${principal} ${W},${H}`} fill="#CFC8F7" />
          <polygon points={`${value} ${valueBack}`} fill="#FE7FB4" />
          <line x1={0} y1={0} x2={W} y2={0} stroke="#1B153C" strokeWidth={1.5} strokeDasharray="5 4" />
          <line x1={x(t1Month)} y1={-8} x2={x(t1Month)} y2={H} stroke="#1B153C" strokeWidth={1.2} strokeDasharray="3 3" />
          <line x1={x(landingMonth)} y1={-8} x2={x(landingMonth)} y2={H} stroke="#1B153C" strokeWidth={1.2} strokeDasharray="3 3" />
          <line x1={0} y1={H} x2={W} y2={H} stroke="#5B5675" />
          {activePt && <circle cx={x(activePt.month)} cy={y(activePt.value)} r={4} fill="#1B153C" stroke="#fff" strokeWidth={2} />}
        </svg>
      </div>
      <div className="flex justify-between text-[11px] text-muted">
        {ticks.map((t) => (
          <span key={t}>{t === termMonths ? `${t} tháng` : t}</span>
        ))}
      </div>
    </div>
  );
}

/* ---------- Thanh xếp chồng hệ số N, trục 0–12 (US4.05) ---------- */
const SEG_COLOR: Record<FundSegment["key"], string> = { base: "#8B7FE8", income: "#FE7FB4", job: "#FFD700", obligation: "#23B88E" };

export function NStackBar({ segments, n }: { segments: FundSegment[]; n: number }) {
  return (
    <div className="flex flex-col gap-1.5">
      <div role="img" aria-label={`Hệ số N ${dec(n)} tháng trên thang 0 đến 12 tháng`} className="flex h-3 gap-0.5 overflow-hidden rounded-full bg-visor-50">
        {segments.map((s) => (
          <span key={s.key} title={s.label} style={{ width: `${(s.months / 12) * 100}%`, background: SEG_COLOR[s.key] }} />
        ))}
      </div>
      <div className="relative h-8 text-[11px]">
        {[
          { v: 0, label: "" },
          { v: 3, label: "Tối thiểu" },
          { v: 6, label: "Tiêu chuẩn" },
          { v: 12, label: "Trần" },
        ].map((t) => (
          <span
            key={t.v}
            className={cn("absolute flex flex-col leading-[1.1]", t.v === 0 ? "items-start" : t.v === 12 ? "items-end" : "-translate-x-1/2 items-center")}
            style={t.v === 12 ? { right: 0 } : { left: `${(t.v / 12) * 100}%` }}
          >
            <span className="h-[5px] w-px bg-visor-200" />
            <span className="font-semibold">{t.v}</span>
            {t.label && <span className="text-[10px] text-muted">{t.label}</span>}
          </span>
        ))}
      </div>
    </div>
  );
}

export const segmentColor = (k: FundSegment["key"]) => SEG_COLOR[k];
