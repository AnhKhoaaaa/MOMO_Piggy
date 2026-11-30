import { useState } from "react";
import { useRouter } from "next/navigation";
import { NStackBar } from "@/components/charts";
import { BottomBar, Mascot } from "@/components/piggy";
import { Button } from "@/components/ui/Button";
import { Card, Checkbox, KV, Notice, PillTabs, ProgressBar, Tag } from "@/components/ui/primitives";
import { ApiError } from "@/core/api/client";
import { plannerApi, type EmergencyFundAssessment, type SuitabilityInput } from "@/core/api/planner";
import { dec, vnd } from "@/core/format";
import { riskQuestions } from "@/core/risk-questions";
import type { EmergencyFactors } from "@/core/types";
import { useApi } from "@/core/useApi";
import { useQueryParam } from "@/lib/useQueryParam";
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

export function LiveEssentialsScreen({ sessionId }: SessionProps) {
  const cash = useApi(plannerApi(sessionId).cashflow, [sessionId]);
  const [tab, setTab] = useState("expenses");
  const [input, setInput] = useState<string>();
  const [confirmed, setConfirmed] = useState(false);
  const data = cash.data;
  const amount = input ?? (data ? String(data.expenseFixedVnd) : "");
  const valid = /^\d+$/.test(amount) && Number.isSafeInteger(Number(amount)) && Number(amount) > 0;
  const missing = cash.error instanceof ApiError && [404, 409].includes(cash.error.status);
  return <PlannerScreen title="Tính quỹ khẩn cấp" subtitle="Bước 1/2 · Rà lại thu chi và tiền sẵn có" back="/app/cash-flow"
    footer={data && !cash.error && <BottomBar tone="canvas">
      <Button disabled={cash.loading || !confirmed || !valid}
        href={`/app/emergency/fund?essential=${encodeURIComponent(amount)}`}>Xác nhận số liệu</Button>
    </BottomBar>}>
    {missing ? <MissingCashflow /> : <RequestStatus loading={cash.loading} error={cash.error} retry={cash.reload} />}
    {data && !cash.error && <>
      <PillTabs label="Số liệu quỹ khẩn cấp" value={tab} onChange={setTab}
        tabs={[{ value: "expenses", label: "Chi thiết yếu" }, { value: "liquid", label: "Tài sản thanh khoản" }]} />
      <Card tone="dark" className="grid grid-cols-2 gap-3 text-xs">
        <div><p className="text-visor-200">Chi thiết yếu (E)</p><p className="mt-1 text-sm font-semibold">{valid ? vnd(Number(amount)) : "—"}</p></div>
        <div><p className="text-visor-200">Mục tiêu quỹ đang lưu</p><p className="mt-1 text-sm font-semibold">{vnd(data.emergencyFund.targetVnd)}</p></div>
      </Card>
      {tab === "expenses" ? <Card className="flex flex-col gap-3">
        <h2 className="text-sm font-semibold text-visor-700">Chi thiết yếu</h2>
        <KV label="Chi cố định từ dòng tiền" value={vnd(data.expenseFixedVnd)} />
        <p className="text-xs text-muted">Rà lại tiền nhà, ăn uống cơ bản, đi lại và các khoản đến hạn trước khi chọn mức chi thiết yếu.</p>
        <NumberField label="Chi tiêu thiết yếu (VND/tháng)" value={amount} onChange={(value) => {
          setInput(value); setConfirmed(false);
        }} />
      </Card> : <Card>
        <h2 className="text-sm font-semibold text-visor-700">Tài sản thanh khoản</h2>
        <KV label="Phần đã dành riêng cho quỹ" value={vnd(data.emergencyFund.currentVnd)} last />
        <p className="text-xs text-muted">Số tiền được ghi nhận cho quỹ trên ví mô phỏng.</p>
      </Card>}
      <Checkbox checked={confirmed} onChange={setConfirmed} className="text-sm">Tôi đã kiểm tra lại chi thiết yếu và số quỹ đang có.</Checkbox>
    </>}
  </PlannerScreen>;
}

export function LiveEmergencyFundScreen({ sessionId }: SessionProps) {
  const api = plannerApi(sessionId);
  const cash = useApi(api.cashflow, [sessionId]);
  const confirmedEssential = useQueryParam("essential");
  const [essential, setEssential] = useState<string>();
  const [factors, setFactors] = useState<EmergencyFactors>({
    incomeStructure: 1, jobSearch: 1, obligations: 1,
  });
  const [assessment, setAssessment] = useState<{ essential: number; result: EmergencyFundAssessment }>();
  const amount = essential ?? confirmedEssential ?? (cash.data?.expenseFixedVnd ? String(cash.data.expenseFixedVnd) : "");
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
    <PlannerScreen title="Quỹ khẩn cấp của bạn" subtitle="Bước 2/2 · Hệ số N · Mức dự phòng" back="/app/emergency/essentials"
      footer={cash.data && !cash.error && <BottomBar tone="canvas" className="pb-[max(30px,env(safe-area-inset-bottom))]">
        {result ? <Button href="/app/risk/quiz">Tiếp tục</Button>
          : <Button form="planner-emergency-fund" type="submit" disabled={save.pending}>{save.pending ? "Đang tính…" : "Tính và lưu mục tiêu quỹ"}</Button>}
      </BottomBar>}>
      {missing ? <MissingCashflow /> : <RequestStatus loading={cash.loading} error={cash.error} retry={cash.reload} />}
      {cash.data && !cash.error && <>
        <Card tone="dark" className="space-y-2 rounded-hero">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xs text-visor-200">Quỹ khẩn cấp mục tiêu</h2>
            {result && <Tag tone="white">N = {dec(result.targetMultiplier)}</Tag>}
          </div>
          <p className="text-[30px] font-semibold tnum wrap-anywhere">{vnd(result?.targetVnd ?? cash.data.emergencyFund.targetVnd)}</p>
          {assessment && result && <p className="text-xs text-visor-200">{vnd(assessment.essential)} × {dec(result.targetMultiplier)} tháng</p>}
          <p className="text-xs text-visor-200">Đang có {vnd(result?.currentLiquidVnd ?? cash.data.emergencyFund.currentVnd)}</p>
          <ProgressBar value={(result?.currentLiquidVnd ?? cash.data.emergencyFund.currentVnd) / Math.max(1, result?.targetVnd ?? cash.data.emergencyFund.targetVnd)} tone="pink" />
        </Card>
        <form id="planner-emergency-fund" onSubmit={async (event) => {
          event.preventDefault();
          const next = await save.submit();
          if (next) setAssessment(next);
        }}>
          <fieldset disabled={save.pending} className="flex flex-col gap-3">
            <Card><NumberField label="Chi tiêu thiết yếu (VND/tháng)" value={amount} onChange={(value) => {
              setEssential(value); setAssessment(undefined);
            }} /></Card>
            <p className="text-xs text-muted">Kiểm tra tiền nhà, ăn uống cơ bản, đi lại và các khoản phải trả mỗi tháng.</p>
            <EmergencyFactorFields f={factors}
              set={(patch) => { setFactors((current) => ({ ...current, ...patch })); setAssessment(undefined); }}
              suggestedIncomeStructure={cash.data.volatilityFlag ? 2 : null} />
            <ErrorNotice error={save.error} />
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
        {!result && <Button href="/app/risk/quiz" variant="secondary">Đánh giá khẩu vị rủi ro</Button>}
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

  return <RiskQuiz questions={riskQuestions} pending={assess.pending}
    skipAction={<Button href="/app/goal/chat" variant="ghost" size="sm" disabled={assess.pending}>Bỏ qua khảo sát</Button>}
    onFinish={async (answers) => {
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
    <PlannerScreen title="Hồ sơ rủi ro của bạn" subtitle="Khẩu vị rủi ro" back="/app/risk/quiz"
      footer={result && !profile.error && <BottomBar tone="canvas" className="pb-[max(30px,env(safe-area-inset-bottom))]">
        <Button href="/app/plan">Xem kế hoạch 3 giai đoạn</Button>
      </BottomBar>}>
      <RequestStatus loading={profile.loading} error={profile.error} retry={profile.reload} />
      {result === null && <Notice tone="info">Bạn chưa có kết quả đánh giá cho phiên này.</Notice>}
      {result && !profile.error && <>
        <div>
          <h2 className="text-[30px] leading-tight font-semibold">Mức {result.finalRiskLevel} · {result.label}</h2>
          <p className="mt-1 text-sm font-semibold text-muted">{result.drawdownBandHint}</p>
          <div className="mt-3 grid grid-cols-5 gap-1.5" aria-label="Các mức rủi ro được chọn">
            {[1, 2, 3, 4, 5].map((level) => (
              <span key={level} className={`rounded-lg py-2 text-center text-sm ${level === result.finalRiskLevel
                ? "bg-ink font-bold text-white" : result.allowedManualLevels.includes(level) ? "bg-white" : "text-muted"}`}>
                {level}
              </span>
            ))}
          </div>
        </div>
        <Card className="flex items-start gap-3 border-2 border-dashed border-visor-400">
          <Mascot expression="thinking" size={50} />
          <div className="min-w-0">
            <h2 className="text-sm font-semibold">Mức theo khẩu vị · {result.willingnessLevel}/5</h2>
            <p className="mt-1 text-xs leading-relaxed text-muted">Piggy xét thêm kỳ hạn và quỹ khẩn cấp khi phân bổ thực tế cho từng mục tiêu.</p>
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
      </>}
      <Button href="/app/risk/quiz" variant={result ? "ghost" : "primary"}>Làm bộ câu hỏi</Button>
    </PlannerScreen>
  );
}
