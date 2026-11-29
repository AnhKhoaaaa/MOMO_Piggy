"use client";
import { useState } from "react";
import { Button, TextLink } from "@/components/ui/Button";
import { SparkIcon } from "@/components/ui/icons";
import { Mascot } from "@/components/piggy";

/**
 * 00 · Giới thiệu trợ lý AI (US1.06)
 * Thẻ giới thiệu lần đầu, nằm trên nền app chủ. "Tôi đã hiểu" → không hiện lại (lưu cờ ở backend/hồ sơ).
 */
export function IntroScreen() {
  const [how, setHow] = useState(false);
  return (
    <div className="grid min-h-dvh bg-canvas">
      {/* nền giả lập màn app chủ phía sau */}
      <div aria-hidden className="col-start-1 row-start-1 flex flex-col gap-3 p-4">
        <div className="-mx-4 -mt-4 flex items-center gap-2.5 border-b border-host-block bg-white px-4 pt-[52px] pb-3 md:pt-4">
          <span className="size-9 rounded-full bg-host-block" />
          <span className="h-3.5 w-36 rounded-full bg-host-block" />
        </div>
        <span className="h-[120px] rounded-card bg-host-block" />
        <div className="grid grid-cols-4 gap-2.5">
          {Array.from({ length: 8 }, (_, i) => (
            <span key={i} className="h-16 rounded-[14px] bg-host-block" />
          ))}
        </div>
        <span className="h-[90px] rounded-card bg-host-block" />
      </div>
      <div aria-hidden className="col-start-1 row-start-1 bg-ink/45" />

      <section aria-label="Giới thiệu Piggy" className="col-start-1 row-start-1 flex flex-col gap-4 self-end rounded-t-sheet bg-white px-5 pt-2.5 pb-[max(30px,env(safe-area-inset-bottom))]">
        <span aria-hidden className="mx-auto h-[5px] w-10 rounded-full bg-line" />
        {!how ? (
          <>
            <div className="flex flex-col items-center gap-2">
              <Mascot expression="happy" size={120} />
              <h1 className="text-[21px] font-semibold">Chào bạn, mình là Piggy</h1>
            </div>
            <div className="flex gap-2.5 rounded-card bg-visor-50 p-4 text-[15px] leading-[1.55]">
              <SparkIcon size={16} className="mt-1 shrink-0 text-visor-700" />
              <span>Bạn đang trò chuyện với trợ lý AI trên ví mô phỏng. Mọi con số do hệ thống tính theo quy tắc cố định. Piggy không khuyến nghị mã cổ phiếu hay mã quỹ cụ thể.</span>
            </div>
            <TextLink onClick={() => setHow(true)} className="self-center">
              Cách Piggy tính
            </TextLink>
            <Button href="/app/consent">Tôi đã hiểu</Button>
          </>
        ) : (
          <>
            <h2 className="text-lg font-semibold">Cách Piggy tính</h2>
            <div className="flex flex-col gap-3 text-sm leading-[1.55]">
              <p><strong>Engine tính mọi con số</strong> theo bảng quy tắc có phiên bản. Trợ lý AI chỉ diễn giải lại các con số đó.</p>
              <p><strong>AI không tự trừ tiền.</strong> Tiền chỉ di chuyển khi bạn bấm xác nhận và qua bước xác thực.</p>
              <p><strong>Cần người thật hỗ trợ?</strong> Gọi CSKH [số tổng đài] hoặc chọn “Chat với nhân viên” trong mục Trợ giúp.</p>
            </div>
            <Button variant="secondary" onClick={() => setHow(false)}>Đã hiểu</Button>
          </>
        )}
      </section>
    </div>
  );
}
