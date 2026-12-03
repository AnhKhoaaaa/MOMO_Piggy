"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Avatar } from "@/components/piggy";
import { cn } from "@/lib/cn";

const SECTIONS = [
  { label: "Nguồn thu chi", href: "/app/data-source", routes: ["/app/consent", "/app/data-source"] },
  { label: "Dòng tiền", href: "/app/cash-flow", routes: ["/app/cash-flow", "/app/emergency"] },
  { label: "Kế hoạch", href: "/app/plan", routes: ["/app/plan", "/app/goal", "/app/risk", "/app/qa"] },
  { label: "Khoản chi gấp", href: "/app/expense", routes: ["/app/expense"] },
  { label: "Góp tiền", href: "/app/debit", routes: ["/app/debit"] },
] as const;

export function AppFrame({ children }: { children: React.ReactNode }) {
  const path = usePathname();

  return (
    <div className="mx-auto grid min-h-dvh content-center items-center justify-items-center md:gap-4 md:bg-visor-50 md:p-4 lg:justify-center lg:grid-cols-[minmax(0,13rem)_minmax(0,42rem)] lg:gap-6 lg:px-8">
      <nav
        data-piggy-background
        aria-label="Điều hướng Piggy"
        className="hidden w-full max-w-[672px] rounded-card border border-line bg-white p-2 md:block lg:self-start lg:p-3"
      >
        <Link href="/app" className="mb-1 hidden min-h-11 items-center gap-2 rounded-btn px-2 text-sm font-semibold lg:flex">
          <Avatar size={28} />
          Piggy
        </Link>
        <ul className="grid grid-cols-5 gap-1 lg:grid-cols-1">
          {SECTIONS.map((step) => {
            const active = step.routes.some((route) => path === route || path.startsWith(`${route}/`));
            return (
              <li key={step.href} className="min-w-0">
                <Link
                  href={step.href}
                  aria-current={active ? "location" : undefined}
                  className={cn(
                    "piggy-press flex min-h-11 items-center justify-center rounded-field px-2 py-2 text-center text-xs font-semibold lg:justify-start lg:px-3 lg:text-left lg:text-sm",
                    active ? "bg-ink text-white" : "text-ink hover:bg-visor-50",
                  )}
                >
                  {step.label}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
      <div
        id="piggy-app-frame"
        className="relative isolate flex h-dvh w-full min-w-0 flex-col overflow-clip bg-canvas md:h-[min(920px,calc(100dvh-6.5rem))] md:max-w-[672px] md:rounded-card md:border md:border-line lg:h-[min(920px,calc(100dvh-2rem))]"
      >
        <div data-piggy-background key={path} className="piggy-route-enter flex min-h-0 min-w-0 flex-1 flex-col [&>*]:min-h-0 [&>*]:flex-1">
          {children}
        </div>
      </div>
    </div>
  );
}
