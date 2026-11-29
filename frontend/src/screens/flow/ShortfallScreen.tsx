"use client";
import { useState } from "react";
import type { ShortfallOption } from "@/core/types";
import { api } from "@/core/api";
import { useApi } from "@/core/useApi";
import { cn } from "@/lib/cn";
import { Button } from "@/components/ui/Button";
import { Loading, RadioDot, Tag } from "@/components/ui/primitives";
import { Mascot, Screen, ScreenHeader } from "@/components/piggy";
import { planPreviewStore } from "./PlanPreviewScreen";

const TONE: Record<ShortfallOption["tone"], "success" | "warn" | "visor"> = { good: "success", warn: "warn", info: "visor" };

/** 11 · 3 phương án khi thiếu tiền (US6.07) — Giai đoạn 1 giữ nguyên trong mọi phương án. */
export function ShortfallScreen() {
  const { data: opts } = useApi(api.plans.shortfallOptions);
  const [sel, setSel] = useState<ShortfallOption["id"]>("extend");
  const [kept, setKept] = useState(false);

  return (
    <Screen>
      <ScreenHeader title="Kế hoạch · Đặt cọc căn hộ" subtitle="Phiên bản v1 · đang áp dụng" back="/app/plan" />
      <div className="flex-1 bg-ink/45 pt-4">
        <section aria-label="Phương án khi thiếu tiền" className="flex min-h-full flex-col gap-3 rounded-t-sheet bg-white px-5 pt-2.5 pb-8">
          <span aria-hidden className="mx-auto h-[5px] w-10 rounded-full bg-line" />
          <div className="flex items-center gap-3">
            <Mascot expression="thinking" size={56} />
            <span className="flex flex-col">
              <span className="text-[19px] font-semibold">Còn thiếu khoảng 38,6 triệu</span>
              <span className="text-[13px] text-muted">Chọn một cách để chạm mục tiêu 300 triệu</span>
            </span>
          </div>
          {!opts ? <Loading /> : (
            <div role="radiogroup" aria-label="Phương án" className="flex flex-col gap-2">
              {opts.map((o) => (
                <button key={o.id} type="button" role="radio" aria-checked={sel === o.id} onClick={() => setSel(o.id)}
                  className={cn("flex items-start gap-3 rounded-2xl bg-white p-3.5 text-left", sel === o.id ? "border-2 border-ink" : "border border-line")}>
                  <RadioDot on={sel === o.id} />
                  <span className="flex flex-col gap-1.5">
                    <span className="text-[15px] leading-[1.3] font-semibold">{o.title}</span>
                    <span className="text-[13px] leading-[1.45] text-muted">{o.description}</span>
                    <Tag tone={TONE[o.tone]} className="w-fit">{o.tag}</Tag>
                  </span>
                </button>
              ))}
            </div>
          )}
          <p className="text-xs leading-[1.5] text-muted">Giai đoạn 1 (xây quỹ khẩn cấp) giữ nguyên trong mọi phương án. Lựa chọn sẽ tạo Bản xem thử, kế hoạch v1 chưa thay đổi.</p>
          {!kept ? (
            <>
              <Button href="/app/plan/preview" onClick={() => (planPreviewStore.option = sel)}>Tạo Bản xem thử</Button>
              <Button variant="ghost" size="sm" onClick={() => setKept(true)}>Giữ kế hoạch hiện tại</Button>
            </>
          ) : (
            <>
              <span role="status" className="rounded-btn bg-visor-50 p-3 text-center text-sm font-semibold">Kế hoạch dự kiến đạt 87% mục tiêu</span>
              <Button href="/app/plan" variant="secondary">Về kế hoạch</Button>
            </>
          )}
        </section>
      </div>
    </Screen>
  );
}
