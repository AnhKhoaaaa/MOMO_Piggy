"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Avatar } from "@/components/piggy";
import { cn } from "@/lib/cn";

const FLOW_STEPS = [
  { label: "Dữ liệu", description: "Chọn nguồn thu chi", href: "/app/data-source", routes: ["/app/consent", "/app/data-source"] },
  { label: "Dòng tiền", description: "Xem tiền dư và quỹ khẩn cấp", href: "/app/cash-flow", routes: ["/app/cash-flow", "/app/emergency"] },
  { label: "Kế hoạch", description: "Đặt mục tiêu và thử mức góp", href: "/app/plan", routes: ["/app/plan", "/app/goal", "/app/risk", "/app/qa"] },
  { label: "Góp tiền", description: "Thử góp và theo dõi tiến độ", href: "/app/debit", routes: ["/app/debit"] },
] as const;

export function AppFrame({ children }: { children: React.ReactNode }) {
  const path = usePathname();

  return (
    <div className="mx-auto grid min-h-dvh content-center items-center justify-items-center md:gap-4 md:bg-[radial-gradient(ellipse_at_12%_12%,var(--color-pink-50),transparent_55%),radial-gradient(ellipse_at_88%_85%,var(--color-visor-200),transparent_55%)] md:p-4 lg:grid-cols-[minmax(0,1fr)_430px_minmax(0,1fr)] lg:gap-7 lg:px-8">
      <nav
        data-piggy-background
        aria-label="Luồng demo Piggy"
        className="hidden w-full max-w-[704px] rounded-hero border border-white bg-white/75 p-2 md:block lg:max-w-64 lg:justify-self-end lg:p-3"
      >
        <Link href="/app" className="mb-1 hidden min-h-11 items-center gap-2 rounded-btn px-2 text-sm font-semibold lg:flex">
          <Avatar size={28} />
          Luồng demo Piggy
        </Link>
        <ol className="grid grid-cols-4 gap-1 lg:grid-cols-1">
          {FLOW_STEPS.map((step, index) => {
            const active = step.routes.some((route) => path === route || path.startsWith(`${route}/`));
            return (
              <li key={step.href} className="min-w-0">
                <Link
                  href={step.href}
                  aria-current={active ? "step" : undefined}
                  className={cn(
                    "piggy-press flex min-h-11 items-center gap-2 rounded-card p-2 text-xs lg:gap-3 lg:p-3",
                    active ? "bg-ink text-white" : "text-ink hover:bg-visor-50",
                  )}
                >
                  <span aria-hidden className={cn("grid size-6 shrink-0 place-items-center rounded-full font-semibold lg:size-8", active ? "bg-white/15" : "bg-pink-50 text-pink-700")}>
                    {index + 1}
                  </span>
                  <span className="min-w-0">
                    <strong className="block text-sm">{step.label}</strong>
                    <span className={cn("hidden lg:block", active ? "text-visor-200" : "text-muted")}>{step.description}</span>
                  </span>
                </Link>
              </li>
            );
          })}
        </ol>
      </nav>
      <div
        id="piggy-app-frame"
        className="relative isolate flex h-dvh w-full min-w-0 flex-col overflow-clip bg-canvas md:h-[min(820px,calc(100dvh-7rem))] md:max-w-[430px] md:rounded-[38px] md:border-8 md:border-ink/90 md:shadow-[0_24px_64px_rgb(27_21_60/0.18)] lg:h-[min(820px,calc(100dvh-2rem))]"
      >
        <div data-piggy-background key={path} className="piggy-route-enter flex min-h-0 min-w-0 flex-1 flex-col [&>*]:min-h-0 [&>*]:flex-1">
          {children}
        </div>
      </div>
    </div>
  );
}
