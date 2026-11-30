"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { api } from "@/core/api";
import { cn } from "@/lib/cn";
import { Button } from "@/components/ui/Button";
import { BackIcon, CheckIcon } from "@/components/ui/icons";
import { BottomBar, Mascot, Screen } from "@/components/piggy";
import { riskAnswersStore } from "./RiskQuizScreen";

const STEPS = [
  ["Đọc dòng tiền 3 tháng", "Khoản dư nền 6.000.000 ₫/tháng"],
  ["Tính quỹ khẩn cấp", "E × (N + 0,5) = 56.000.000 ₫"],
  ["Quy đổi khẩu vị rủi ro", "3 câu trả lời → mức và trần theo kỳ hạn"],
  ["Lập kế hoạch 3 giai đoạn", "Mốc đủ quỹ, phân bổ, dự phóng cuối kỳ"],
];

/**
 * 08b · Piggy đang tính toán (màn phụ).
 * Bản này: chấm điểm rủi ro thật qua API rồi chạy hiệu ứng 4 bước.
 * Khi backend có job/stream trạng thái engine, thay timer bằng tiến độ thật (xem README).
 */
/** Thời gian hiển thị mỗi bước tiến trình (ms). Chỉ để minh họa; khi tích hợp nên chờ api.risk.score trả về. */
const STEP_MS = 1100;

export function CalculatingScreen() {
  const [step, setStep] = useState(0);
  const [run, setRun] = useState(0);
  const timer = useRef<ReturnType<typeof setInterval>>(undefined);

  useEffect(() => {
    api.risk.score(riskAnswersStore.answers).catch(() => undefined);
    timer.current = setInterval(() => setStep((s) => (s >= 4 ? s : s + 1)), STEP_MS);
    return () => clearInterval(timer.current);
  }, [run]);

  const done = step >= 4;
  const pct = Math.min(100, Math.round((step / 4) * 100));

  return (
    <Screen>
      <div className="px-3 pt-[max(52px,env(safe-area-inset-top))] md:pt-3">
        <Link href="/app/risk/quiz" aria-label="Quay lại" className="flex size-11 items-center justify-center"><BackIcon /></Link>
      </div>
      <main className="flex flex-1 flex-col items-center gap-3 px-6 pt-2">
        <Mascot expression={done ? "happy" : "thinking"} size={150} bob={!done} />
        <h1 role="status" aria-live="polite" className="text-[22px] font-semibold">{done ? "Xong rồi! Kế hoạch đã sẵn sàng" : "Piggy đang tính toán…"}</h1>
        <p className="text-center text-sm leading-[1.5] text-muted">Mọi con số do hệ thống tính theo quy tắc cố định. Trợ lý AI Piggy chỉ diễn giải lại kết quả.</p>
        <div className="flex w-full flex-col items-end gap-1">
          <div role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label="Tiến độ tính toán" className="h-2 w-full overflow-hidden rounded-full bg-white">
            <span className="block h-full rounded-full bg-ink transition-[width] duration-700" style={{ width: `${pct}%` }} />
          </div>
          <span className="text-xs font-semibold text-muted">{pct}%</span>
        </div>
        <ol className="flex w-full flex-col gap-3 rounded-[20px] bg-white p-4">
          {STEPS.map(([label, sub], i) => (
            <li key={label} className="flex items-start gap-3">
              {i < step ? (
                <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-success-700 text-white"><CheckIcon size={14} /></span>
              ) : i === step ? (
                <span aria-hidden className="size-6 shrink-0 animate-spin-slow rounded-full border-[3px] border-visor-200 border-t-ink" />
              ) : (
                <span className="size-6 shrink-0 rounded-full border-2 border-line" />
              )}
              <span className="flex flex-col">
                <span className={cn("text-sm", i <= step ? "font-semibold" : "font-medium text-muted")}>{label}</span>
                <span className="text-xs text-muted">{sub}</span>
              </span>
            </li>
          ))}
        </ol>
      </main>
      <BottomBar className="border-0 bg-transparent">
        {done ? (
          <>
            <Button href="/app/risk/result">Xem kết quả</Button>
            <Button variant="ghost" size="sm" onClick={() => { setStep(0); setRun(run + 1); }}>Xem lại hiệu ứng</Button>
          </>
        ) : (
          <span className="text-center text-xs text-muted">Thường chỉ mất vài giây. Bạn đừng đóng ứng dụng nhé.</span>
        )}
      </BottomBar>
    </Screen>
  );
}
