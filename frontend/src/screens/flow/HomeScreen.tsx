"use client";
import Link from "next/link";
import { api } from "@/core/api";
import { useApi } from "@/core/useApi";
import { vnd } from "@/core/format";
import { Avatar } from "@/components/piggy";

/**
 * 06 · Điểm vào trên Trang chủ.
 * App chủ giữ nguyên (wireframe xám). Piggy chỉ xuất hiện dạng nút nổi + bong bóng gợi ý.
 */
export function HomeScreen() {
  const { data } = useApi(api.wallet.summary);
  const quick = ["Chuyển tiền", "Thanh toán", "Nạp ĐT", "Quét QR", "Ngân hàng", "Tiết kiệm", "Ưu đãi", "Tất cả"];

  return (
    <div className="relative flex min-h-dvh flex-col bg-host-bg text-host-ink">
      <div className="flex flex-1 flex-col gap-4 px-5 pt-[max(54px,env(safe-area-inset-top))] pb-44 md:pt-8">
        <div className="flex items-center gap-3">
          <span className="size-10 rounded-full bg-host-dot" />
          <span className="flex-1 text-base font-semibold">Xin chào, {data?.displayName ?? "…"}</span>
          <button aria-label="Tìm kiếm" className="size-11 rounded-btn bg-host-block" />
          <button aria-label="Thông báo" className="size-11 rounded-btn bg-host-block" />
        </div>

        <div className="flex items-center justify-between rounded-[20px] border border-host-block bg-white p-4">
          <div className="flex flex-col gap-1">
            <span className="text-[13px] text-host-muted">Số dư ví</span>
            <span className="tnum text-[26px] font-semibold">{data ? vnd(data.balance) : "—"}</span>
          </div>
          <button className="h-10 rounded-full bg-host-block px-4 text-[13px] font-medium">Nạp tiền</button>
        </div>

        <div className="grid grid-cols-4 gap-y-4">
          {quick.map((q) => {
            const inner = (
              <>
                <span className="size-12 rounded-[14px] bg-host-block" />
                <span className="text-[11px] text-host-muted">{q}</span>
              </>
            );
            return q === "Chuyển tiền" ? (
              <Link key={q} href="/app/transfer" className="flex flex-col items-center gap-1.5">
                {inner}
              </Link>
            ) : (
              <div key={q} className="flex flex-col items-center gap-1.5">
                {inner}
              </div>
            );
          })}
        </div>

        <div className="flex h-[104px] items-center justify-center rounded-card bg-host-block text-[13px] text-host-muted">Banner ưu đãi</div>

        <div className="flex flex-col gap-3">
          <span className="text-[15px] font-semibold">Giao dịch gần đây</span>
          {data?.recent.map((r) => (
            <div key={r.label} className="flex items-center gap-3">
              <span className="size-9 rounded-full bg-host-block" />
              <span className="flex flex-1 flex-col gap-1">
                <span className="text-sm">{r.label}</span>
                <span className="h-2 w-20 rounded bg-host-block" />
              </span>
              <span className="tnum text-sm text-host-muted">{vnd(r.amount)}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Bong bóng gợi ý + nút Piggy nổi + thanh tab của app chủ */}
      <div className="sticky bottom-0 z-20">
        <div className="pointer-events-none absolute right-0 bottom-full left-0 flex items-end justify-end gap-2 px-4 pb-3">
          {data?.piggyNudge && (
            <div className="pointer-events-auto flex max-w-[250px] flex-col gap-1.5 rounded-[18px_18px_6px_18px] border border-pink-400 bg-white p-3.5 shadow-bubble">
              <span className="text-xs font-bold text-pink-700">Piggy</span>
              <span className="text-[13px] leading-[1.45] text-ink">{data.piggyNudge.message}</span>
              <Link href="/app/intro" className="text-[13px] font-semibold text-pink-700">
                Nói chuyện với Piggy
              </Link>
            </div>
          )}
          <Link href="/app/intro" aria-label="Mở Piggy" className="pointer-events-auto flex size-16 shrink-0 items-center justify-center rounded-full bg-pink-400 shadow-float">
            <Avatar size={60} />
          </Link>
        </div>
        <nav className="grid grid-cols-5 border-t border-host-block bg-white pt-2.5 pb-[max(12px,env(safe-area-inset-bottom))]">
          {["Trang chủ", "Ưu đãi", "Quét QR", "Lịch sử", "Tôi"].map((t, i) => (
            <span key={t} className="flex flex-col items-center gap-1 text-[11px]">
              <span className={i === 0 ? "size-6 rounded-[7px] bg-host-faint" : "size-6 rounded-[7px] bg-host-dot"} />
              <span className={i === 0 ? "font-semibold" : "text-host-muted"}>{t}</span>
            </span>
          ))}
        </nav>
      </div>
    </div>
  );
}
