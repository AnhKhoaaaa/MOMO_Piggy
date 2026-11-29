import Link from "next/link";
import { BRAND_PAGES, SCREENS } from "@/core/routes";
import { MASCOT_SRC } from "@/components/piggy/assets";

/** Trang mục lục: 6 trang brand + 22 màn luồng KH Must (tổng 28 màn trên canvas). */
export default function Index() {
  const groups = [...new Set(SCREENS.map((s) => s.group))];
  return (
    <main className="mx-auto flex max-w-6xl flex-col gap-10 px-5 py-10 md:px-10 md:py-16">
      <header className="flex flex-col items-start gap-4 md:flex-row md:items-center">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={MASCOT_SRC.default} alt="" className="size-24" />
        <div className="flex flex-col gap-1">
          <h1 className="text-3xl font-semibold tracking-tight md:text-4xl">Piggy — giao diện bàn giao</h1>
          <p className="text-muted">Brand guideline và luồng khách hàng Must Have. Dữ liệu đang ở chế độ <strong>{process.env.NEXT_PUBLIC_API_MODE === "live" ? "live (FastAPI)" : "mock"}</strong>.</p>
        </div>
      </header>

      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">Brand guideline</h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {BRAND_PAGES.map((p) => (
            <Link key={p.id} href={p.path} className="flex items-center gap-3 rounded-card bg-white p-4 hover:ring-2 hover:ring-pink-200">
              <span className="text-sm font-semibold text-pink-700">{p.code}</span>
              <span className="font-medium">{p.title}</span>
            </Link>
          ))}
        </div>
      </section>

      <section className="flex flex-col gap-5">
        <h2 className="text-lg font-semibold">Luồng KH · Must</h2>
        {groups.map((g) => (
          <div key={g} className="flex flex-col gap-2">
            <span className="text-xs font-bold tracking-wide text-muted uppercase">{g === "Entry" ? "Điểm vào" : g}</span>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {SCREENS.filter((s) => s.group === g).map((s) => (
                <Link key={s.id} href={s.path} className="flex flex-col gap-1 rounded-card bg-white p-4 hover:ring-2 hover:ring-visor-200">
                  <span className="flex items-baseline gap-2"><span className="text-sm font-semibold text-visor-700">{s.code}</span><span className="font-medium">{s.title}</span></span>
                  <span className="text-xs text-muted">{s.story} · {s.path}</span>
                </Link>
              ))}
            </div>
          </div>
        ))}
      </section>
    </main>
  );
}
