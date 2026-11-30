"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import type { FraudAssessment, TransferDraft } from "@/core/types";
import { api } from "@/core/api";
import { vnd } from "@/core/format";
import { cn } from "@/lib/cn";
import { Button } from "@/components/ui/Button";
import { BackIcon } from "@/components/ui/icons";
import { Checkbox, Loading, Sheet } from "@/components/ui/primitives";
import { Mascot, ResultHero } from "@/components/piggy";

/** Phần màn chuyển tiền của app chủ (wireframe xám) */
function HostTransfer({ d }: { d: TransferDraft }) {
  return (
    <div className="flex flex-col bg-host-bg text-host-ink">
      <div className="flex items-center gap-2.5 border-b border-host-block bg-white px-4 pt-[max(52px,env(safe-area-inset-top))] pb-3 md:pt-3">
        <Link href="/app" aria-label="Quay lại" className="flex size-11 items-center justify-center rounded-btn bg-host-block"><BackIcon size={18} /></Link>
        <span className="text-[17px] font-semibold">Chuyển tiền</span>
      </div>
      <div className="flex flex-col gap-3 p-4">
        <div className="flex items-center gap-3 rounded-2xl border border-host-block bg-white p-3.5">
          <span className="size-10 rounded-full bg-host-block" />
          <span className="flex flex-col"><span className="text-sm font-semibold">{d.recipientName}</span><span className="text-xs text-host-muted">{d.bankMasked}</span></span>
        </div>
        <div className="flex flex-col gap-1 rounded-2xl border border-host-block bg-white p-3.5">
          <span className="text-xs text-host-muted">Số tiền</span>
          <span className="tnum text-2xl font-semibold">{vnd(d.amount)}</span>
          <span className="text-xs text-host-muted">Nội dung: {d.note}</span>
        </div>
        <span className="h-[52px] rounded-full bg-host-dot" />
      </div>
    </div>
  );
}

function SecondConfirm({ d, onBack, onSend, withAmountLine }: { d: TransferDraft; onBack: () => void; onSend: () => void; withAmountLine?: boolean }) {
  const [ack, setAck] = useState(false);
  return (
    <>
      <span className="text-lg font-semibold">Xác nhận lần 2</span>
      <span className="text-sm font-semibold text-danger-700">Nếu đây là lừa đảo, rất khó lấy lại tiền.</span>
      {withAmountLine && <span className="text-[13px] leading-[1.5] text-muted">Bạn sắp chuyển {vnd(d.amount)} cho {d.recipientName} dù Piggy đã cảnh báo 3 dấu hiệu lừa đảo.</span>}
      <Checkbox checked={ack} onChange={setAck} className="text-[13px] leading-[1.45]">Tôi đã đọc cảnh báo và tự chịu trách nhiệm với giao dịch này.</Checkbox>
      <Button variant="secondary" onClick={onBack}>Quay lại cảnh báo</Button>
      <Button variant="danger" disabled={!ack} onClick={async () => { await api.transfers.override(d); onSend(); }}>Xác nhận chuyển</Button>
    </>
  );
}

const SENT = "Giao dịch tiếp tục xác thực như bình thường. Piggy đã ghi lại việc bạn bỏ qua cảnh báo. Nếu nghi ngờ bị lừa, liên hệ hỗ trợ ngay.";
const REASONS = ["Mạo danh", "Đầu tư lãi cao", "Việc làm online", "Khác"];

/** 17 · Cảnh báo lừa đảo (US10.01 · US10.03 · US10.04 · US10.06) */
export function TransferWarningScreen() {
  const [d, setD] = useState<TransferDraft | null>(null);
  const [a, setA] = useState<FraudAssessment | null>(null);
  const [view, setView] = useState<"warn" | "confirm" | "cancel" | "sent">("warn");
  const [reported, setReported] = useState(false);
  const [reason, setReason] = useState<string | null>(null);

  useEffect(() => {
    api.transfers.draft("suspicious").then(async (x) => { setD(x); setA(await api.transfers.assess(x)); });
  }, []);

  if (!d || !a) return <div className="min-h-dvh bg-host-bg"><Loading /></div>;
  return (
    <div className="grid min-h-dvh bg-host-bg">
      <div className="col-start-1 row-start-1"><HostTransfer d={d} /></div>
      <div aria-hidden className="col-start-1 row-start-1 bg-ink/45" />
      <section aria-label="Cảnh báo lừa đảo" className="col-start-1 row-start-1 flex flex-col gap-3 self-end rounded-t-sheet bg-white px-5 pt-2.5 pb-[max(24px,env(safe-area-inset-bottom))]">
        <span aria-hidden className="mx-auto h-[5px] w-10 rounded-full bg-line" />
        {view === "warn" && (
          <>
            <div className="flex items-center gap-3">
              <Mascot expression="alert" size={60} />
              <span className="flex flex-col items-start gap-1">
                <span className="rounded-full bg-danger-700 px-2.5 py-0.5 text-[11px] font-bold text-white">RỦI RO CAO</span>
                <span className="text-lg font-semibold">Piggy thấy {a.signals.length} dấu hiệu lừa đảo</span>
              </span>
            </div>
            <ol className="flex flex-col gap-3">
              {a.signals.map((s, i) => (
                <li key={s.title} className="flex gap-2.5">
                  <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-danger-50 text-xs font-bold text-danger-700">{i + 1}</span>
                  <span className="flex flex-1 flex-col gap-1">
                    <span className="text-sm font-semibold">{s.title}</span>
                    <span className="text-[13px] leading-[1.45] text-muted">{s.detail}</span>
                    {s.rateBars && (
                      <span className="mt-1 flex flex-col gap-1">
                        {s.rateBars.map((b, k) => (
                          <span key={b.label} className="flex items-center gap-2 text-[11px] text-muted">
                            <span className={cn("h-2 rounded-full", k === 0 ? "bg-danger-700" : "bg-visor-400")} style={{ width: `${Math.max(8, (b.value / s.rateBars![0].value) * 230)}px` }} />
                            {b.label}
                          </span>
                        ))}
                      </span>
                    )}
                  </span>
                </li>
              ))}
            </ol>
            <Button onClick={() => setView("cancel")}>Hủy giao dịch</Button>
            <div className="grid grid-cols-2 gap-2">
              <Button size="sm" variant="dangerOutline" onClick={() => setView("confirm")}>Vẫn chuyển</Button>
              <Button size="sm" variant="secondary" disabled={reported} onClick={async () => { await api.transfers.report(d); setReported(true); }}>Báo cáo tài khoản này</Button>
            </div>
            {!reported ? (
              <span className="text-center text-xs text-muted">Danh tính người báo cáo được bảo mật tuyệt đối.</span>
            ) : (
              <div className="flex flex-col gap-2 rounded-btn bg-success-50 p-3">
                <span role="status" className="text-[13px] leading-[1.45] text-success-700">Cảm ơn bạn. Báo cáo đã gửi tới bộ phận chống gian lận, danh tính của bạn được bảo mật.</span>
                <span className="text-xs text-muted">Thêm lý do (không bắt buộc)</span>
                <div className="flex flex-wrap gap-1.5">
                  {REASONS.map((r) => (
                    <button key={r} type="button" aria-pressed={reason === r} onClick={() => { setReason(r); api.transfers.report(d, r); }}
                      className={cn("h-8 rounded-full px-3 text-xs font-semibold", reason === r ? "bg-ink text-white" : "border border-line bg-white")}>{r}</button>
                  ))}
                </div>
              </div>
            )}
          </>
        )}
        {view === "confirm" && <SecondConfirm d={d} withAmountLine onBack={() => setView("warn")} onSend={() => setView("sent")} />}
        {view === "cancel" && (
          <>
            <ResultHero expression="happy" title="Đã hủy giao dịch" subtitle={`${vnd(d.amount)} vẫn an toàn trong ví của bạn.`} />
            <Button href="/app">Về trang chủ</Button>
          </>
        )}
        {view === "sent" && (
          <>
            <span className="text-lg font-semibold">Chuyển sang bước xác thực</span>
            <span className="text-sm leading-[1.5] text-muted">{SENT}</span>
            <Button href="/app" variant="secondary">Về trang chủ</Button>
          </>
        )}
      </section>
    </div>
  );
}

/** 18 · Tài khoản trong danh sách đen (US10.02 · US10.04) — cảnh báo đỏ toàn màn hình, không chặn cứng. */
export function BlacklistedTransferScreen() {
  const [d, setD] = useState<TransferDraft | null>(null);
  const [a, setA] = useState<FraudAssessment | null>(null);
  const [view, setView] = useState<"warn" | "confirm" | "sent">("warn");

  useEffect(() => {
    api.transfers.draft("blacklisted").then(async (x) => { setD(x); setA(await api.transfers.assess(x)); });
  }, []);

  if (!d || !a) return <div className="min-h-dvh bg-host-bg"><Loading /></div>;
  return (
    <div className="relative min-h-dvh">
      <div aria-hidden className="absolute inset-0 overflow-hidden"><HostTransfer d={d} /></div>
      <section aria-label="Cảnh báo cao nhất" className="relative flex min-h-dvh flex-col bg-danger-700 px-5 pt-[max(76px,env(safe-area-inset-top))] pb-[max(30px,env(safe-area-inset-bottom))] text-white md:pt-12">
        <div className="flex flex-col items-center gap-3 text-center">
          <span className="rounded-[32px] bg-white p-0"><Mascot expression="alert" size={112} /></span>
          <span className="text-xs font-bold tracking-[1.5px]">CẢNH BÁO CAO NHẤT</span>
          <h1 className="text-[23px] leading-[1.35] font-semibold">Tài khoản này đã bị báo cáo lừa đảo và được Piggy xác minh.</h1>
        </div>
        <div className="mt-4 flex flex-col gap-2 rounded-card bg-white/12 p-3.5 text-sm leading-[1.5]">
          <span>{d.recipientName} · {d.bankMasked}</span>
          <span>Số tiền {vnd(d.amount)} · Nội dung: {d.note}</span>
          <span className="text-[13px] text-[#FFD6DB]">{a.blacklistNote}</span>
        </div>
        <div className="mt-auto flex flex-col gap-3 pt-8">
          <Button href="/app" variant="onDanger">Hủy giao dịch</Button>
          <Button size="md" variant="onDangerOutline" onClick={() => setView("confirm")}>Vẫn chuyển</Button>
        </div>
      </section>
      <Sheet open={view === "confirm"} onClose={() => setView("warn")} label="Xác nhận lần 2">
        <SecondConfirm d={d} onBack={() => setView("warn")} onSend={() => setView("sent")} />
      </Sheet>
      <Sheet open={view === "sent"} label="Chuyển sang bước xác thực">
        <span className="text-lg font-semibold">Chuyển sang bước xác thực</span>
        <span className="text-sm leading-[1.5] text-muted">{SENT}</span>
        <Button href="/app" variant="secondary">Về trang chủ</Button>
      </Sheet>
    </div>
  );
}
