"use client";
import { useState } from "react";
import { Button, TextLink } from "@/components/ui/Button";
import { DesignIcon, Mascot } from "@/components/piggy";

/**
 * 00 · Giới thiệu trợ lý Piggy
 */
export function IntroScreen() {
  const [how, setHow] = useState(false);
  return (
    <div className="grid min-h-dvh bg-canvas">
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
              <Mascot expression="happy" size={116} />
              <h1 className="text-center text-[22px] font-semibold">Chào bạn, mình là Piggy</h1>
              <p className="text-center text-xs font-medium text-pink-700">
                Biến dòng tiền thực tế thành kế hoạch đa mục tiêu có thể điều chỉnh &amp; thực thi
              </p>
            </div>
            <div className="flex gap-2.5 rounded-card bg-visor-50 p-4 text-[14px] leading-[1.55]">
              <DesignIcon name="intro-spark" className="mt-1 self-start" />
              <span>
                Piggy giúp bạn tính khoản dư an toàn, đàm phán phương án cho nhiều mục tiêu cùng lúc và xử lý biến cố trên ví mô phỏng.
                Mọi kịch bản quỹ chỉ mang tính mô phỏng theo nhóm tài sản; Piggy không khuyến nghị mua, bán hoặc nắm giữ mã cổ phiếu hay quỹ cụ thể.
              </span>
            </div>
            <TextLink onClick={() => setHow(true)} className="self-center">
              Cách Piggy tính toán &amp; ranh giới pháp lý
            </TextLink>
            <Button href="/app/consent">Bắt đầu lập kế hoạch</Button>
          </>
        ) : (
          <>
            <h2 className="text-lg font-semibold">Cách Piggy hoạt động</h2>
            <div className="flex flex-col gap-3 text-sm leading-[1.55]">
              <p><strong>1. Solver tính mọi con số:</strong> Bộ giải định lượng tính mức góp, phương án đánh đổi và phân bổ mô phỏng theo chính sách cố định. AI chỉ trích xuất mục tiêu và giải thích dựa trên số liệu đã kiểm chứng.</p>
              <p><strong>2. Bạn kiểm soát việc trích tiền:</strong> Mọi kỳ góp trên ví mô phỏng chỉ chạy khi bạn xác nhận. Khi đầu tư chứng chỉ quỹ thực tế, hệ thống sẽ chuyển sang đối tác quản lý quỹ/phân phối được UBCKNN cấp phép.</p>
            </div>
            <Button variant="secondary" onClick={() => setHow(false)}>Đã hiểu</Button>
          </>
        )}
      </section>
    </div>
  );
}
