"use client";
import { useState } from "react";
import { api } from "@/core/api";
import { useApi } from "@/core/useApi";
import { vnd } from "@/core/format";
import { Button, TextLink } from "@/components/ui/Button";
import { Card, InfoDot, KV, LoadError, Loading, Notice, Sheet } from "@/components/ui/primitives";
import { CashflowBars, Legend } from "@/components/charts";
import { BottomBar, Screen, ScreenBody, ScreenHeader } from "@/components/piggy";

/** 03 · Dòng tiền (US2.02) — 2 KPI có (i) mở công thức bằng số của KH; biểu đồ 3 tháng; bảng 6 thông số. */
export function CashFlowScreen() {
  const { data, loading, error, reload } = useApi(api.cashflow.summary);
  const [pop, setPop] = useState<null | "base" | "period">(null);

  return (
    <Screen>
      <ScreenHeader title="Dòng tiền của bạn" back="/app/data-source" />
      {loading && <Loading lines={4} />}
      {error && <LoadError error={error} onRetry={reload} />}
      {data && (
        <ScreenBody>
          <div className="grid grid-cols-2 gap-2">
            <Card className="flex flex-col gap-1.5 p-3">
              <div className="flex items-start justify-between gap-2">
                <span className="text-xs leading-[1.35] font-semibold">Khoản dư nền dài hạn</span>
                <InfoDot onClick={() => setPop("base")} label="Cách tính Khoản dư nền dài hạn" />
              </div>
              <span className="tnum text-xl font-semibold">{vnd(data.baseSurplus)}</span>
              <span className="text-[11px] leading-[1.4] text-muted">Dùng để lập kế hoạch nhiều tháng</span>
            </Card>
            <Card className="flex flex-col gap-1.5 p-3">
              <div className="flex items-start justify-between gap-2">
                <span className="text-xs leading-[1.35] font-semibold">Khoản dư kỳ này</span>
                <InfoDot onClick={() => setPop("period")} label="Cách tính Khoản dư kỳ này" />
              </div>
              <span className="tnum text-xl font-semibold">{vnd(data.periodSurplus)}</span>
              <span className="text-[11px] leading-[1.4] text-muted">Dùng để kiểm tra khi trích tiền tháng này</span>
              {data.shockNote && <Notice className="px-2 py-1.5 text-[11px]">{data.shockNote}</Notice>}
            </Card>
          </div>

          <Card className="flex flex-col gap-2 p-3.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-sm font-semibold">Thu và chi 3 tháng</span>
              <Legend items={[{ label: "Thu", className: "bg-visor-200" }, { label: "Chi", className: "bg-ink" }, { label: "Đột xuất", className: "bg-pink-400" }]} />
            </div>
            <CashflowBars months={data.months} />
          </Card>

          <Card className="px-3.5 py-1">
            {data.rows.map((r, i) => (
              <KV key={r.label} label={r.label} note={r.note} value={vnd(r.amount)} bold={r.emphasis} last={i === data.rows.length - 1} />
            ))}
          </Card>

          <div className="flex flex-col gap-2">
            <span className="w-fit rounded-full border border-line bg-white px-3 py-2 text-xs font-semibold text-muted">Cần rà soát ({data.needsReviewCount})</span>
            {data.needsReviewCount === 0 && <span className="text-xs text-muted">Không có khoản chi trên 500.000 ₫ thiếu ghi chú</span>}
          </div>
          <TextLink href="/app/cash-flow/detail">Xem cách Piggy tính và chỉnh lại</TextLink>
        </ScreenBody>
      )}
      <BottomBar>
        <Button href="/app/goal/chat">Tiếp tục đặt mục tiêu</Button>
      </BottomBar>

      <Sheet open={pop !== null} onClose={() => setPop(null)} label="Cách tính">
        {data && pop && (
          <>
            <span className="text-lg font-semibold">{pop === "base" ? "Khoản dư nền dài hạn" : "Khoản dư kỳ này"}</span>
            <div className="tnum rounded-field bg-visor-50 p-3.5 text-sm leading-[1.7]">
              {(pop === "base" ? data.baseFormula : data.periodFormula).map((l, i, a) => (
                <div key={l} className={i === a.length - 1 ? "font-bold" : undefined}>{l}</div>
              ))}
            </div>
            <span className="text-[13px] leading-[1.5] text-muted">
              {pop === "base"
                ? "Một tháng chi nhiều bất thường không làm thay đổi con số này."
                : "Chỉ dùng để kiểm tra khi trích tiền tháng 11. Mức góp và kỳ hạn kế hoạch không đổi."}
            </span>
            <Button variant="secondary" onClick={() => setPop(null)}>Đã hiểu</Button>
          </>
        )}
      </Sheet>
    </Screen>
  );
}
