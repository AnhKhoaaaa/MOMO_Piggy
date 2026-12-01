"use client";
import { useState, useRef } from "react";
import type { TransferPreview, TransferResult } from "@/core/types";
import { api, newIdempotencyKey } from "@/core/api";
import { useApi, useMutation } from "@/core/useApi";
import { num, vnd } from "@/core/format";
import { Button } from "@/components/ui/Button";
import { Checkbox, Diff, KV, Loading, ProgressBar, Sheet } from "@/components/ui/primitives";
import { AiBanner, AiBubble, ChatHeader, Mascot, PinSheet, Screen, TttLegal, Eyebrow } from "@/components/piggy";

type View = "suggest" | "compare" | "preview" | "pin" | "done" | "declined";

const COMPARE = [
  ["Bản chất", "Sản phẩm tích lũy hợp tác kinh doanh với Finsight", "Tiền gửi tại ngân hàng"],
  ["Bảo hiểm tiền gửi", "Không thuộc", "Có"],
  ["Sinh lời", "Tỷ suất sinh lời ~4,0%/năm, có thể thay đổi", "Lãi suất theo kỳ hạn"],
  ["Rủi ro", "Rủi ro rất thấp (Thanh khoản T+0)", "Rất thấp"],
  ["Rút tiền", "Về ví ngay trong ngày (T+0)", "Theo kỳ hạn, tất toán online"],
];

/** 13 · Chuyển vào Túi Thần Tài (US4.08 · US4.09) — đặt sau khi lưu kế hoạch. */
export function TttScreen() {
  const { data: s } = useApi(api.ttt.suggestion);
  const [view, setView] = useState<View>("suggest");
  const [raw, setRaw] = useState("8.000.000");
  const [ok, setOk] = useState(false);
  const [why, setWhy] = useState(false);
  const [later, setLater] = useState(false);
  const [preview, setPreview] = useState<TransferPreview | null>(null);
  const [result, setResult] = useState<TransferResult | null>(null);
  /** Tạo 1 lần khi người dùng xác nhận lần đầu, dùng lại nếu bấm lại/thử lại (chống trùng lệnh). */
  const idemRef = useRef<string | null>(null);
  const idem = () => (idemRef.current ??= newIdempotencyKey());
  const transfer = useMutation(api.ttt.transfer);

  const amount = Number(raw.replace(/\D/g, "") || 0);
  const valid = !!s && amount >= s.minAmount && amount <= s.maxAmount;
  const t1Line = valid && s ? `tháng ${Math.ceil((s.fundGap - amount) / 6_000_000)} thay vì tháng ${s.currentT1Month}` : `tháng ${s?.currentT1Month ?? 10}`;

  const toPreview = async () => { setPreview(await api.ttt.preview(amount)); setView("preview"); };

  return (
    <div className="relative">
      <Screen>
        <ChatHeader back="/app/plan/preview" />
        <AiBanner />
        {!s ? <Loading /> : (
          <main className="flex flex-1 flex-col gap-3 p-4">
            <AiBubble>{s.message}</AiBubble>
            {view !== "done" && (
              <div className="ml-9 flex flex-col gap-3 rounded-card bg-white p-3.5">
                <Eyebrow>Gợi ý chuyển 1 lần vào quỹ khẩn cấp</Eyebrow>
                <label className="flex flex-col gap-1.5 text-xs text-muted">
                  Số tiền chuyển ({num(s.minAmount)} – {num(s.maxAmount)} ₫)
                  <input inputMode="numeric" value={raw} onChange={(e) => { const d = e.target.value.replace(/\D/g, ""); setRaw(d ? num(Number(d)) : ""); }}
                    className="tnum h-12 rounded-btn border border-line px-3 text-xl font-semibold text-ink outline-none focus:border-visor-400" />
                </label>
                {!valid && <span role="alert" className="text-xs font-medium text-danger-700">Chỉ nhận từ {vnd(s.minAmount)} đến {vnd(s.maxAmount)}</span>}
                <div>
                  <KV label="Số dư nhàn rỗi" note="Ví thấp nhất 30 ngày − tiền gắn mục tiêu" value={vnd(s.idleBalance)} />
                  <KV label="Phần quỹ còn thiếu" value={vnd(s.fundGap)} />
                  <KV label="Mốc đủ quỹ" value={t1Line} bold last />
                </div>
                <button type="button" onClick={() => setWhy(!why)} className="self-center text-[13px] font-semibold text-pink-700">Vì sao số dư ví không tính là quỹ?</button>
                {why && <span className="rounded-lg bg-visor-50 p-2.5 text-xs leading-[1.5]">Tiền trong ví dùng chi tiêu hằng ngày và trả hóa đơn nên dễ tiêu lẫn. Nếu tính ví, trạng thái quỹ sẽ nhảy: đầu tháng nhận lương báo đủ, cuối tháng trả tiền nhà báo thiếu.</span>}
                <TttLegal />
                <Button size="md" disabled={!valid} onClick={() => (ok ? toPreview() : setView("compare"))}>
                  {valid ? `Chuyển ${raw} ₫ vào quỹ` : "Chuyển vào quỹ"}
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setView("declined")}>Không, cảm ơn</Button>
              </div>
            )}
          </main>
        )}
      </Screen>

      <Sheet open={view === "compare"} onClose={() => setView("suggest")} label="So sánh Túi Thần Tài và tiền gửi">
        <span className="text-lg font-semibold">Túi Thần Tài khác tiền gửi ngân hàng thế nào?</span>
        <div className="overflow-hidden rounded-field border border-line text-xs">
          <div className="grid grid-cols-[84px_1fr_1fr] bg-visor-50 font-semibold"><span className="p-2" /><span className="p-2">Túi Thần Tài</span><span className="p-2">Tiền gửi ngân hàng</span></div>
          {COMPARE.map(([k, a, b]) => (
            <div key={k} className="grid grid-cols-[84px_1fr_1fr] border-t border-line leading-[1.4]"><span className="p-2 text-muted">{k}</span><span className="p-2">{a}</span><span className="p-2">{b}</span></div>
          ))}
        </div>
        <Checkbox checked={ok} onChange={setOk} className="text-[13px] leading-[1.45]">Tôi đã hiểu Túi Thần Tài không phải tiền gửi ngân hàng và không được bảo hiểm tiền gửi</Checkbox>
        <Button disabled={!ok} onClick={toPreview}>Tiếp tục</Button>
        <Button variant="ghost" size="sm" onClick={() => setLater(true)}>Để sau</Button>
        {later && <span className="text-xs leading-[1.5] text-muted">Giai đoạn 1 cần Túi Thần Tài để chứa quỹ khẩn cấp. Khi chưa xác nhận, Piggy chưa phân bổ hay chuyển tiền vào đây.</span>}
      </Sheet>

      <Sheet open={view === "preview"} onClose={() => setView("suggest")} label="Bản xem thử chuyển tiền">
        <span className="w-fit rounded-[10px] bg-gold-50 px-2.5 py-1.5 text-xs font-bold text-gold-800">Bản xem thử – chưa lưu</span>
        <span className="text-lg font-semibold">Chuyển {raw} ₫ vào Túi Thần Tài</span>
        <div>{preview?.changes.map((c, i, a) => <KV key={c.label} label={c.label} value={<Diff before={c.before} after={c.after} />} last={i === a.length - 1} />)}</div>
        <p className="text-xs text-muted">Kế hoạch v2 và số dư chưa thay đổi cho tới khi bạn xác thực.</p>
        <Button onClick={() => setView("pin")}>Xác nhận chuyển {raw} ₫</Button>
        <Button variant="ghost" size="sm" onClick={() => setView("suggest")}>Quay lại</Button>
      </Sheet>

      <PinSheet
        open={view === "pin"}
        pending={transfer.pending}
        description={`Chuyển từ Ví Piggy vào Túi Thần Tài · ${raw} ₫. Mức này dùng Mock PIN theo BR-15 (chuyển nội bộ ≤ 10 triệu).`}
        onCancel={() => setView("suggest")}
        onConfirm={async () => { setResult(await transfer.run(amount, "123456", idem())); setView("done"); }}
      />

      <Sheet open={view === "done"} label="Đã chuyển vào quỹ">
        {result && (
          <>
            <div className="flex flex-col items-center gap-1 text-center">
              <Mascot expression="rewarded" size={110} />
              <span className="text-xl font-semibold">Đã chuyển {vnd(result.amount)}</span>
              <span className="text-xs text-muted">Mã giao dịch #{result.transactionId}</span>
            </div>
            <div className="flex flex-col gap-1.5 rounded-field bg-visor-50 p-3">
              <div className="flex justify-between text-[13px]"><span>Quỹ khẩn cấp</span><span className="tnum font-semibold">{num(result.fundBalance)} / {num(result.fundTarget)} ₫ · {result.fundPercent}%</span></div>
              <ProgressBar value={result.fundBalance / result.fundTarget} className="bg-white" tone="pink" />
            </div>
            <span className="text-[13px] leading-[1.5]">Mốc đủ quỹ mới: tháng {result.newT1Month} ({result.newT1Date}). Mức rủi ro hiện hành vẫn là 2 cho tới khi đủ quỹ.</span>
            <Button href="/app/debit">Tạo phiếu trích kỳ đầu</Button>
          </>
        )}
      </Sheet>

      <Sheet open={view === "declined"} onClose={() => setView("suggest")} label="Đã bỏ qua gợi ý">
        <span className="text-lg font-semibold">Đã bỏ qua gợi ý</span>
        <span className="text-sm leading-[1.5] text-muted">Piggy không chuyển tiền. Gợi ý chỉ hiện lại khi số dư nhàn rỗi của bạn thay đổi.</span>
        <Button href="/app/debit">Tạo phiếu trích kỳ đầu</Button>
      </Sheet>
    </div>
  );
}
