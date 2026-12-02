import { Avatar, PiggyReaction, Screen } from "@/components/piggy";
import { Button } from "@/components/ui/Button";

export function IntroScreen() {
  return (
    <Screen className="bg-[linear-gradient(155deg,var(--color-pink-50),var(--color-canvas)_75%)]">
      <main className="my-auto flex flex-col gap-6 px-5 pt-[max(20px,env(safe-area-inset-top))] pb-[max(20px,env(safe-area-inset-bottom))] md:py-5">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <Avatar size={32} /> Piggy
        </div>
        <div className="flex flex-col items-center gap-4 px-2 text-center">
          <div className="relative grid w-full place-items-center rounded-[32px] bg-[radial-gradient(ellipse_at_50%_68%,var(--color-pink-200),transparent_64%),linear-gradient(155deg,white,var(--color-visor-50))] py-5 shadow-bubble">
            <span aria-hidden="true" className="absolute inset-y-3 left-1/2 w-42 max-w-full -translate-x-1/2 rounded-[50%] border border-white/85" />
            <span aria-hidden="true" className="absolute top-[27%] left-[18%] size-2 rotate-45 rounded-[2px] bg-pink-400" />
            <span aria-hidden="true" className="absolute right-[17%] bottom-[25%] size-2.5 rotate-45 rounded-[2px] bg-visor-400" />
            <PiggyReaction expression="default" size={132} />
          </div>
          <div className="piggy-hero-copy space-y-2">
            <h1 className="text-[28px] leading-tight font-semibold tracking-tight">Chào bạn, mình là Piggy</h1>
            <p className="text-sm leading-relaxed text-muted">
              Xem mỗi tháng bạn còn dư bao nhiêu, lên kế hoạch cho các mục tiêu và thử góp bằng ví mô phỏng.
            </p>
          </div>
        </div>
        <div className="piggy-hero-action space-y-2 rounded-hero border border-white bg-white p-4">
          <Button href="/app/consent">Bắt đầu lập kế hoạch</Button>
          <details className="piggy-disclosure group text-sm">
            <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 rounded-field py-3 font-semibold text-visor-700 [&::-webkit-details-marker]:hidden">
              <span aria-hidden="true" className="piggy-disclosure-chevron ml-0.5 size-2 shrink-0 -translate-y-0.5 rotate-45 border-r-2 border-b-2 border-current group-open:translate-y-0.5 group-open:rotate-[225deg]" />
              Cách Piggy hoạt động
            </summary>
            <div className="space-y-2 text-sm leading-relaxed text-muted">
              <p>Piggy ước tính mức góp từ thu chi, thời hạn và mức rủi ro bạn chọn.</p>
              <p>Mỗi lần góp trên ví mô phỏng cần bạn xác nhận. Piggy không khuyến nghị mua, bán hay nắm giữ chứng khoán cụ thể.</p>
            </div>
          </details>
        </div>
      </main>
    </Screen>
  );
}
