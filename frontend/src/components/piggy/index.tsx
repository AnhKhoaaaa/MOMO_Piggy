"use client";
import Link from "next/link";
import { cn } from "@/lib/cn";
import { Button } from "@/components/ui/Button";
import { Notice, Sheet } from "@/components/ui/primitives";
import { TTT_LEGAL, TTT_RISK } from "@/core/api";

/* ---------- Mascot ---------- */
import { MASCOT_SRC, type Expression } from "./assets";
export { MASCOT_SRC, type Expression };

const designIcons = {
  back: [22, 22], check: [14, 14], "intro-spark": [16, 16],
  "plan-arrow": [18, 18], "plan-warning": [22, 22],
} as const;

export function DesignIcon({ name, className }: { name: keyof typeof designIcons; className?: string }) {
  const [width, height] = designIcons[name];
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={`/piggy/figma/${name}.svg`} alt="" width={width} height={height} className={cn("shrink-0", className)} />;
}

/** Toàn thân theo biểu cảm. Mỗi màn chỉ dùng một biểu cảm, khớp nội dung tin nhắn (guideline 02). */
export function Mascot({ expression = "default", size = 120, className, bob }: { expression?: Expression; size?: number; className?: string; bob?: boolean }) {
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={MASCOT_SRC[expression]} alt="" width={size} height={size} className={cn("shrink-0 object-contain", bob && "animate-bob", className)} />;
}

/** Biểu cảm gắn với trạng thái đang hiển thị. Khung giữ nguyên kích thước khi đổi ảnh. */
export function PiggyReaction({ expression, size = 44 }: { expression: Expression; size?: number }) {
  return (
    <span aria-hidden="true" data-expression={expression}
      className="piggy-reaction relative grid shrink-0 place-items-center rounded-full bg-pink-50" style={{ width: size, height: size }}>
      <span key={expression} data-expression={expression} className="piggy-expression grid size-full place-items-center">
        <Mascot expression={expression} size={Math.round(size * .93)} />
      </span>
    </span>
  );
}

/** Avatar khuôn mặt trên nền tròn hồng: 64 nút nổi · 40 đầu chat · 28 tin nhắn */
export function Avatar({ size = 28, className, ring }: { size?: number; className?: string; ring?: boolean }) {
  return (
    <span className={cn("inline-flex shrink-0 overflow-hidden rounded-full bg-pink-50", ring && "p-0.5", className)} style={{ width: size, height: size }}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={MASCOT_SRC.face} alt="" className="size-full rounded-full object-cover" />
    </span>
  );
}

/* ---------- Khung màn ---------- */
export function Screen({ children, className, fixed = false }: { children: React.ReactNode; className?: string; fixed?: boolean }) {
  return <div className={cn("relative flex min-h-0 min-w-0 flex-col bg-canvas", fixed ? "overflow-clip" : "overflow-y-auto overscroll-y-contain", className)}>{children}</div>;
}

export function ScreenBody({ children, className }: { children: React.ReactNode; className?: string }) {
  return <main className={cn("flex flex-1 flex-col gap-3 p-4", className)}>{children}</main>;
}

/** Header màn luồng Piggy: nút quay lại · tiêu đề + bước · nút Hỏi Piggy */
export function ScreenHeader({ title, subtitle, back, askHref = "/app/plan" }: { title: string; subtitle?: string; back?: string; askHref?: string | null }) {
  return (
    <header className="sticky top-0 z-20 flex shrink-0 items-center gap-2 border-b border-line bg-white px-3 pt-[calc(8px+env(safe-area-inset-top))] pb-2 md:pt-2">
      {back ? (
        <Link href={back} aria-label="Quay lại" className="flex size-11 shrink-0 items-center justify-center rounded-full text-ink hover:bg-visor-50">
          <DesignIcon name="back" />
        </Link>
      ) : (
        <span className="w-2" />
      )}
      <div className="flex min-w-0 flex-1 flex-col gap-px">
        <h1 className="text-[17px] leading-[1.3] font-semibold wrap-anywhere">{title}</h1>
        {subtitle && <span className="text-xs font-medium text-muted">{subtitle}</span>}
      </div>
      {askHref && (
        <Link href={askHref} aria-label="Hỏi Piggy" className="flex size-11 shrink-0 items-center justify-center rounded-full hover:bg-pink-50">
          <Avatar size={34} />
        </Link>
      )}
    </header>
  );
}

/** Header khung chat: avatar Piggy + nhãn "Trợ lý AI" (US3.02, mọi tin AI gắn nhãn) */
export function ChatHeader({ back }: { back?: string }) {
  return (
    <header className="sticky top-0 z-20 flex shrink-0 items-center gap-2 border-b border-line bg-white px-3 pt-[calc(8px+env(safe-area-inset-top))] pb-2 md:pt-2">
      {back && (
        <Link href={back} aria-label="Quay lại" className="flex size-11 items-center justify-center">
          <DesignIcon name="back" />
        </Link>
      )}
      <Avatar size={40} />
      <div className="flex flex-col">
        <h1 className="text-[17px] font-semibold">Piggy</h1>
        <span className="flex items-center gap-1.5 text-xs font-medium text-muted">
          <span className="size-[7px] rounded-full bg-success-500" />
          Trợ lý AI
        </span>
      </div>
    </header>
  );
}

/** Banner (i) đầu khung chat về giới hạn của Piggy */
export function AiBanner({ onLearnMore }: { onLearnMore?: () => void }) {
  return (
    <div className="mx-4 mt-3 flex gap-2 rounded-field border border-line bg-white p-3 text-xs leading-[1.5] text-muted">
      <span aria-hidden className="flex size-5 shrink-0 items-center justify-center rounded-full border border-visor-700 text-[11px] font-bold text-visor-700">
        i
      </span>
      <span>
        Bạn đang trò chuyện với Piggy, trợ lý AI hỗ trợ lập kế hoạch tài chính. Piggy không đưa ra khuyến nghị mua, bán hoặc nắm giữ chứng khoán.{" "}
        {onLearnMore ? (
          <button type="button" onClick={onLearnMore} className="font-semibold text-pink-700 hover:underline">
            Tìm hiểu thêm
          </button>
        ) : (
          <Link href="/app/intro" className="font-semibold text-pink-700">
            Tìm hiểu thêm
          </Link>
        )}
      </span>
    </div>
  );
}

export function AiBubble({ children, avatar = true, className }: { children: React.ReactNode; avatar?: boolean; className?: string }) {
  return (
    <div className={cn("flex items-end gap-2", className)}>
      {avatar ? <Avatar size={28} /> : <span className="w-7" />}
      <div className="min-w-0 max-w-[85%] rounded-[18px_18px_18px_6px] bg-white px-3.5 py-3 text-[15px] leading-[1.45] wrap-anywhere">
        <span className="mb-1 block text-[11px] font-semibold text-visor-700">Trợ lý AI</span>
        {children}
      </div>
    </div>
  );
}

export function UserBubble({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={cn("ml-auto w-fit min-w-0 max-w-[80%] rounded-[18px_18px_6px_18px] bg-ink px-3.5 py-2.5 text-[15px] leading-[1.45] wrap-anywhere whitespace-pre-wrap text-white", className)}>{children}</div>;
}

/** Thanh CTA dính đáy (tùy chọn tắt sticky khi đặt cuối trang dài) */
export function BottomBar({ children, className, tone = "white", sticky = true }: { children: React.ReactNode; className?: string; tone?: "white" | "canvas"; sticky?: boolean }) {
  return (
    <div className={cn("z-10 flex shrink-0 flex-col gap-2 px-4 pt-3 pb-[max(12px,env(safe-area-inset-bottom))] md:pb-3",
      sticky && "sticky bottom-0",
      tone === "canvas" ? "bg-canvas" : "border-t border-line bg-white", className)}>
      {children}
    </div>
  );
}

/** Chân trang bắt buộc ở các màn có tiền di chuyển */
export function SimFooter() {
  return <div className="bg-canvas py-2 text-center text-[11px] font-semibold text-muted">Ví mô phỏng – không phải giao dịch thật</div>;
}

/** Nhãn pháp lý cố định của Túi Thần Tài */
export function TttLegal({ className }: { className?: string }) {
  return (
    <Notice tone="warn" className={cn("text-xs leading-[1.5]", className)}>
      {TTT_LEGAL} <strong className="font-semibold">{TTT_RISK}</strong>
    </Notice>
  );
}

/** Kết quả: mascot + tiêu đề + dòng phụ */
export function ResultHero({ expression = "happy", title, subtitle }: { expression?: Expression; title: string; subtitle?: string }) {
  return (
    <div className="flex flex-col items-center gap-2 text-center">
      <Mascot expression={expression} size={120} />
      <span className="text-xl font-semibold">{title}</span>
      {subtitle && <span className="text-[13px] text-muted">{subtitle}</span>}
    </div>
  );
}

/** Xác thực mô phỏng (BR-15: chuyển nội bộ ≤ 10 triệu dùng Mock PIN) */
export function PinSheet({ open, description, onConfirm, onCancel, pending }: { open: boolean; description: string; onConfirm: () => void; onCancel: () => void; pending?: boolean }) {
  return (
    <Sheet open={open} onClose={onCancel} label="Nhập mã PIN">
      <div className="flex items-center justify-between">
        <span className="text-lg font-semibold">Nhập mã PIN</span>
        <span className="rounded-full bg-gold-50 px-2.5 py-0.5 text-xs font-semibold text-gold-800">Xác thực mô phỏng</span>
      </div>
      <span className="text-[13px] leading-[1.5] text-muted">{description}</span>
      <div aria-hidden className="flex justify-center gap-3 py-2">
        {Array.from({ length: 6 }, (_, i) => (
          <span key={i} className="size-3.5 rounded-full border-2 border-visor-400" />
        ))}
      </div>
      <Button onClick={onConfirm} disabled={pending}>
        Dùng PIN mô phỏng 123456
      </Button>
      <Button variant="ghost" size="sm" onClick={onCancel}>
        Hủy
      </Button>
      <p className="m-0 text-xs leading-[1.5] text-muted">Mỗi lần xác nhận có mã chống trùng: lỡ bấm nhiều lần, tiền cũng chỉ bị trừ một lần.</p>
    </Sheet>
  );
}

/** Tiêu đề nhóm nhỏ IN HOA */
export function Eyebrow({ children, tone = "visor", className }: { children: React.ReactNode; tone?: "visor" | "pink" | "danger" | "muted"; className?: string }) {
  const t = { visor: "text-visor-700", pink: "text-pink-700", danger: "text-danger-700", muted: "text-muted" }[tone];
  return <span className={cn("text-xs font-bold tracking-wide uppercase", t, className)}>{children}</span>;
}
