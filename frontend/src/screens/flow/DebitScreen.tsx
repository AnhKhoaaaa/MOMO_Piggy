"use client";
import { useState, useRef } from "react";
import type { DebitConfirmResult } from "@/core/types";
import { api, newIdempotencyKey } from "@/core/api";
import { useApi, useMutation } from "@/core/useApi";
import { num, vnd } from "@/core/format";
import { Button } from "@/components/ui/Button";
import { Card, KV, Loading, ProgressBar, Sheet } from "@/components/ui/primitives";
import { BottomBar, PinSheet, ResultHero, Screen, ScreenBody, ScreenHeader, SimFooter, TttLegal } from "@/components/piggy";

/** 14 · Phiếu trích kỳ đầu (US8.01) — PIN mô phỏng (BR-15), chống trùng bằng Idempotency-Key. */
export function DebitScreen() {
  const { data: slip, reload } = useApi(api.debits.pending);
  const [view, setView] = useState<"ticket" | "pin" | "cancel" | "done">("ticket");
  const [res, setRes] = useState<DebitConfirmResult | null>(null);
  /** Tạo 1 lần khi người dùng xác nhận lần đầu, dùng lại nếu bấm lại/thử lại (chống trùng lệnh). */
  const idemRef = useRef<string | null>(null);
  const idem = () => (idemRef.current ??= newIdempotencyKey());
  const confirm = useMutation(api.debits.confirm);

  return (
    <Screen>
      <ScreenHeader title="Phiếu chờ xác nhận" subtitle={slip ? `Kế hoạch ${slip.planVersion} · Kỳ ${slip.period}` : undefined} back="/app/ttt" />
      {!slip ? <Loading /> : view !== "done" ? (
        <ScreenBody>
          <Card className="flex flex-col gap-1 rounded-hero">
            <div className="flex justify-between text-xs text-muted"><span>Mã phiếu #{slip.id}</span><span>Hết hạn sau {slip.expiresInMinutes} phút</span></div>
            <span className="mt-2 text-[13px] text-muted">Tổng trích kỳ này</span>
            <span className="tnum text-[32px] font-semibold tracking-tight">{vnd(slip.total)}</span>
            <span className="text-xs text-muted">= mức góp kỳ đầu của kế hoạch {slip.planVersion} · lưu {slip.savedOn}</span>
          </Card>
          <Card className="py-1">
            <KV label="Số dư Ví Piggy trước" note="Ví mô phỏng" value={vnd(slip.walletBefore)} />
            <KV label="Số dư ví sau khi trích" value={vnd(slip.walletAfter)} />
            {slip.lines.map((l) => (
              <div key={l.label} className="border-b border-line">
                <KV label={l.label} note={l.note} value={vnd(l.amount)} bold last />
                {l.legal && <TttLegal className="mb-2.5" />}
              </div>
            ))}
            <KV label="Phiên bản kế hoạch" value={slip.planVersion} bold last />
          </Card>
          <p className="text-xs leading-[1.5] text-muted">Tỷ suất sinh lời của Túi Thần Tài có thể thay đổi, không cam kết lợi nhuận. Piggy chỉ trích tiền khi bạn xác nhận và xác thực.</p>
        </ScreenBody>
      ) : res && (
        <ScreenBody className="gap-4">
          <ResultHero expression="rewarded" title="Trích tiền thành công" subtitle={`Mã giao dịch #${res.transactionId} · phiếu #${res.slipId}`} />
          <Card className="py-1">
            <KV label="Túi Thần Tài · Quỹ khẩn cấp" note={`Trước đó ${vnd(res.fundBefore)}`} value={vnd(res.fundBalance)} bold />
            <KV label="Mục tiêu · Đặt cọc căn hộ" note="Nhận tiền từ tháng 9" value={vnd(res.goalBalance)} />
            <KV label="Số dư Ví Piggy" value={vnd(res.walletBalance)} last />
          </Card>
          <Card className="flex flex-col gap-2">
            <div className="flex justify-between text-[13px]"><span>Tiến độ quỹ khẩn cấp</span><span className="font-semibold">{num(res.fundBalance / 1e6)} / {num(res.fundTarget / 1e6)} triệu · {Math.round((res.fundBalance / res.fundTarget) * 100)}%</span></div>
            <ProgressBar value={res.fundBalance / res.fundTarget} tone="pink" />
          </Card>
          <span className="text-center text-xs text-muted">Kỳ tiếp theo: Piggy sẽ nhắc bạn (tính năng giai đoạn sau)</span>
          <Button href="/app">Về trang chủ</Button>
        </ScreenBody>
      )}
      {slip && view !== "done" && (
        <BottomBar className="pb-2">
          <Button onClick={() => setView("pin")}>Xác nhận trích {vnd(slip.total)}</Button>
          <Button variant="ghost" size="sm" onClick={async () => { await api.debits.cancel(slip.id); setView("cancel"); }}>Hủy phiếu</Button>
        </BottomBar>
      )}
      <SimFooter />

      {slip && (
        <PinSheet
          open={view === "pin"}
          pending={confirm.pending}
          description={`Trích từ Ví Piggy vào Túi Thần Tài · ${vnd(slip.total)}. Mức này dùng Mock PIN theo BR-15 (chuyển nội bộ ≤ 10 triệu).`}
          onCancel={() => setView("ticket")}
          onConfirm={async () => { setRes(await confirm.run(slip.id, "123456", idem())); setView("done"); }}
        />
      )}
      <Sheet open={view === "cancel"} onClose={() => setView("ticket")} label="Phiếu đã hủy">
        <span className="text-lg font-semibold">Phiếu đã hủy</span>
        <span className="text-sm leading-[1.5] text-muted">Không có khoản tiền nào bị trừ. Bạn có thể tạo lại phiếu bất cứ lúc nào.</span>
        <Button variant="secondary" onClick={() => { reload(); setView("ticket"); }}>Tạo lại phiếu</Button>
      </Sheet>
    </Screen>
  );
}
