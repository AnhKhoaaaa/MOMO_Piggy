"use client";
import { useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/core/api";
import { useApi } from "@/core/useApi";
import type { RiskQuestion } from "@/core/types";
import { cn } from "@/lib/cn";
import { Button } from "@/components/ui/Button";
import { Loading, RadioDot } from "@/components/ui/primitives";
import { BottomBar, Screen, ScreenBody, ScreenHeader } from "@/components/piggy";

/** Lưu đáp án tạm giữa màn quiz và màn tính toán (thay bằng state manager của dự án nếu có). */
export const riskAnswersStore = { answers: [2, 2, 1] as number[] };

/** 08 · 3 câu hỏi khẩu vị rủi ro (US5.01) — mỗi câu 1 màn, không chọn sẵn, "Tiếp" khóa tới khi chọn. */
export function RiskQuizScreen() {
  const router = useRouter();
  const { data: qs } = useApi(api.risk.questions);
  return <RiskQuiz questions={qs} onFinish={(answers) => {
    riskAnswersStore.answers = answers;
    router.push("/app/risk/calculating");
  }} />;
}

export function RiskQuiz({ questions: qs, onFinish, pending, skipAction, children }: {
  questions: RiskQuestion[] | undefined;
  onFinish: (answers: number[]) => void;
  pending?: boolean;
  skipAction?: ReactNode;
  children?: ReactNode;
}) {
  const [q, setQ] = useState(0);
  const [ans, setAns] = useState<(number | null)[]>([null, null, null]);

  const cur = ans[q];
  const finish = () => {
    if (ans.every((answer) => answer !== null)) onFinish(ans);
  };

  return (
    <Screen>
      <ScreenHeader title="Khẩu vị rủi ro" subtitle={`Câu ${q + 1}/3 · khoảng 25 giây`} back="/app/emergency/fund" />
      {!qs ? <Loading /> : (
        <ScreenBody className="gap-4">
          <div className="flex gap-1.5" aria-hidden>
            {qs.map((_, i) => <span key={i} className={cn("h-[5px] flex-1 rounded-full", i <= q ? "bg-ink" : "bg-visor-200")} />)}
          </div>
          <h2 className="text-[19px] leading-[1.35] font-semibold">{qs[q].text}</h2>
          {qs[q].visual === "drawdown_100_85" && (
            <div aria-hidden className="flex items-end justify-center gap-2.5">
              <span className="flex flex-col items-center gap-1 text-xs text-muted"><span className="h-11 w-14 rounded-lg bg-visor-200" />100 tr</span>
              <span className="flex flex-col items-center gap-1 text-xs text-muted"><span className="h-[37px] w-14 rounded-lg bg-pink-400" />85 tr</span>
              <span className="mb-5 text-sm font-semibold text-danger-700">−15%</span>
            </div>
          )}
          <div role="radiogroup" aria-label={qs[q].text} className="flex flex-col gap-2">
            {qs[q].options.map((o, i) => (
              <button key={o} type="button" role="radio" aria-checked={cur === i} disabled={pending} onClick={() => setAns(ans.map((a, k) => (k === q ? i : a)))}
                className={cn("flex items-start gap-3 rounded-2xl bg-white p-3.5 text-left text-sm leading-[1.45]", cur === i ? "border-2 border-ink" : "border border-line")}>
                <RadioDot on={cur === i} />
                <span>{o}</span>
              </button>
            ))}
          </div>
          {q === 2 && children}
        </ScreenBody>
      )}
      <BottomBar>
        <span className="text-center text-xs text-muted">Không có đáp án đúng sai, chọn điều gần bạn nhất.</span>
        {q < 2 ? (
          <Button disabled={cur === null} onClick={() => setQ(q + 1)}>Tiếp</Button>
        ) : (
          <Button disabled={cur === null || pending} onClick={finish}>{pending ? "Đang đánh giá…" : "Xem kết quả"}</Button>
        )}
        {q > 0 && <Button variant="ghost" size="sm" disabled={pending} onClick={() => setQ(q - 1)}>Quay lại</Button>}
        {skipAction}
      </BottomBar>
    </Screen>
  );
}
