"use client";
import { useState } from "react";
import type { CommitResult, PlanPreview } from "@/core/types";
import { api } from "@/core/api";
import { useApi } from "@/core/useApi";
import { vnd } from "@/core/format";
import { Button } from "@/components/ui/Button";
import { Card, Diff, KV, Loading } from "@/components/ui/primitives";
import { Mascot, ResultHero, Screen, ScreenHeader } from "@/components/piggy";

const SLIP = "PG-7F3A21";

/** 15 · Thiếu khoản dư kỳ này (US8.03 · US8.04 · US8.05) — "Hoãn kỳ này" ở Giai đoạn 1 lùi mốc T1 (K7). */
export function DebitShortageScreen() {
  const { data: s } = useApi(() => api.debits.shortage(SLIP));
  const [view, setView] = useState<"warn" | "preview" | "ok">("warn");
  const [pv, setPv] = useState<PlanPreview | null>(null);
  const [res, setRes] = useState<CommitResult | null>(null);

  return (
    <Screen>
      <ScreenHeader title="Phiếu chờ xác nhận" subtitle="Kế hoạch v2 · Kỳ 1" back="/app/debit" />
      <div className="p-4">
        <Card className="flex flex-col gap-1 rounded-hero"><span className="text-[13px] text-muted">Tổng trích kỳ này</span><span className="tnum text-[32px] font-semibold">{s ? vnd(s.slipTotal) : "…"}</span></Card>
      </div>
      <div className="flex-1 bg-ink/45 pt-6">
        <section className="flex min-h-full flex-col gap-3 rounded-t-sheet bg-white px-5 pt-2.5 pb-8">
          <span aria-hidden className="mx-auto h-[5px] w-10 rounded-full bg-line" />
          {!s ? <Loading /> : view === "warn" ? (
            <>
              <div className="flex items-center gap-3">
                <Mascot expression="alert" size={60} />
                <span className="flex flex-col gap-0.5">
                  <span className="text-xs font-bold tracking-wide text-danger-700">KHOẢN DƯ KỲ NÀY KHÔNG ĐỦ</span>
                  <span className="text-[19px] leading-[1.3] font-semibold">Kỳ này bạn còn thiếu {vnd(s.shortage)}</span>
                </span>
              </div>
              <div className="rounded-2xl bg-danger-50 px-3.5 py-1">
                <KV label="Mức góp kỳ này" value={vnd(s.slipTotal)} />
                <KV label="Khoản dư kỳ này" note={s.shockNote} value={vnd(s.periodSurplus)} />
                <KV label={<span className="font-bold text-danger-700">Thiếu</span>} value={<span className="text-danger-700">{vnd(s.shortage)}</span>} bold last />
              </div>
              <Button size="md" disabled>Trích từ ví</Button>
              <span className="text-xs leading-[1.45] text-muted">{s.idleNote}</span>
              <Button size="md" onClick={async () => { setPv(await api.debits.postponePreview(SLIP)); setView("preview"); }}>Hoãn kỳ này</Button>
              <p className="text-xs leading-[1.5] text-muted">Piggy không chặn giao dịch và không dùng tới tiền chi tiêu tháng này của bạn.</p>
            </>
          ) : view === "preview" && pv ? (
            <>
              <span className="w-fit rounded-[10px] bg-gold-50 px-2.5 py-1.5 text-xs font-bold text-gold-800">Bản xem thử – chưa lưu</span>
              <span className="text-lg font-semibold">Hoãn phần thiếu của kỳ này</span>
              <span className="text-[13px] leading-[1.5] text-muted">{pv.reason}</span>
              <div>{pv.changes.map((c, i, a) => <KV key={c.label} label={c.label} value={<Diff before={c.before} after={c.after} />} last={i === a.length - 1} />)}</div>
              <div className="flex flex-col gap-1.5 rounded-btn bg-canvas p-3 text-[13px]">
                <span className="text-[11px] font-bold text-muted">KHÔNG ĐỔI</span>
                {pv.unchanged.map((u) => <div key={u.label} className="flex justify-between"><span className="text-muted">{u.label}</span><span className="font-semibold">{u.value}</span></div>)}
              </div>
              <Button onClick={async () => { setRes(await api.debits.postponeCommit(SLIP)); setView("ok"); }}>Xác nhận lưu thay đổi</Button>
              <Button variant="ghost" size="sm" onClick={() => setView("warn")}>Bỏ bản xem thử</Button>
            </>
          ) : res && (
            <>
              <ResultHero expression="happy" title={`Đã lưu kế hoạch ${res.newVersion}`} subtitle={res.message} />
              <Button href="/app/debit">Xem phiếu trích 3.000.000 ₫</Button>
            </>
          )}
        </section>
      </div>
    </Screen>
  );
}
