import { useState } from "react";
import { useRouter } from "next/navigation";
import { NStackBar } from "@/components/charts";
import { Button } from "@/components/ui/Button";
import { Card, Notice } from "@/components/ui/primitives";
import { ApiError } from "@/core/api/client";
import { plannerApi, type EmergencyFundAssessment, type SuitabilityInput } from "@/core/api/planner";
import { dec, vnd } from "@/core/format";
import { riskQuestions } from "@/core/risk-questions";
import type { EmergencyFactors } from "@/core/types";
import { useApi } from "@/core/useApi";
import { EmergencyFactorFields } from "../flow/EmergencyFundScreen";
import { RiskQuiz } from "../flow/RiskQuizScreen";
import {
  ErrorNotice, MissingCashflow, NumberField, PlannerScreen, readInteger, RequestStatus,
  type SessionProps, usePlannerAction, Values,
} from "./shared";

const incomeOptions = ["dual", "single", "variable"] as const;
const obligationOptions = ["low", "medium", "high"] as const;
const segmentKeys = {
  base_floor: "base",
  income_structure: "income",
  job_search_buffer: "job",
  obligations: "obligation",
} as const;

export function LiveEmergencyFundScreen({ sessionId }: SessionProps) {
  const api = plannerApi(sessionId);
  const cash = useApi(api.cashflow, [sessionId]);
  const [essential, setEssential] = useState<string>();
  const [factors, setFactors] = useState<EmergencyFactors>({
    incomeStructure: 1, jobSearch: 1, obligations: 1,
  });
  const [assessment, setAssessment] = useState<{ essential: number; result: EmergencyFundAssessment }>();
  const amount = essential ?? (cash.data?.expenseFixedVnd ? String(cash.data.expenseFixedVnd) : "");
  const save = usePlannerAction(async () => {
    if (!cash.data) throw new Error("Hãy phân tích thu chi trước.");
    const essentialMonthlyVnd = readInteger(amount, "Chi tiêu thiết yếu", 1);
    const result = await api.assessEmergencyFund({
      essentialMonthlyVnd,
      currentLiquidVnd: cash.data.emergencyFund.currentVnd,
      incomeStructure: incomeOptions[factors.incomeStructure],
      jobSearchBuffer: factors.jobSearch,
      obligations: obligationOptions[factors.obligations],
    });
    return { essential: essentialMonthlyVnd, result };
  });
  const missing = cash.error instanceof ApiError && [404, 409].includes(cash.error.status);
  const result = assessment?.result;

  return (
    <PlannerScreen title="Quỹ khẩn cấp của bạn" back="/app/cash-flow">
      {missing ? <MissingCashflow /> : <RequestStatus loading={cash.loading} error={cash.error} retry={cash.reload} />}
      {cash.data && !cash.error && <>
        <Card tone="pink">
          <h2 className="font-semibold">Quỹ khẩn cấp ghi nhận</h2>
          <Values rows={[
            ["Đang có", vnd(result?.currentLiquidVnd ?? cash.data.emergencyFund.currentVnd)],
            ["Mục tiêu trong phiên", vnd(result?.targetVnd ?? cash.data.emergencyFund.targetVnd)],
          ]} />
        </Card>
        <form onSubmit={async (event) => {
          event.preventDefault();
          const next = await save.submit();
          if (next) setAssessment(next);
        }}>
          <fieldset disabled={save.pending} className="flex flex-col gap-3">
            <NumberField label="Chi tiêu thiết yếu (VND/tháng)" value={amount} onChange={setEssential} />
            <p className="text-xs text-muted">Kiểm tra tiền nhà, ăn uống cơ bản, đi lại và các khoản phải trả mỗi tháng.</p>
            <EmergencyFactorFields f={factors}
              set={(patch) => setFactors((current) => ({ ...current, ...patch }))}
              suggestedIncomeStructure={cash.data.volatilityFlag ? 2 : null} />
            <ErrorNotice error={save.error} />
            <Button type="submit" disabled={save.pending}>{save.pending ? "Đang tính…" : "Tính và lưu mục tiêu quỹ"}</Button>
          </fieldset>
        </form>
        {assessment && result && <Card className="flex flex-col gap-3" aria-live="polite">
          <h2 className="font-semibold">Hệ số {dec(result.targetMultiplier)} tháng · {result.riskTierLabel}</h2>
          <NStackBar n={result.targetMultiplier} segments={result.segments.map((segment) => ({
            ...segment, key: segmentKeys[segment.key],
          }))} />
          <Values rows={[
            ["Chi thiết yếu × Hệ số N", `${vnd(assessment.essential)} × ${dec(result.targetMultiplier)}`],
            ["Mục tiêu quỹ đã lưu", vnd(result.targetVnd)],
            ["Còn thiếu", vnd(result.gapVnd)],
            ...result.segments.map(({ label, months }): [string, string] => [label, `${dec(months)} tháng`]),
          ]} />
          <p className="text-sm">{result.kpiMessage}</p>
          {result.cashDragMessage && <Notice>{result.cashDragMessage}</Notice>}
        </Card>}
        <Button href="/app/risk/quiz" variant="secondary">Đánh giá khẩu vị rủi ro</Button>
      </>}
    </PlannerScreen>
  );
}

export function LiveRiskQuiz({ sessionId }: SessionProps) {
  const api = plannerApi(sessionId);
  const router = useRouter();
  const state = useApi(api.state, [sessionId]);
  const [horizon, setHorizon] = useState<string>();
  const goals = state.data?.activePlan?.goals;
  const months = horizon ?? (goals?.length ? String(Math.min(...goals.map((goal) => goal.horizonMonths))) : "");
  const assess = usePlannerAction((answers: number[]) => api.assessSuitability({
    q1LossReaction: (answers[0] + 1) as SuitabilityInput["q1LossReaction"],
    q2ReturnVolatility: (answers[1] + 1) as SuitabilityInput["q2ReturnVolatility"],
    q3Experience: (answers[2] + 1) as SuitabilityInput["q3Experience"],
    horizonMonths: readInteger(months, "Kỳ hạn mục tiêu", 1),
  }));

  return <RiskQuiz questions={riskQuestions} pending={assess.pending} onFinish={async (answers) => {
    if (await assess.submit(answers)) router.push("/app/risk/result");
  }}>
    <NumberField label="Kỳ hạn mục tiêu (tháng)" value={months} onChange={setHorizon} />
    <ErrorNotice error={assess.error} />
  </RiskQuiz>;
}

const vetoLabels: Record<string, string> = {
  ABSOLUTE_LOSS_AVERSION: "Ưu tiên bảo toàn vốn gốc",
  FIRST_TIME_INVESTOR_CAP: "Giới hạn cho người mới đầu tư",
};

export function LiveRiskResult({ sessionId }: SessionProps) {
  const profile = useApi(plannerApi(sessionId).suitability, [sessionId]);
  const result = profile.data;
  return (
    <PlannerScreen title="Kết quả khẩu vị rủi ro" back="/app/risk/quiz">
      <RequestStatus loading={profile.loading} error={profile.error} retry={profile.reload} />
      {result === null && <Notice tone="info">Bạn chưa có kết quả đánh giá cho phiên này.</Notice>}
      {result && !profile.error && <>
        <Card tone="pink">
          <h2 className="text-2xl font-semibold">Mức {result.finalRiskLevel} · {result.label}</h2>
          <p className="mt-1 text-sm">{result.drawdownBandHint}</p>
          <div className="mt-3 grid grid-cols-5 gap-1.5" aria-label="Các mức rủi ro được chọn">
            {[1, 2, 3, 4, 5].map((level) => (
              <span key={level} className={`rounded-lg py-2 text-center text-sm ${level === result.finalRiskLevel
                ? "bg-ink font-bold text-white" : result.allowedManualLevels.includes(level) ? "bg-white" : "text-muted"}`}>
                {level}
              </span>
            ))}
          </div>
        </Card>
        <Card>
          <Values rows={[
            ["Điểm đánh giá", `${result.score}/12`],
            ["Mức theo khẩu vị", result.willingnessLevel],
            ["Trần theo kỳ hạn", result.capacityCap ?? "—"],
            ["Ngày đánh giá", result.assessedOn],
          ]} />
          {result.vetoReasons.length > 0 && <p className="text-sm">{result.vetoReasons.map((reason) => vetoLabels[reason] ?? reason).join(" · ")}</p>}
        </Card>
        <Button href="/app/goal/form">Đặt mục tiêu</Button>
        <Button href="/app/plan" variant="secondary">Về kế hoạch</Button>
      </>}
      <Button href="/app/risk/quiz" variant={result ? "ghost" : "primary"}>Làm bộ câu hỏi</Button>
    </PlannerScreen>
  );
}
