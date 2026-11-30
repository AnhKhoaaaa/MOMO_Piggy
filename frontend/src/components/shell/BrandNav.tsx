"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { BRAND_PAGES } from "@/core/routes";
import { cn } from "@/lib/cn";

export function BrandNav() {
  const path = usePathname();
  return (
    <header className="sticky top-0 z-30 border-b border-line bg-white/90 backdrop-blur">
      <div className="flex items-center gap-4 overflow-x-auto px-4 py-2.5 md:px-8">
        <Link href="/" className="shrink-0 rounded-full bg-ink px-2.5 py-1 text-xs font-bold text-white">Piggy</Link>
        <nav aria-label="Brand guideline" className="flex gap-1">
          {BRAND_PAGES.map((p) => (
            <Link key={p.id} href={p.path} aria-current={path === p.path ? "page" : undefined}
              className={cn("shrink-0 rounded-full px-3 py-1.5 text-[13px] font-medium whitespace-nowrap", path === p.path ? "bg-pink-50 text-pink-700" : "text-muted hover:text-ink")}>
              <span className="mr-1 text-xs opacity-60">{p.code}</span>{p.title}
            </Link>
          ))}
        </nav>
        <Link href="/app" className="ml-auto shrink-0 rounded-full border border-line px-3 py-1.5 text-[13px] font-semibold">Luồng app →</Link>
      </div>
    </header>
  );
}
