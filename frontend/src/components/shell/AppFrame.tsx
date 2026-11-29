"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { plannerMode } from "@/core/api/planner";
import { SCREENS } from "@/core/routes";
import { cn } from "@/lib/cn";
import { PlannerFlow, plannerNav } from "@/screens/planner/PlannerFlow";

/**
 * Khung responsive cho luồng app:
 * - Điện thoại: toàn màn hình.
 * - Tablet/desktop: cột app rộng 430px ở giữa (như một thiết bị) + (≥ lg) bảng điều hướng các màn bên trái để review.
 */
export function AppFrame({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const screens = plannerMode ? SCREENS.filter((screen) => plannerNav.has(screen.path)) : SCREENS;
  const groups = [...new Set(screens.map((s) => s.group))];
  return (
    <div className="min-h-dvh md:bg-[radial-gradient(circle_at_20%_10%,#FFE9F2_0,transparent_45%),radial-gradient(circle_at_85%_80%,#CFC8F7_0,transparent_40%)] md:py-6">
      <nav aria-label="Các màn trong luồng" className="fixed top-0 left-0 hidden h-dvh w-72 overflow-y-auto border-r border-line bg-white/80 px-4 py-5 backdrop-blur lg:block">
        <Link href="/" className="mb-4 flex items-center gap-2 text-sm font-bold">
          <span className="rounded-full bg-ink px-2 py-0.5 text-xs text-white">Piggy</span> Luồng KH · Must
        </Link>
        {groups.map((g) => (
          <div key={g} className="mb-4">
            <div className="mb-1 text-[11px] font-bold tracking-wide text-muted uppercase">{g === "Entry" ? "Điểm vào" : g}</div>
            <ul className="flex flex-col">
              {screens.filter((s) => s.group === g).map((s) => {
                const on = path === s.path;
                return (
                  <li key={s.id}>
                    <Link
                      href={s.path}
                      aria-current={on ? "page" : undefined}
                      className={cn("flex gap-2 rounded-lg px-2 py-1.5 text-[13px]", on ? "bg-ink text-white" : "hover:bg-visor-50")}
                    >
                      <span className={cn("w-7 shrink-0 tnum", on ? "text-visor-200" : "text-muted")}>{s.code}</span>
                      <span className="min-w-0">
                        {s.title}
                        <span className={cn("block text-[10px]", on ? "text-visor-200" : "text-muted")}>{s.story}</span>
                      </span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
        <Link href="/brand" className="mt-2 block text-[13px] font-semibold text-pink-700">→ Brand guideline</Link>
      </nav>
      <div className="relative mx-auto w-full max-w-(--app-w) overflow-clip bg-canvas md:min-h-[calc(100dvh-48px)] md:rounded-[36px] md:shadow-[0_30px_80px_rgb(27_21_60/0.18)] md:ring-8 md:ring-ink">
        {plannerMode ? <PlannerFlow path={path}>{children}</PlannerFlow> : children}
      </div>
    </div>
  );
}
