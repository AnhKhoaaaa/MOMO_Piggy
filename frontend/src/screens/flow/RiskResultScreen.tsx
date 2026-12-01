"use client";
import { api } from "@/core/api";
import { useApi } from "@/core/useApi";
import { pct, signedPct } from "@/core/format";
import { cn } from "@/lib/cn";
import { Button } from "@/components/ui/Button";
import { Card, Loading } from "@/components/ui/primitives";
import { BottomBar, Mascot, Screen, ScreenBody, ScreenHeader } from "@/components/piggy";

/** 09 · Kết quả mức rủi ro (US5.04) */
export function RiskResultScreen() {
  const { data: r } = useApi(api.risk.profile);
  return (
    <Screen>
      <ScreenHeader title="Hồ sơ rủi ro của bạn nè!" subtitle="Khẩu vị rủi ro · kết quả" back="/app/risk/quiz" />
      {!r ? <Loading /> : (
        <ScreenBody>
          <div className="flex flex-col gap-1">
            <span className="text-[13px] text-muted">Mức áp dụng cho Giai đoạn 2 ({r.phase2Range})</span>
            <h2 className="text-[30px] font-semibold tracking-tight">Mức {r.level} · {r.levelName}</h2>
            <span className="text-[13px] font-medium text-muted">{r.description}</span>
          </div>
          <div className="grid grid-cols-5 gap-1.5" aria-label={`Mức ${r.level} trên thang 1 đến 5`}>
            {[1, 2, 3, 4, 5].map((l) => (
              <span key={l} className={cn("flex h-10 items-center justify-center rounded-[10px] text-sm",
                l === r.level ? "bg-ink font-bold text-white" : l === r.currentLevel ? "border-2 border-dashed border-visor-400 bg-white font-bold text-visor-700" : "bg-white font-semibold text-muted")}>
                {l}
              </span>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-2.5">
            <Card className="flex flex-col gap-1"><span className="text-xs text-muted">Lợi suất tham chiếu</span><span className="text-xl font-semibold">{pct(r.referenceReturn, 2)}/năm</span></Card>
            <Card className="flex flex-col gap-1"><span className="text-xs text-muted">Giảm xấu nhất 12 tháng</span><span className="text-xl font-semibold text-danger-700">{signedPct(r.worstDrawdown12m)}</span></Card>
          </div>
          <p className="text-sm leading-[1.5]">100 triệu có thể tạm giảm còn {String(Math.round((1 + r.worstDrawdown12m) * 1000) / 10).replace(".", ",")} triệu trong một năm xấu.</p>
          <div className="flex gap-3 rounded-card border-2 border-dashed border-visor-400 bg-white p-4">
            <Mascot expression="thinking" size={52} />
            <span className="flex flex-col gap-1.5">
              <span className="text-sm leading-[1.3] font-semibold">Mức cho Giai đoạn 2: Mức {r.level} · {r.levelName}<br />Mức hiện hành: {r.currentLevel} – {r.unlockText}</span>
              <span className="text-[13px] leading-[1.5] text-muted">Quỹ khẩn cấp chưa đủ nên mức hiện hành tạm giữ tối đa {r.currentLevel} · Thận trọng.</span>
            </span>
          </div>
          <span className="text-xs leading-[1.45] text-muted">
            Bạn được {r.score} điểm ({r.scoreBreakdown.join(" + ")}) → Mức {r.level}. Trần theo kỳ hạn {r.termMonthsForCap} tháng: Mức {r.termCapLevel}.
          </span>
          <p className="text-xs leading-[1.5] text-muted">Giả định, chưa trừ phí giao dịch và thuế 0,1%, không cam kết lợi nhuận. Piggy không nêu mã quỹ.</p>
        </ScreenBody>
      )}
      <BottomBar>
        <Button href="/app/plan">Xem kế hoạch 3 giai đoạn</Button>
      </BottomBar>
    </Screen>
  );
}
