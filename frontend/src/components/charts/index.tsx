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
  goalProjections,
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
    { key: "principalVnd", label: "Gốc", color: "#6856ba", style: "bg-[#6856ba]", dash: "" },
    { key: "expectedVnd", label: "Kỳ vọng", color: "#b71967", style: "bg-[#b71967]", dash: "" },
    { key: "pessimisticVnd", label: "Bất lợi", color: "#655878", style: "border-[#655878]", dash: "5 4" },
  ] as const;
  const selected = points.find((point) => point.month === selectedMonth);
  const ticks = [...new Set([0, ...points.filter((_, i) => i % Math.max(1, Math.ceil((points.length - 1) / 5)) === 0).map((point) => point.month), months])];
  const spread = Math.max(1, ...points.flatMap((point) => [Math.abs(point.expectedVnd - point.principalVnd), Math.abs(point.pessimisticVnd - point.principalVnd)]));
  const deltaY = (value: number) => 27 - 23 * value / spread;

  // Derive verified 1/2 (50%) and Completion (100%) milestones from actual goal projections.
  const goalList = goalProjections ?? [];
  const milestones: { id: string; month: number; label: string; kind: "half" | "done" }[] = [];
  if (months > 0) {
    goalList.forEach((gp) => {
      const words = gp.title.trim().split(/\s+/);
      const shortTitle = words.slice(0, 2).join(" ");
      const tag = goalList.length > 1 ? shortTitle : "";
      const halfPt = points.find((pt) =>
        pt.goalValues?.some((gv) => gv.goalId === gp.goalId && gv.progressRatio >= 0.5),
      );
      const donePt = points.find((pt) =>
        pt.goalValues?.some((gv) => gv.goalId === gp.goalId && gv.progressRatio >= 0.99),
      );
      if (halfPt && halfPt.month > 0 && halfPt.month <= months) {
        milestones.push({
          id: `${gp.goalId}-half`,
          month: halfPt.month,
          label: tag ? `½ ${tag}·T${halfPt.month}` : `½ T${halfPt.month}`,
          kind: "half",
        });
      }
      if (donePt && donePt.month > 0 && donePt.month <= months && donePt.month !== halfPt?.month) {
        milestones.push({
          id: `${gp.goalId}-done`,
          month: donePt.month,
          label: tag ? `${tag}·T${donePt.month}` : `Đích T${donePt.month}`,
          kind: "done",
        });
      }
    });
  }
  const visibleMilestones = milestones.slice(0, 6);

  function selectAt(event: React.PointerEvent<SVGSVGElement>) {
    if (!onSelect || !points.length) return;
    const bounds = event.currentTarget.getBoundingClientRect();
    const position = (event.clientX - bounds.left) * width / bounds.width;
    const month = (position - 4) / (width - 8) * months;
    onSelect(points.reduce((near, point) => Math.abs(point.month - month) < Math.abs(near.month - month) ? point : near).month);
  }
  return <div className="space-y-2">
    <Legend items={[
      ...series.map((line) => ({ label: line.label, className: line.style, dashed: !!line.dash })),
      ...(visibleMilestones.length > 0 ? [{ label: "Mốc ½ & Đích", className: "border-[#16a34a]", dashed: true }] : []),
    ]} />
    {visibleMilestones.length > 0 && (
      <div className="relative h-5 text-[10px] leading-none">
        {visibleMilestones.map((m, idx) => {
          const leftPct = Math.min(92, Math.max(8, (m.month / Math.max(1, months)) * 100));
          return (
            <button
              key={m.id}
              type="button"
              onClick={() => onSelect?.(m.month)}
              style={{ left: `${leftPct}%`, top: idx % 2 === 1 ? "10px" : "0px" }}
              className={cn(
                "absolute -translate-x-1/2 rounded px-1 py-0.5 font-semibold whitespace-nowrap",
                m.kind === "done" ? "bg-success-50 text-success-700" : "bg-visor-50 text-visor-700",
              )}
              title={`Chuyển tới tháng ${m.month}`}
            >
              {m.label}
            </button>
          );
        })}
      </div>
    )}
    <div className="relative">
    <svg role="img" aria-label="Biểu đồ tổng gốc, giá trị kỳ vọng và kịch bản bất lợi theo tháng"
      onPointerMove={onSelect ? selectAt : undefined} onPointerDown={onSelect ? selectAt : undefined}
      onPointerEnter={onSelect ? (event) => setHovering(event.pointerType === "mouse") : undefined}
      onPointerLeave={onSelect ? () => setHovering(false) : undefined}
      viewBox={`0 0 ${width} ${height}`} className={cn("w-full", onSelect && "cursor-crosshair")}>
      {[0, 0.5, 1].map((ratio) => <line key={ratio} x1={4} x2={width - 4} y1={valueY(max * ratio)}
        y2={valueY(max * ratio)} stroke="#ddd8e8" />)}
      {visibleMilestones.map((m) => (
        <line
          key={m.id}
          x1={monthX(m.month)}
          x2={monthX(m.month)}
          y1={6}
          y2={height - 8}
          stroke={m.kind === "done" ? "#16a34a" : "#8b7fe8"}
          strokeWidth="1.2"
          strokeDasharray="3 3"
        />
      ))}
      <line x1={monthX(selectedMonth)} x2={monthX(selectedMonth)} y1={6} y2={height - 8} stroke="#ccc3db" />
      {series.map((line) => <polyline key={line.key} fill="none" stroke={line.color} strokeWidth="2"
        strokeDasharray={line.dash || undefined}
        points={points.map((p) => `${monthX(p.month)},${valueY(p[line.key])}`).join(" ")} />)}
      {selected && series.map((line) => <circle key={line.key} cx={monthX(selected.month)} cy={valueY(selected[line.key])} r={3} fill={line.color} stroke="white" />)}
    </svg>
    {hovering && selected && <div aria-hidden="true" className={cn("pointer-events-none absolute top-1 z-10 max-w-[78%] rounded-field border border-line bg-white/95 p-2 text-[11px] shadow-bubble", selectedMonth <= months / 2 ? "right-1" : "left-1")}>
      <strong>{selected.month ? `Tháng ${selected.month}` : "Ban đầu"}</strong>
      {series.map((line) => <p key={line.key} className="flex flex-wrap justify-between gap-x-2 text-muted">
        <span>{line.label}</span><strong className="text-ink tnum">{vnd(selected[line.key])}</strong>
      </p>)}
      {(selected.goalValues?.length ?? 0) > 0 && (
        <div className="mt-1 space-y-0.5 border-t border-line pt-1">
          {selected.goalValues?.map((gv) => (
            <p key={gv.goalId} className="flex flex-wrap justify-between gap-x-2 text-[10px] text-visor-700">
              <span className="truncate max-w-28">{gv.title}</span>
              <strong className="tnum">{vnd(gv.accumulatedVnd)} ({pct(gv.progressRatio)})</strong>
            </p>
          ))}
        </div>
      )}
    </div>}
    </div>
    <div className="flex justify-between text-[10px] text-muted">{ticks.map((month) => <span key={month}>{month === 0 ? "Ban đầu" : `T${month}`}</span>)}</div>
    {onSelect && <div className="rounded-field bg-visor-50 px-2 py-2">
      <p className="text-xs font-medium">Chênh lệch so với gốc · Thang riêng</p>
      <svg role="img" aria-label="Chênh lệch so với gốc của kịch bản kỳ vọng và bất lợi"
        viewBox={`0 0 ${width} 54`} className="w-full cursor-crosshair" onPointerMove={selectAt} onPointerDown={selectAt}>
        <line x1={4} x2={width - 4} y1={27} y2={27} stroke="#a69abd" strokeDasharray="2 3" />
        <line x1={monthX(selectedMonth)} x2={monthX(selectedMonth)} y1={3} y2={51} stroke="#a69abd" />
        {series.slice(1).map((line) => <polyline key={line.key} fill="none" stroke={line.color} strokeWidth="2"
          strokeDasharray={line.dash || undefined} points={points.map((point) => `${monthX(point.month)},${deltaY(point[line.key] - point.principalVnd)}`).join(" ")} />)}
      </svg>
    </div>}
  </div>;
}

/* ---------- Quỹ dự phòng qua từng tháng khi gặp biến cố (Idea #15) ---------- */
export function StressTrajectoryChart({
  baselineTrace,
  recommendedTrace,
  safetyTargetVnd,
  scenarioTitle,
}: {
  baselineTrace: EvolutionMonthlyTracePoint[];
  recommendedTrace?: EvolutionMonthlyTracePoint[] | null;
  safetyTargetVnd: number;
  scenarioTitle: string;
}) {
  const [selectedIdx, setSelectedIdx] = useState<number>(() => {
    if (!baselineTrace.length) return 0;
    let worst = 0;
    baselineTrace.forEach((pt, idx) => {
      if (pt.efBalanceVnd < baselineTrace[worst].efBalanceVnd) worst = idx;
    });
    return worst;
  });

  if (!baselineTrace.length) return null;

  const width = 340;
  const height = 136;
  const values = [
    0,
    safetyTargetVnd,
    ...baselineTrace.map((pt) => pt.efBalanceVnd),
    ...(recommendedTrace?.map((pt) => pt.efBalanceVnd) ?? []),
  ];
  const minVal = Math.min(...values);
  const maxVal = Math.max(1, ...values);
  const span = Math.max(1, maxVal - minVal);
  const months = baselineTrace.length;
  const xAt = (idx: number) => (months === 1 ? width / 2 : 10 + ((width - 20) * idx) / (months - 1));
  const yAt = (val: number) => height - 10 - ((height - 20) * (val - minVal)) / span;
  const firstIncome = baselineTrace[0]?.incomeVnd ?? 0;

  const safeIdx = Math.min(baselineTrace.length - 1, Math.max(0, selectedIdx));
  const basePt = baselineTrace[safeIdx];
  const recPt = recommendedTrace?.[safeIdx];

  function selectAt(event: React.PointerEvent<SVGSVGElement>) {
    if (months <= 1) return;
    const bounds = event.currentTarget.getBoundingClientRect();
    const pos = ((event.clientX - bounds.left) * width) / bounds.width;
    const ratio = Math.min(1, Math.max(0, (pos - 10) / (width - 20)));
    setSelectedIdx(Math.round(ratio * (months - 1)));
  }

  return (
    <div className="space-y-2">
      <Legend
        items={[
          { label: "Kế hoạch hiện tại", className: recommendedTrace ? "border-[#655878]" : "bg-[#655878]", dashed: !!recommendedTrace },
          ...(recommendedTrace ? [{ label: "Lộ trình an toàn mới", className: "bg-[#16a34a]" }] : []),
          {
            label: safetyTargetVnd === 0 ? "Mốc cạn tiền (0 đ)" : `Mức an toàn (${compactAmount.format(safetyTargetVnd)})`,
            className: "border-[#b71967]",
            dashed: true,
          },
        ]}
      />
      <div className="relative">
        <svg
          role="img"
          aria-label={`Diễn biến quỹ dự phòng theo tháng trong kịch bản ${scenarioTitle}`}
          viewBox={`0 0 ${width} ${height}`}
          className="w-full cursor-crosshair"
          onPointerMove={selectAt}
          onPointerDown={selectAt}
        >
          {minVal < 0 && (
            <line x1={6} x2={width - 6} y1={yAt(0)} y2={yAt(0)} stroke="#e11d48" strokeWidth="1" strokeDasharray="2 3" />
          )}
          <line
            x1={6}
            x2={width - 6}
            y1={yAt(safetyTargetVnd)}
            y2={yAt(safetyTargetVnd)}
            stroke="#b71967"
            strokeWidth="1.2"
            strokeDasharray="4 4"
          />
          <line x1={xAt(safeIdx)} x2={xAt(safeIdx)} y1={6} y2={height - 8} stroke="#ccc3db" />
          <polyline
            fill="none"
            stroke="#655878"
            strokeWidth={recommendedTrace ? "2" : "2.4"}
            strokeDasharray={recommendedTrace ? "5 4" : undefined}
            points={baselineTrace.map((pt, i) => `${xAt(i)},${yAt(pt.efBalanceVnd)}`).join(" ")}
          />
          {recommendedTrace && (
            <polyline
              fill="none"
              stroke="#16a34a"
              strokeWidth="2.5"
              points={recommendedTrace.map((pt, i) => `${xAt(i)},${yAt(pt.efBalanceVnd)}`).join(" ")}
            />
          )}
          {baselineTrace.map((pt, i) => {
            const isShock = pt.unexpectedExpenseVnd > 0 || pt.incomeVnd < firstIncome;
            if (!isShock) return null;
            return (
              <circle
                key={pt.monthIndex}
                cx={xAt(i)}
                cy={yAt(pt.efBalanceVnd)}
                r={3.2}
                fill="#b71967"
                stroke="white"
                strokeWidth="1.2"
              />
            );
          })}
          <circle cx={xAt(safeIdx)} cy={yAt(basePt.efBalanceVnd)} r={3.5} fill="#655878" stroke="white" />
          {recPt && <circle cx={xAt(safeIdx)} cy={yAt(recPt.efBalanceVnd)} r={3.8} fill="#16a34a" stroke="white" />}
        </svg>
      </div>
      <div className="flex justify-between text-[10px] text-muted">
        {baselineTrace.map((pt, i) => (
          <button
            key={pt.monthIndex}
            type="button"
            onClick={() => setSelectedIdx(i)}
            className={cn(
              "rounded px-1 py-0.5",
              i === safeIdx ? "bg-visor-100 font-semibold text-visor-800" : "",
            )}
          >
            T{pt.monthIndex}
          </button>
        ))}
      </div>
      <div className="rounded-lg bg-white px-2.5 py-2 text-xs space-y-1 border border-line">
        <div className="flex flex-wrap items-center justify-between gap-2 font-semibold">
          <span>Tháng {basePt.monthIndex}</span>
          {basePt.unexpectedExpenseVnd > 0 && (
            <span className="text-[11px] font-medium text-danger-700">
              Chi đột xuất -{vnd(basePt.unexpectedExpenseVnd)}
            </span>
          )}
        </div>
        <div className="flex flex-wrap justify-between gap-x-3 text-muted">
          <span>Dự phòng kế hoạch hiện tại</span>
          <strong className={cn("tnum", basePt.efBalanceVnd < safetyTargetVnd ? "text-danger-700" : "text-ink")}>
            {vnd(basePt.efBalanceVnd)}
          </strong>
        </div>
        {recPt && (
          <div className="flex flex-wrap justify-between gap-x-3 text-muted">
            <span>Dự phòng phương án đề xuất</span>
            <strong className="text-success-700 tnum">
              {vnd(recPt.efBalanceVnd)}
              {recPt.efBalanceVnd > basePt.efBalanceVnd && ` (+${vnd(recPt.efBalanceVnd - basePt.efBalanceVnd)})`}
            </strong>
          </div>
        )}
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
        className="grid items-end gap-1.5 pt-2"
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
              <span className="text-[9px] font-semibold text-muted tnum">
                {compactAmount.format(pt.totalContributionVnd)}
              </span>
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
          <span>Lịch góp Tháng {active.monthIndex}</span>
          <span className="text-visor-800 tnum">Tổng {vnd(active.totalContributionVnd)}</span>
        </div>
        <div className="flex flex-wrap justify-between gap-x-3 text-muted">
          <span>Đóng quỹ dự phòng</span>
          <strong className={cn("tnum", active.efContributionVnd > 0 ? "text-success-700" : "text-ink")}>
            {active.efContributionVnd > 0 ? vnd(active.efContributionVnd) : "0 đ (đã đủ đệm)"}
          </strong>
        </div>
        <div className="flex flex-wrap justify-between gap-x-3 text-muted">
          <span>Góp cho mục tiêu</span>
          <strong className="text-visor-800 tnum">{vnd(active.goalContributionVnd)}</strong>
        </div>
        <div className="flex flex-wrap justify-between gap-x-3 text-muted">
          <span>Quỹ dự phòng tích lũy (nếu không có sự cố)</span>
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
