"use client";
import Link from "next/link";
import type { AllocationRow, PlanPhase } from "@/core/types";
import { api } from "@/core/api";
import { useApi } from "@/core/useApi";
import { million, num, pct, signedPct, vnd } from "@/core/format";
import { cn } from "@/lib/cn";
import { Button } from "@/components/ui/Button";
import { WarnIcon } from "@/components/ui/icons";
import { Card, Loading, ProgressBar } from "@/components/ui/primitives";
import { Legend, PlanChart } from "@/components/charts";
import { Avatar, BottomBar, Eyebrow, Screen, ScreenBody, ScreenHeader, SimFooter, TttLegal } from "@/components/piggy";

const worst = (w: AllocationRow["worstCase"]) => (w === "very_low" ? "Rất thấp" : w === 0 ? "0%" : signedPct(w));

function AllocationTable({ phase }: { phase: PlanPhase }) {
  const cols = "grid grid-cols-[minmax(0,1.6fr)_0.7fr_1fr_0.8fr_0.8fr] items-center gap-1.5";
  return (
    <div className="flex flex-col">
      <Eyebrow className="mb-1">Giai đoạn {phase.index} · tháng {phase.monthFrom}–{phase.monthTo}</Eyebrow>
      <div className={cn(cols, "border-b border-line py-1.5 text-[10px] text-muted")}>
        <span>Nhóm tài sản</span><span className="text-right">Tỷ trọng</span><span className="text-right">₫/tháng</span><span className="text-right">Lợi suất</span><span className="text-right">Xấu nhất</span>
      </div>
      {phase.allocation.map((a) => (
        <div key={a.assetGroup} className={cn(cols, "border-b border-line py-2.5 text-xs font-medium")}>
          <span>{a.assetGroup}</span>
          <span className="text-right">{Math.round(a.weight * 100)}%</span>
          <span className="tnum text-right">{num(a.monthly)}</span>
          <span className="text-right">{pct(a.expectedReturn)}</span>
          <span className={cn("text-right", typeof a.worstCase === "number" && a.worstCase < 0 ? "text-danger-700" : "text-muted")}>{worst(a.worstCase)}</span>
        </div>
      ))}
      {phase.portfolio && (
        <div className={cn(cols, "py-2.5 text-xs font-bold")}>
          <span>Cả danh mục</span><span className="text-right">100%</span>
          <span className="tnum text-right">{num(phase.allocation.reduce((s, a) => s + a.monthly, 0))}</span>
          <span className="text-right">{pct(phase.portfolio.expectedReturn, 2)}</span>
          <span className="text-right text-danger-700">{signedPct(phase.portfolio.worstCase)}</span>
        </div>
      )}
      {phase.allocation.some((a) => a.assetGroup === "Túi Thần Tài") && phase.index === 1 && <TttLegal className="mt-1.5 text-[11px]" />}
      {phase.notes?.map((n) => <span key={n} className="mt-1.5 text-[11px] leading-[1.45] text-muted">{n}</span>)}
    </div>
  );
}

/** 10 · Kế hoạch 3 giai đoạn (US6.06 · US6.08 · US1.06) */
export function PlanScreen() {
  const { data: p } = useApi(api.plans.current);
  return (
    <Screen>
      <ScreenHeader title={`Kế hoạch · ${p?.goalName ?? "…"}`} subtitle={p ? `Phiên bản ${p.version} · đang áp dụng` : undefined} back="/app/risk/result" />
      {!p ? <Loading lines={5} /> : (
        <ScreenBody>
          <Card className="flex flex-col gap-3">
            <div className="grid grid-cols-3 gap-2">
              {[["Mục tiêu", million(p.target, 0)], ["Kỳ hạn", `${p.termMonths} tháng`], ["Góp/tháng", vnd(p.monthlyContribution)]].map(([k, v]) => (
                <span key={k} className="flex flex-col text-xs text-muted">{k}<strong className="tnum text-[15px] font-semibold text-ink">{v}</strong></span>
              ))}
            </div>
            <div className="flex flex-col gap-1.5">
              <div className="flex justify-between text-[13px]"><span>Dự phóng cuối kỳ: <strong>{million(p.projectedValue)}</strong></span><span className="text-muted">{Math.round(p.attainment * 100)}%</span></div>
              <ProgressBar value={p.attainment} />
            </div>
            {p.shortfall > 0 && (
              <Link href="/app/plan/shortfall" className="flex items-center gap-2.5 rounded-[14px] bg-warn-50 p-3 text-[13px] text-warn-900">
                <WarnIcon size={20} className="shrink-0 text-warn-700" />
                <span className="flex-1">Thiếu khoảng <strong>{million(p.shortfall)}</strong> so với mục tiêu</span>
                <span className="font-bold text-warn-700">3 cách chỉnh</span>
              </Link>
            )}
          </Card>

          <Card className="flex flex-col gap-3">
            <span className="text-[15px] font-semibold">Gốc và lãi theo từng giai đoạn</span>
            <Legend items={[{ label: "Tiền gốc", className: "bg-visor-200" }, { label: "Lãi dự phóng", className: "bg-pink-400" }, { label: "Mục tiêu", className: "border-ink", dashed: true }]} />
            <PlanChart points={p.projection} target={p.target} termMonths={p.termMonths} t1Month={p.t1Month} t1Date={p.t1Date} landingMonth={p.landingMonth} landingDate={p.landingDate} tooltip={p.sampleTooltip} />
            <div className="flex flex-col gap-1.5 text-xs">
              <span className="flex items-center gap-2"><span className="w-3 border-t border-dashed border-ink" />Đủ quỹ khẩn cấp – bắt đầu đầu tư (tháng {p.t1Date})</span>
              <span className="flex items-center gap-2"><span className="w-3 border-t border-dashed border-ink" />Bắt đầu hạ cánh an toàn (cuối tháng {p.landingMonth} · {p.landingDate})</span>
              <span className="text-muted">Chạm vào một tháng trên biểu đồ để xem giai đoạn, tiền góp và giá trị dự phóng.</span>
            </div>
            <p className="text-[13px] leading-[1.55]">Nếu chưa có quỹ phòng thân mà đã đầu tư dài hạn, chỉ một biến cố nhỏ cũng có thể buộc bạn bán tài sản đúng lúc thị trường giảm hoặc vay nóng lãi cao. Vì vậy Piggy xây đủ quỹ trước.</p>
            <p className="text-xs leading-[1.5] text-muted">Dự phóng theo lợi suất giả định của nhóm tài sản, chưa trừ phí và thuế, không cam kết lợi nhuận.</p>
          </Card>

          <span className="px-1 pt-1 text-[15px] font-semibold">Lộ trình 3 giai đoạn</span>
          {p.phases.map((ph) => (
            <div key={ph.index} className={cn("flex gap-3 rounded-2xl p-3", ph.index === 1 ? "bg-pink-50" : ph.index === 2 ? "bg-white" : "bg-visor-50")}>
              <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-ink text-sm font-bold text-white">{ph.index}</span>
              <span className="flex flex-col gap-1">
                <span className="text-[15px] font-semibold">{ph.title} <span className="font-medium text-muted">· tháng {ph.monthFrom}–{ph.monthTo}</span></span>
                <span className="text-[13px] leading-[1.5]">{ph.summary}</span>
              </span>
            </div>
          ))}

          <Card className="flex flex-col gap-4">
            <span className="text-[15px] font-semibold">Phân bổ theo từng giai đoạn</span>
            {p.phases.map((ph) => <AllocationTable key={ph.index} phase={ph} />)}
            <p className="text-xs leading-[1.5] text-muted">Lợi suất giả định, chưa trừ phí giao dịch và thuế 0,1%, không cam kết.</p>
            <p className="-mt-2 text-xs leading-[1.5] text-muted">Hiệu suất lịch sử chỉ mang tính tham khảo, không cam kết lợi nhuận tương lai.</p>
          </Card>

          <Link href="/app/qa" className="flex w-fit items-center gap-2 rounded-full border border-pink-200 bg-white py-1.5 pr-4 pl-1.5 text-[13px] font-semibold">
            <Avatar size={32} /> Hỏi Piggy: vì sao chưa đầu tư ngay?
          </Link>
        </ScreenBody>
      )}
      <BottomBar className="pb-2">
        <Button href="/app/debit">Tạo phiếu trích kỳ đầu</Button>
      </BottomBar>
      <SimFooter />
    </Screen>
  );
}
