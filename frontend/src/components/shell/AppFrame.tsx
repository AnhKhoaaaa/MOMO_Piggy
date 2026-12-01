"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Avatar } from "@/components/piggy";
import { cn } from "@/lib/cn";

const FLOW_STEPS = [
  { step: 1, label: "1. Dữ liệu", href: "/app/data-source", matches: ["/app/data-source"] },
  { step: 2, label: "2. Dòng tiền", href: "/app/cash-flow", matches: ["/app/cash-flow", "/app/cash-flow/detail"] },
  { step: 3, label: "3. Kế hoạch AI", href: "/app/plan", matches: ["/app/plan", "/app/goal/chat"] },
  { step: 4, label: "4. Thực thi", href: "/app/debit", matches: ["/app/debit", "/app/debit/shortage"] },
] as const;

const WIDE_PATHS = new Set(["/app/plan", "/app/goal/chat", "/app/debit", "/app/debit/shortage"]);
const HIDE_STEPPER_PATHS = new Set(["/app/intro", "/app/consent"]);

/**
 * Khung responsive cho Piggy live flow:
 * - Bước 0–2: cột gọn max-w-[520px]
 * - Bước 3–4 (Workspace & Dashboard): mở rộng max-w-[1160px] trên desktop
 */
export function AppFrame({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const isWide = WIDE_PATHS.has(path);
  const showStepper = !HIDE_STEPPER_PATHS.has(path);
  const currentIdx = FLOW_STEPS.findIndex((item) => item.matches.some((m) => path === m));

  return (
    <div className="min-h-dvh md:bg-[radial-gradient(circle_at_20%_10%,#FFE9F2_0,transparent_45%),radial-gradient(circle_at_85%_80%,#CFC8F7_0,transparent_40%)] md:py-5 md:px-4">
      {showStepper && (
        <nav
          aria-label="Tiến trình lập kế hoạch Piggy"
          className={cn(
            "mx-auto mb-3 hidden items-center justify-between gap-2 rounded-2xl border border-line bg-white/90 px-4 py-2.5 shadow-xs backdrop-blur sm:flex",
            isWide ? "max-w-[1160px]" : "max-w-[520px]",
          )}
        >
          <Link href="/app" className="flex items-center gap-2 text-sm font-bold text-ink">
            <Avatar size={28} />
            <span>Piggy</span>
          </Link>
          <ol className="flex flex-wrap items-center gap-1.5">
            {FLOW_STEPS.map((item, idx) => {
              const active = idx === currentIdx;
              const completed = currentIdx > idx;
              return (
                <li key={item.step}>
                  <Link
                    href={item.href}
                    aria-current={active ? "step" : undefined}
                    className={cn(
                      "inline-flex items-center rounded-full px-3 py-1 text-xs font-semibold transition-colors",
                      active
                        ? "bg-ink text-white"
                        : completed
                          ? "bg-pink-50 text-pink-700 hover:bg-pink-100"
                          : "text-muted hover:bg-visor-50 hover:text-ink",
                    )}
                  >
                    {item.label}
                  </Link>
                </li>
              );
            })}
          </ol>
        </nav>
      )}
      <div
        className={cn(
          "relative mx-auto w-full overflow-clip bg-canvas md:rounded-[28px] md:shadow-[0_24px_64px_rgb(27_21_60/0.14)] md:[&>div]:min-h-[calc(100dvh-100px)]",
          isWide ? "max-w-[1160px] [--app-w:640px]" : "max-w-[520px] [--app-w:520px]",
        )}
      >
        {children}
      </div>
    </div>
  );
}
