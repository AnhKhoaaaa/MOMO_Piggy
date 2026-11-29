"use client";
import { useState } from "react";
import type { EmergencyFactors, IncomeStructure, JobSearch, Obligations } from "@/core/types";
import { api } from "@/core/api";
import { useDebouncedApi } from "@/core/useApi";
import { dec, vnd } from "@/core/format";
import { cn } from "@/lib/cn";
import { Button } from "@/components/ui/Button";
import { Card, InfoDot, Loading, Notice, OptionTile, ProgressBar } from "@/components/ui/primitives";
import { NStackBar, segmentColor } from "@/components/charts";
import { BottomBar, Screen, ScreenBody, ScreenHeader } from "@/components/piggy";

const INCOME = { labels: ["Từ 2 nguồn", "1 nguồn lương", "Biến động"], w: ["+0", "+1,5", "+3"], help: ["Hộ có từ 2 nguồn thu độc lập, khác ngành", "1 nguồn lương ổn định", "Freelance, kinh doanh, phụ thuộc thưởng hoặc hoa hồng"] };
const OBL = { labels: ["Ít", "Vừa", "Nhiều"], w: ["+0", "+0,5", "+3"], help: ["Độc thân, không nợ, có gia đình hỗ trợ", "Tự lập, thuê nhà hoặc có khoản trả góp nhỏ", "Có người phụ thuộc hoặc khoản nợ cố định lớn"] };
const JOB = { labels: ["Dễ", "Trung bình", "Khó", "Rất khó"], help: ["Dễ: khoảng 1–2 tháng · +0", "Trung bình: khoảng 3–4 tháng · +1", "Khó, chuyên môn hẹp: 4–6 tháng · +2", "Rất khó: trên 6 tháng · +3"] };
const TIER: Record<string, string> = { low: "bg-success-50 text-success-700", standard: "bg-info-50 text-info-700", high: "bg-[#FFEBD6] text-[#8A4A00]", very_high: "bg-danger-50 text-danger-700" };

function Factor({ title, why, children, help }: { title: string; why: string; children: React.ReactNode; help: string }) {
  const [open, setOpen] = useState(false);
  return (
    <Card className="flex flex-col gap-2.5 p-3.5">
      <div className="flex items-start justify-between gap-2">
        <span className="text-sm font-semibold">{title}</span>
        <InfoDot onClick={() => setOpen(!open)} label="Vì sao yếu tố này làm tăng quỹ" />
      </div>
      {open && <span className="rounded-lg bg-visor-50 p-2 text-xs leading-[1.5]">{why}</span>}
      {children}
      <span className="text-xs text-muted">{help}</span>
    </Card>
  );
}

/** 07 · Hệ số N & quỹ mục tiêu (US4.03 · US4.05) — mọi số do engine trả về (POST /emergency-fund/calculate). */
export function EmergencyFundScreen() {
  const [f, setF] = useState<EmergencyFactors>(api.emergency.defaultFactors());
  const [touched, setTouched] = useState(false);
  const [why, setWhy] = useState(false);
  const { data: r } = useDebouncedApi(f, api.emergency.calculate, 100);
  const set = (patch: Partial<EmergencyFactors>) => { setF({ ...f, ...patch }); setTouched(true); };

  return (
    <Screen>
      <ScreenHeader title="Quỹ khẩn cấp của bạn" subtitle="Bước 2/2 · Hệ số N" back="/app/emergency/essentials" />
      {!r ? <Loading lines={5} /> : (
        <ScreenBody>
          <div aria-live="polite" className="flex flex-col gap-2 rounded-hero bg-ink p-4 text-white">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[13px] text-visor-200">Quỹ khẩn cấp mục tiêu</span>
              <span className="flex gap-1.5">
                <span className="rounded-full bg-white px-2.5 py-0.5 text-xs font-bold text-ink">N = {dec(r.n)}</span>
                <span className={cn("rounded-full px-2.5 py-0.5 text-xs font-bold", TIER[r.tier])}>{r.tierLabel}</span>
              </span>
            </div>
            <span className="tnum text-[30px] font-semibold tracking-tight">{vnd(r.targetFund)}</span>
            <span className="text-xs text-visor-200">= {vnd(r.essentialMonthly)} × {dec(r.n)} + {vnd(r.essentialMonthly)} × 0,5</span>
            <span className="text-xs text-visor-200">Túi Thần Tài {vnd(r.currentFund)} / {vnd(r.targetFund)} · {Math.round((r.currentFund / r.targetFund) * 100)}%</span>
            <ProgressBar value={r.currentFund / r.targetFund} className="h-1.5 bg-white/15" tone="pink" />
            <span className="text-xs font-semibold text-pink-200">Trần rủi ro {r.riskCapUntilFunded}/5 cho tới khi đủ quỹ</span>
            <span className="text-xs leading-[1.5] text-visor-200">Tỷ số thanh khoản: {dec(r.liquidityRatio)} tháng chi tiêu thiết yếu (trạng thái đủ quỹ chỉ tính Túi Thần Tài)</span>
            <button type="button" onClick={() => setWhy(!why)} className="self-center pt-1 text-xs font-semibold text-pink-200 underline-offset-2 hover:underline">
              Vì sao số dư ví không tính là quỹ?
            </button>
            {why && <span className="rounded-lg bg-white/10 p-2.5 text-xs leading-[1.5]">Tiền trong ví dùng chi tiêu hằng ngày và trả hóa đơn nên dễ tiêu lẫn. Nếu tính ví, trạng thái quỹ sẽ nhảy: đầu tháng nhận lương báo đủ, cuối tháng trả tiền nhà báo thiếu.</span>}
          </div>

          <Card className="flex flex-col gap-2 p-3.5 text-[13px] leading-[1.5]">
            <span>
              Còn thiếu <strong>{vnd(r.targetFund - r.currentFund)}</strong>. Góp 100% khoản dư nền {vnd(r.monthlyContribution)}/tháng → đủ quỹ sau <strong>{r.monthsToFund} tháng</strong> (tháng {r.fundedDate}).
            </span>
            <span className="text-muted">Nếu chuyển {vnd(r.idleBalance)} từ ví ngay: còn {r.monthsToFundWithIdle} tháng.</span>
          </Card>
          {!touched && <Notice role="status" className="font-medium">Đây là lựa chọn mặc định, hãy chỉnh cho đúng với bạn</Notice>}

          <Factor title="Cấu trúc nguồn thu" why="Thu nhập càng khó đoán, bạn càng cần nhiều tháng dự phòng để không phải vay khi tháng thu ít." help={INCOME.help[f.incomeStructure]}>
            {r.suggestedIncomeStructure !== null && f.incomeStructure !== r.suggestedIncomeStructure && (
              <Notice className="flex flex-col items-start gap-2 text-xs">
                <span><strong>Gợi ý: Biến động.</strong> Thu nhập 3 tháng của bạn chênh nhau từ 25%. Bạn vẫn tự quyết định.</span>
                <button type="button" onClick={() => set({ incomeStructure: r.suggestedIncomeStructure as IncomeStructure })} className="h-8 rounded-full border border-[#E8C766] bg-white px-3 text-xs font-semibold text-gold-800">Chọn Biến động</button>
              </Notice>
            )}
            <div className="flex gap-1.5">
              {INCOME.labels.map((l, i) => <OptionTile key={l} label={l} sub={INCOME.w[i]} selected={f.incomeStructure === i} onClick={() => set({ incomeStructure: i as IncomeStructure })} />)}
            </div>
          </Factor>

          <Factor title="Nếu mất việc, bao lâu bạn tìm được việc mới?" why="Mất càng lâu để có thu nhập lại, quỹ càng phải đủ sống lâu hơn." help={JOB.help[f.jobSearch]}>
            <label className="flex flex-col gap-1.5">
              <span className="sr-only">Thời gian tìm việc mới</span>
              <input type="range" min={0} max={3} step={1} value={f.jobSearch} onChange={(e) => set({ jobSearch: Number(e.target.value) as JobSearch })} className="w-full accent-ink" />
              <span className="grid grid-cols-4 text-center text-[11px]">
                {JOB.labels.map((l, i) => <span key={l} className={i === f.jobSearch ? "font-bold" : "text-muted"}>{l}</span>)}
              </span>
            </label>
          </Factor>

          <Factor title="Nghĩa vụ và hậu thuẫn" why="Có người phụ thuộc hoặc khoản nợ cố định thì chi mỗi tháng khó cắt giảm khi có biến cố." help={OBL.help[f.obligations]}>
            <div className="flex gap-1.5">
              {OBL.labels.map((l, i) => <OptionTile key={l} label={l} sub={OBL.w[i]} selected={f.obligations === i} onClick={() => set({ obligations: i as Obligations })} />)}
            </div>
          </Factor>

          <Card className="flex flex-col gap-3 p-4">
            <div className="flex items-baseline justify-between">
              <span className="text-[15px] font-semibold">Vì sao cần {dec(r.n)} tháng?</span>
              <span className="text-xs text-muted">trên thang 0–12 tháng</span>
            </div>
            <NStackBar segments={r.segments} n={r.n} />
            <div className="flex flex-col border-t border-line">
              {r.segments.map((s) => (
                <div key={s.key} className="flex items-center gap-2.5 py-2 text-[13px]">
                  <span className="size-2.5 rounded-full" style={{ background: segmentColor(s.key) }} />
                  <span className="flex-1">{s.label}</span>
                  <span className="tnum font-semibold">{s.key === "base" ? "" : "+"}{dec(s.months)}</span>
                </div>
              ))}
              <div className="flex items-center gap-2.5 py-2 text-[13px] text-muted">
                <span className="size-2.5 rounded-full border border-dashed border-muted" />
                <span className="flex-1">Đệm chi tiêu đột xuất</span>
                <span>+0,5</span>
              </div>
              <div className="flex items-center justify-between border-t border-line pt-2.5 text-[13px]">
                <span className="font-semibold">Quỹ = E × (N + 0,5)</span>
                <span className="tnum text-sm font-bold">{dec(r.n)} + 0,5 tháng</span>
              </div>
            </div>
          </Card>
        </ScreenBody>
      )}
      <BottomBar>
        <Button href="/app/risk/quiz">Tiếp tục</Button>
      </BottomBar>
    </Screen>
  );
}
