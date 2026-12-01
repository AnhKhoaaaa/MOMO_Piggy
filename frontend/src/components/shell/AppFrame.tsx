"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Avatar } from "@/components/piggy";
import { cn } from "@/lib/cn";

const FLOW_STEPS = [
  { step: 1, label: "1. Dữ liệu", href: "/app/data-source", matches: ["/app/data-source"] },
  { step: 2, label: "2. Dòng tiền", href: "/app/cash-flow", matches: ["/app/cash-flow", "/app/cash-flow/detail"] },
  { step: 3, label: "3. Kế hoạch", href: "/app/plan", matches: ["/app/plan", "/app/goal/chat"] },
  { step: 4, label: "4. Thực thi", href: "/app/debit", matches: ["/app/debit", "/app/debit/shortage"] },
] as const;

const HIDE_STEPPER_PATHS = new Set(["/app/intro", "/app/consent"]);

/**
 * Khung giả lập điện thoại thống nhất cho toàn bộ Piggy (MoMo Mini App simulator):
 * - Cố định bề rộng ~430px căn giữa trên desktop kèm viền thiết bị.
 */
export function AppFrame({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const showStepper = !HIDE_STEPPER_PATHS.has(path);
  const currentIdx = FLOW_STEPS.findIndex((item) => item.matches.some((m) => path === m));

  return (
    <div className="min-h-dvh md:bg-[radial-gradient(circle_at_20%_10%,#FFE9F2_0,transparent_45%),radial-gradient(circle_at_85%_80%,#CFC8F7_0,transparent_40%)] md:py-5 md:px-4">
      <div className="mx-auto w-full max-w-[430px] [--app-w:430px]">
        <div className="relative flex min-h-dvh w-full flex-col overflow-clip bg-canvas md:min-h-[820px] md:rounded-[38px] md:border-[8px] md:border-ink/90 md:shadow-[0_28px_72px_rgb(27_21_60/0.22)]">
          {showStepper && (
            <nav
              aria-label="Tiến trình lập kế hoạch Piggy"
              className="z-30 flex shrink-0 items-center justify-between gap-1 border-b border-line bg-white/95 px-2.5 py-2 backdrop-blur"
            >
              <Link href="/app" aria-label="Piggy" className="flex shrink-0 items-center gap-1.5 text-xs font-bold text-ink">
                <Avatar size={24} />
              </Link>
              <ol className="flex min-w-0 flex-1 items-center justify-end gap-1">
                {FLOW_STEPS.map((item, idx) => {
                  const active = idx === currentIdx;
                  const completed = currentIdx > idx;
                  return (
                    <li key={item.step} className="shrink-0">
                      <Link
                        href={item.href}
                        aria-current={active ? "step" : undefined}
                        className={cn(
                          "inline-flex items-center rounded-full px-2 py-1 text-[11px] font-semibold whitespace-nowrap transition-colors",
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
          <div className="flex min-h-0 flex-1 flex-col [&>div]:min-h-0 [&>div]:flex-1">
            {children}
          </div>
        </div>
      </div>
    </div>
  );
}
