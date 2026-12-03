"use client";

import { usePathname } from "next/navigation";

export function AppFrame({ children }: { children: React.ReactNode }) {
  const path = usePathname();

  return (
    <div className="mx-auto grid min-h-dvh content-center items-center justify-items-center md:bg-[radial-gradient(ellipse_at_12%_12%,var(--color-pink-50),transparent_55%),radial-gradient(ellipse_at_88%_85%,var(--color-visor-200),transparent_55%)] md:p-4 lg:px-8">
      <div
        id="piggy-app-frame"
        className="relative isolate flex h-dvh w-full min-w-0 flex-col overflow-clip bg-canvas md:h-[min(820px,calc(100dvh-2rem))] md:max-w-[430px] md:rounded-[38px] md:border-8 md:border-ink/90 md:shadow-[0_24px_64px_rgb(27_21_60/0.18)]"
      >
        <div data-piggy-background key={path} className="piggy-route-enter flex min-h-0 min-w-0 flex-1 flex-col [&>*]:min-h-0 [&>*]:flex-1">
          {children}
        </div>
      </div>
    </div>
  );
}
