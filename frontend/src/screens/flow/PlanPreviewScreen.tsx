"use client";
import { useEffect, useState } from "react";
import type { CommitResult, PlanPreview, ShortfallOption } from "@/core/types";
import { api } from "@/core/api";
import { Button } from "@/components/ui/Button";
import { Diff, Loading } from "@/components/ui/primitives";
import { AiBanner, AiBubble, ChatHeader, Screen, UserBubble } from "@/components/piggy";

/** Phương án người dùng chọn ở màn 11 (thay bằng state manager của dự án nếu có). */
export const planPreviewStore: { option: ShortfallOption["id"] } = { option: "extend" };

const ASK: Record<ShortfallOption["id"], string> = {
  extend: "Kéo dài thêm 5 tháng giúp mình",
  raise: "Tăng mức góp giai đoạn 2 giúp mình",
  retarget: "Điều chỉnh mục tiêu giúp mình",
};

/** 12 · Bản xem thử (US7.01 · US7.02) — chỉ "Xác nhận lưu thay đổi" mới tạo phiên bản mới. */
export function PlanPreviewScreen() {
  const [pv, setPv] = useState<PlanPreview | null>(null);
  const [status, setStatus] = useState<"pending" | "saved" | "dropped">("pending");
  const [result, setResult] = useState<CommitResult | null>(null);
  const [same, setSame] = useState(false);

  useEffect(() => { api.plans.preview(planPreviewStore.option).then(setPv); }, []);

  return (
    <Screen>
      <ChatHeader back="/app/plan/shortfall" />
      <AiBanner />
      <div className="mx-4 mt-2 rounded-btn bg-visor-50 px-3 py-2 text-xs font-semibold text-visor-700">
        Đang áp dụng: Kế hoạch {result?.newVersion ?? pv?.basedOnVersion ?? "v1"}
      </div>
      <main className="flex flex-1 flex-col gap-3 p-4">
        <UserBubble>{ASK[planPreviewStore.option]}</UserBubble>
        <AiBubble>Mình đã tạo bản xem thử, kế hoạch hiện tại chưa thay đổi. Số dư ví và các hũ cũng giữ nguyên.</AiBubble>
        {!pv ? <Loading lines={2} /> : status !== "dropped" && (
          <div className="ml-9 flex flex-col gap-2 rounded-card border-2 border-dashed border-visor-400 bg-white p-4">
            <span className="rounded-[10px] bg-gold-50 px-2.5 py-1.5 text-xs font-bold text-gold-800">Bản xem thử – chưa lưu</span>
            <span className="text-xs text-muted">{pv.reason}</span>
            {pv.changes.map((c) => (
              <div key={c.label} className="flex items-start justify-between gap-3 border-b border-line py-2 text-[13px]">
                <span className="text-muted">{c.label}</span>
                <span className="text-right"><Diff before={c.before} after={c.after} /></span>
              </div>
            ))}
            {same && (
              <div className="flex flex-col gap-1.5 rounded-btn bg-canvas p-3 text-[13px]">
                <span className="text-[11px] font-bold text-muted">KHÔNG ĐỔI</span>
                {pv.unchanged.map((u) => (
                  <div key={u.label} className="flex justify-between gap-3"><span className="text-muted">{u.label}</span><span className="font-semibold">{u.value}</span></div>
                ))}
                {pv.unchangedNote && <span className="text-xs leading-[1.45] text-muted">{pv.unchangedNote}</span>}
              </div>
            )}
            <button type="button" onClick={() => setSame(!same)} className="self-center py-1 text-[13px] font-semibold text-pink-700">
              {same ? "Thu gọn" : "Xem cả phần không đổi"}
            </button>
            {status === "pending" && (
              <>
                <Button size="md" onClick={async () => { setResult(await api.plans.commit(pv.previewId)); setStatus("saved"); }}>Xác nhận lưu thay đổi</Button>
                <Button size="sm" variant="ghost" onClick={async () => { await api.plans.discard(pv.previewId); setStatus("dropped"); }}>Bỏ bản xem thử</Button>
              </>
            )}
          </div>
        )}
        {status === "saved" && result && (
          <>
            <AiBubble>{result.message}</AiBubble>
            <Button href="/app/ttt">Tiếp tục</Button>
          </>
        )}
        {status === "dropped" && <AiBubble>Đã bỏ Bản xem thử. Kế hoạch {pv?.basedOnVersion} giữ nguyên.</AiBubble>}
      </main>
    </Screen>
  );
}
