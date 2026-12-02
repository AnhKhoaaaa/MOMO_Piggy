import { useId, useRef, useState, useTransition } from "react";
import { useRouter } from "next/navigation";
import { BottomBar, DesignIcon, Mascot } from "@/components/piggy";
import { Button } from "@/components/ui/Button";
import { Card, Checkbox, Notice, PillTabs, ProgressBar, Sheet, Tag } from "@/components/ui/primitives";
import { CashflowBars, Legend } from "@/components/charts";
import { ApiError } from "@/core/api/client";
import { expenseApi, type ExpenseContextView } from "@/core/api/expense";
import { newIdentifier, personas, plannerApi, productNames, type Cashflow } from "@/core/api/planner";
import { dec, num, vnd } from "@/core/format";
import type { EmergencyFactors } from "@/core/types";
import { useApi } from "@/core/useApi";
import { cn } from "@/lib/cn";
import { useQueryParam } from "@/lib/useQueryParam";
import { EmergencyFactorFields } from "../flow/EmergencyFundScreen";
import { CashflowCategories, cashflowCategoryNames } from "./CashflowCategories";
import { CashflowSchedule } from "./CashflowSchedule";
import {
  ErrorNotice, inputClass, MissingCashflow, NumberField, PlannerDetails, PlannerScreen, readInteger,
  RequestStatus, type SessionProps, usePlannerAction, Values,
} from "./shared";

const reviewQuickCategories = [
  { value: "EXPENSE_FIXED", label: "Chi cố định" },
  { value: "EXPENSE_DINING", label: "Ăn uống" },
  { value: "EXPENSE_SHOPPING", label: "Mua sắm" },
  { value: "EXPENSE_OTHER", label: "Chi khác" },
  { value: "ONE_OFF", label: "Chi 1 lần" },
] as const;

const personaRoles: Record<string, [string, string, string]> = {
  minh_anh: ["M", "Mới đi làm", "Đang xây quỹ khẩn cấp"],
  tuan_kiet: ["T", "Thu nhập ổn định", "Đã có quỹ khẩn cấp"],
  thao_vy: ["V", "Làm tự do", "Thu nhập thay đổi theo tháng"],
};

const SAMPLE_CSV = [
  "date,direction,amount_vnd,memo",
  "2026-09-01,INFLOW,24000000,LUONG THANG 09 CONG TY TECH",
  "2026-09-02,OUTFLOW,6000000,CK tien thue nha",
  "2026-09-03,OUTFLOW,1200000,TT hoa don dien nuoc wifi",
  "2026-09-08,OUTFLOW,2200000,GrabFood an uong",
  "2026-09-15,OUTFLOW,1500000,TT don Shopee",
  "2026-10-01,INFLOW,24000000,LUONG THANG 10 CONG TY TECH",
  "2026-10-02,OUTFLOW,6000000,CK tien thue nha",
  "2026-10-03,OUTFLOW,1200000,TT hoa don dien nuoc wifi",
  "2026-10-09,OUTFLOW,2000000,Com trua va ca phe",
  "2026-10-16,OUTFLOW,1600000,TT Lazada mua sam",
  "2026-11-01,INFLOW,24000000,LUONG THANG 11 CONG TY TECH",
  "2026-11-02,OUTFLOW,6000000,CK tien thue nha",
  "2026-11-03,OUTFLOW,1200000,TT hoa don dien nuoc wifi",
  "2026-11-09,OUTFLOW,1800000,GrabFood an uong",
  "2026-11-12,OUTFLOW,1400000,CK TRAN MINH TUAN",
].join("\n");

const csvValidationMessages: Record<string, string> = {
  "CSV columns must be date,direction,amount_vnd,memo in that order": "Tệp cần 4 cột theo thứ tự date, direction, amount_vnd, memo. Bạn có thể dùng CSV mẫu bên trên.",
  "Malformed CSV row": "Có dòng thừa hoặc thiếu cột. Kiểm tra tệp rồi chọn lại.",
  "CSV amount_vnd must contain integer digits": "Cột amount_vnd cần là số nguyên, chỉ gồm chữ số.",
  "CSV amount_vnd exceeds BIGINT range": "Có số tiền vượt giới hạn Piggy hỗ trợ.",
  "CSV contains no transactions": "Tệp chưa có giao dịch. Thêm ít nhất một dòng giao dịch rồi chọn lại.",
};

export function LiveConsentScreen() {
  return (
    <PlannerScreen title="Bắt đầu với Piggy" back="/app">
      <p className="text-sm text-muted">Chọn nguồn thu chi để Piggy tính số tiền bạn có thể dùng.</p>
      <Button href="/app/data-source">Chọn nguồn thu chi</Button>
      <Button href="/app/data-source?mode=manual" variant="secondary">Tự nhập thu chi</Button>
    </PlannerScreen>
  );
}

function SpendableToday({ spending }: { spending: ExpenseContextView }) {
  return (
    <Card className="space-y-2">
      <h2 className="font-semibold">Số tiền có thể dùng</h2>
      <p className="text-2xl font-semibold tnum">{spending.availableTodayVnd == null ? "Chưa đủ dữ liệu" : vnd(spending.availableTodayVnd)}</p>
      <p className="text-xs text-muted">
        {spending.scheduleReady ? "Hôm nay, sau khi chừa các khoản phải trả." : "Xác nhận lịch thu chi để tính số tiền hôm nay."}
      </p>
      {!spending.scheduleReady && <Button href="/app/cash-flow?view=schedule" size="sm" variant="ghost" fullWidth={false}>Kiểm tra lịch thu chi</Button>}
      <PlannerDetails title="Số dư ví mô phỏng"><p>{vnd(spending.walletVnd)}</p></PlannerDetails>
    </Card>
  );
}

export function PlannerHome({ sessionId, newSession }: SessionProps & { newSession: () => void }) {
  const state = useApi(plannerApi(sessionId).state, [sessionId]);
  const active = state.data?.activePlan;
  const source = state.data?.cashflowSource;
  const spending = useApi(() => source ? expenseApi(sessionId).context() : Promise.resolve(null), [sessionId, source]);
  return (
    <PlannerScreen title="Piggy" back={null}>
      <Card tone="pink" className="flex items-center gap-3">
        <Mascot expression="happy" size={72} />
        <div className="min-w-0">
          <h2 className="text-lg font-semibold">Kế hoạch tài chính của bạn</h2>
          <p className="text-sm text-muted">
            Kiểm tra thu chi, đặt mục tiêu và thử góp bằng ví mô phỏng.
          </p>
        </div>
      </Card>
      <RequestStatus loading={state.loading} error={state.error} retry={state.reload} />
      {state.data ? (
        <>
          {!spending.loading && spending.data && <SpendableToday spending={spending.data} />}
          <div className="grid gap-2">
            {active ? (
              <>
                <Button href="/app/debit">Góp tiền và theo dõi</Button>
                <Button href="/app/plan" variant="secondary">Xem hoặc sửa kế hoạch đã lưu</Button>
              </>
            ) : (
              <>
                <Button href="/app/plan">Tạo kế hoạch đầu tiên</Button>
                <Button href="/app/cash-flow" variant="secondary">Xem dòng tiền</Button>
              </>
            )}
          </div>
          <Button href="/app/expense" variant="secondary">Kiểm tra khoản chi gấp</Button>
          {state.data.buckets.length > 0 && (
            <PlannerDetails title="Số dư theo nhóm">
              <Values rows={state.data.buckets.map((bucket) => [productNames[bucket.productId] ?? bucket.productId, vnd(bucket.balanceVnd)])} />
            </PlannerDetails>
          )}
          <Button onClick={newSession} variant="ghost">Bắt đầu phiên mô phỏng mới</Button>
        </>
      ) : state.data === null && (
        <Button href="/app/consent">Bắt đầu lập kế hoạch</Button>
      )}
    </PlannerScreen>
  );
}

export function SourceScreen({ sessionId, switchSession }: SessionProps & { switchSession: (id: string) => void }) {
  const api = plannerApi(sessionId);
  const router = useRouter();
  const sourceTabsId = useId();
  const state = useApi(api.state, [sessionId]);
  const initialMode = useQueryParam("mode");
  const sampleData = useApi(api.personas);

  const [picked, setSource] = useState<"sample" | "csv" | "manual">();
  const [navigating, startNavigation] = useTransition();
  const source = picked ?? (initialMode === "manual" || state.data?.cashflowSource === "MANUAL"
    ? "manual"
    : state.data?.cashflowSource === "CSV" ? "csv" : "sample");
  const [csv, setCsv] = useState<File>();
  const [csvConsent, setCsvConsent] = useState(false);
  const [aiConsent, setAiConsent] = useState(false);
  const [pickedPersona, setPersonaId] = useState<string>();
  const personaId = pickedPersona ?? state.data?.cashflowPersonaId ?? "tuan_kiet";
  const needsNewSession = source === "sample" && !!state.data?.hasWalletActivity && state.data.cashflowPersonaId !== personaId;

  const hasManual = state.data?.cashflowSource === "MANUAL";
  const manualData = useApi(() => hasManual && source === "manual" ? api.cashflow() : Promise.resolve(null), [sessionId, hasManual, source]);
  const [manualEdits, setManualEdits] = useState<Partial<Record<"income" | "fixed" | "variable", string>>>({});
  const manualValues = {
    income: manualEdits.income ?? (manualData.data ? String(manualData.data.incomeStableVnd) : ""),
    fixed: manualEdits.fixed ?? (manualData.data ? String(manualData.data.expenseFixedVnd) : ""),
    variable: manualEdits.variable ?? (manualData.data ? String(manualData.data.expenseVarAvgVnd) : ""),
  };
  const manualValid = Object.values(manualValues).every((value) => /^\d+$/.test(value) && Number.isSafeInteger(Number(value)));

  const save = usePlannerAction(async () => {
    if (source !== "manual") {
      if (source === "sample") {
        const nextSession = needsNewSession ? newIdentifier() : sessionId;
        const result = await plannerApi(nextSession).configure({
          consentGranted: true,
          personaId,
          aiCategorizationGranted: false,
        });
        if (needsNewSession) switchSession(nextSession);
        return result;
      }
      if (!csv || !csvConsent) throw new Error("Chọn tệp CSV và cho phép Piggy đọc sao kê.");
      return api.importCsv(await csv.text(), aiConsent);
    }
    return api.configure({
      consentGranted: false,
      manualCashflow: {
        incomeStableVnd: readInteger(manualValues.income, "Thu nhập"),
        expenseFixedVnd: readInteger(manualValues.fixed, "Chi cố định"),
        expenseVarAvgVnd: readInteger(manualValues.variable, "Chi biến đổi"),
      },
    });
  });

  function downloadSampleCsv() {
    const blob = new Blob([SAMPLE_CSV], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "piggy_sample_statement.csv";
    link.click();
    URL.revokeObjectURL(url);
  }

  const csvError = source === "csv" && save.error instanceof ApiError && save.error.status === 422
    ? csvValidationMessages[save.error.message] ?? save.error.message.replace(/^Invalid CSV transaction at line (\d+)$/, "Dòng $1 có ngày, loại hoặc số tiền giao dịch không hợp lệ.")
    : null;

  if (save.pending || navigating) {
    return <PlannerScreen title="Dòng tiền" back={null}>
      <p className="text-sm text-muted">Đang phân tích nguồn thu chi…</p>
      <RequestStatus loading error={undefined} retry={state.reload} />
    </PlannerScreen>;
  }

  return (
    <PlannerScreen
      title="Chọn nguồn thu chi"
      back="/app/consent"
      footer={
        <BottomBar tone="canvas" className="pb-[max(24px,env(safe-area-inset-bottom))]">
          <Button
            form="planner-source"
            type="submit"
            disabled={
              state.loading ||
              save.pending ||
              (source === "csv" && !csvConsent) ||
              (source === "csv" && !csv) ||
              (source === "manual" && (manualData.loading || !!manualData.error || !manualValid))
            }
          >
            {save.pending
              ? "Đang phân tích dòng tiền…"
              : needsNewSession
                ? "Phân tích trong phiên mới"
                : "Xem dòng tiền"}
          </Button>
        </BottomBar>
      }
    >
      <form
        id="planner-source"
        className="flex flex-col gap-3"
        onSubmit={async (event) => {
          event.preventDefault();
          if (await save.submit()) startNavigation(() => router.push("/app/cash-flow"));
        }}
      >
        <PillTabs
          id={sourceTabsId}
          sharedPanel
          label="Nguồn thu chi"
          value={source}
          onChange={setSource}
          tabs={[
            { value: "sample", label: "Hồ sơ mẫu" },
            { value: "csv", label: "Tải CSV" },
            { value: "manual", label: "Tự nhập" },
          ]}
        />
        <div id={`${sourceTabsId}-panel`} role="tabpanel" aria-labelledby={`${sourceTabsId}-tab-${source}`} className="flex min-w-0 flex-col gap-3">

        {needsNewSession && (
          <Notice tone="info">
            Hồ sơ khác sẽ mở một phiên mô phỏng mới.
          </Notice>
        )}

        {source === "sample" && (
          <div role="group" aria-label="Hồ sơ mô phỏng" className="flex flex-col gap-2.5">
            {personas.map((persona) => {
              const [initial, role, note] = personaRoles[persona.id];
              const selected = personaId === persona.id;
              const sample = sampleData.data?.find((entry) => entry.personaId === persona.id);
              return (
                <button
                  key={persona.id}
                  type="button"
                  aria-pressed={selected}
                  aria-label={`${sample?.name ?? persona.name} · ${role}`}
                  onClick={() => setPersonaId(persona.id)}
                  className={cn(
                    "flex min-w-0 items-start gap-2.5 rounded-card border bg-white p-3 text-left transition-colors",
                    selected ? "border-ink ring-1 ring-inset ring-ink" : "border-line hover:border-visor-400",
                  )}
                >
                  <span aria-hidden className="grid size-9 shrink-0 place-items-center rounded-full bg-pink-50 font-semibold text-pink-700">{initial}</span>
                  <span className="min-w-0 flex-1 space-y-1">
                    <strong className="block text-[15px]">{sample?.name ?? persona.name}</strong>
                    <span className="block text-xs text-muted">{role} · {note}</span>
                    {sample && selected ? (
                      <span className="block text-xs leading-relaxed text-muted">
                        Thu nhập mẫu {sample.monthlyIncomeVnd.map((value) => num(value / 1_000_000)).join(" · ")} triệu
                      </span>
                    ) : null}
                  </span>
                  <span className={cn("grid size-6 shrink-0 place-items-center rounded-full", selected ? "bg-ink" : "border-2 border-visor-200")}>
                    {selected && <DesignIcon name="check" />}
                  </span>
                </button>
              );
            })}
          </div>
        )}

        {source === "csv" && (
          <Card className="flex flex-col gap-3">
            <label className="flex flex-col gap-1.5 text-sm font-semibold">
              Chọn tệp sao kê CSV
              <input
                className={cn(
                  inputClass,
                  "min-w-0 p-2 text-xs text-muted file:mr-2 file:min-h-11 file:cursor-pointer file:rounded-full file:border-0 file:bg-visor-50 file:px-2 file:text-xs file:font-semibold file:text-ink hover:file:bg-visor-200",
                )}
                type="file"
                accept=".csv,text/csv"
                onChange={(event) => setCsv(event.target.files?.[0])}
              />
            </label>
            <PlannerDetails title="Định dạng tệp CSV">
              <p className="text-xs leading-relaxed wrap-anywhere text-muted">Dòng đầu: <code>date,direction,amount_vnd,memo</code>. Ví dụ: <code>2026-11-01,INFLOW,24000000,Luong</code>.</p>
            </PlannerDetails>
            <Button type="button" variant="secondary" size="sm" onClick={downloadSampleCsv}>
              Tải CSV mẫu
            </Button>
          </Card>
        )}

        {source === "manual" && (
          <Card className="flex flex-col gap-3">
            <RequestStatus loading={manualData.loading} error={manualData.error} retry={manualData.reload} />
            {!manualData.loading && !manualData.error && (
              <>
                <NumberField
                  label="Thu nhập ổn định mỗi tháng (₫)"
                  placeholder="Ví dụ: 20000000"
                  value={manualValues.income}
                  onChange={(value) => setManualEdits((current) => ({ ...current, income: value }))}
                />
                <NumberField
                  label="Chi cố định mỗi tháng (₫)"
                  placeholder="Ví dụ: 6000000"
                  value={manualValues.fixed}
                  onChange={(value) => setManualEdits((current) => ({ ...current, fixed: value }))}
                />
                <NumberField
                  label="Chi sinh hoạt trung bình mỗi tháng (₫)"
                  placeholder="Ví dụ: 4000000"
                  value={manualValues.variable}
                  onChange={(value) => setManualEdits((current) => ({ ...current, variable: value }))}
                />
              </>
            )}
          </Card>
        )}

        {source === "csv" && (
          <Card className="space-y-2 border border-line">
            <Checkbox checked={csvConsent} onChange={(checked) => { setCsvConsent(checked); if (!checked) setAiConsent(false); }} className="min-h-11 text-xs">
              Cho Piggy đọc ngày, số tiền và nội dung giao dịch trong tệp CSV để tính dòng tiền.
            </Checkbox>
            {csvConsent && (
              <Checkbox checked={aiConsent} onChange={setAiConsent} className="min-h-11 text-xs">
                Dùng AI hỗ trợ phân loại. Tên riêng và số tài khoản được lược bỏ.
              </Checkbox>
            )}
          </Card>
        )}
        </div>

        {csvError ? <Notice tone="danger" role="alert">{csvError}</Notice> : <ErrorNotice error={save.error} />}
      </form>
    </PlannerScreen>
  );
}


export function LiveCashflowDetail(props: SessionProps) {
  return <LiveCashflowScreen {...props} detail />;
}

const incomeOptions = ["dual", "single", "variable"] as const;
const obligationOptions = ["low", "medium", "high"] as const;

function CashflowAmounts({ data, detail, headingRef }: {
  data: Cashflow;
  detail: boolean;
  headingRef?: React.Ref<HTMLHeadingElement>;
}) {
  const budget = data.periodBudgetVnd;
  const extraSpend = data.oneOffExpenseVnd + (data.manualPeriodSpendingVnd ?? 0);
  const detailRows = [
    ["Thu nhập ổn định", vnd(data.incomeStableVnd)],
    ["Chi cố định", vnd(data.expenseFixedVnd)],
    ["Chi sinh hoạt bình quân", vnd(data.expenseVarAvgVnd)],
  ] as const;
  return (
    <section aria-label="Khoản dư ước tính" className={detail ? "space-y-2 rounded-card bg-ink p-3.5 text-white" : "space-y-2"}>
      <div className={cn("grid grid-cols-2 gap-2", detail && "gap-3")}>
        <div className={cn("min-w-0 space-y-1", !detail && "rounded-card bg-white p-3")}>
          <h2 ref={headingRef} tabIndex={headingRef ? -1 : undefined} className={cn("text-xs leading-tight", detail ? "text-visor-50" : "font-semibold")}>Dư ước tính hằng tháng</h2>
          <p className="text-[clamp(1rem,4.7cqi,1.4rem)] leading-tight font-semibold wrap-anywhere tnum" aria-live={detail ? undefined : "polite"}>{vnd(data.safeSurplusVnd)}</p>
          {!detail && <p className="text-xs leading-snug text-muted">Dùng để lập kế hoạch dài hạn.</p>}
        </div>
        <div className={cn("min-w-0 space-y-1", !detail && "rounded-card bg-white p-3")}>
          <h2 className={cn("text-xs leading-tight", detail ? "text-visor-50" : "font-semibold")}>Ngân sách góp kỳ này</h2>
          <p className="text-[clamp(1rem,4.7cqi,1.4rem)] leading-tight font-semibold wrap-anywhere tnum">{budget == null ? "Chưa có ước tính" : vnd(budget)}</p>
          {!detail && <>
            <p className="text-xs leading-snug text-muted">Ngân sách góp trong kỳ này.</p>
            {budget != null && extraSpend > 0 && <p className="mt-2 rounded-lg bg-warn-50 px-2 py-1.5 text-[11px] leading-snug font-semibold text-warn-900">Đã tính {vnd(extraSpend)} chi phát sinh</p>}
          </>}
        </div>
      </div>
      {detail ? (
        <p className="text-xs leading-snug text-visor-50">
          Dư hằng tháng dùng để lập kế hoạch. Ngân sách kỳ này dùng để tính mức góp{budget != null && extraSpend > 0 ? `, đã tính ${vnd(extraSpend)} chi phát sinh.` : "."}
        </p>
      ) : (
        <PlannerDetails title="Cách tính khoản dư">
          <Values rows={detailRows.map(([label, amount]) => [label, amount])} />
          <p className="text-xs leading-snug text-muted">Mức góp còn tùy số tiền có thể dùng sau khi chừa các khoản phải trả.</p>
        </PlannerDetails>
      )}
    </section>
  );
}

export function LiveCashflowScreen({ sessionId, detail = false }: SessionProps & { detail?: boolean }) {
  const scheduleOnly = useQueryParam("view") === "schedule" && !detail;
  const api = plannerApi(sessionId);
  const cash = useApi(api.cashflow, [sessionId]);
  const review = usePlannerAction(api.reviewCashflow);
  const overviewRef = useRef<HTMLHeadingElement>(null);

  const [efOpen, setEfOpen] = useState(false);
  const [efEssential, setEfEssential] = useState<string>();
  const [efFactors, setEfFactors] = useState<EmergencyFactors>({
    incomeStructure: 0,
    jobSearch: 0,
    obligations: 0,
  });
  const saveEf = usePlannerAction(async () => {
    if (!cash.data) throw new Error("Chưa có dữ liệu dòng tiền.");
    const essentialMonthlyVnd = readInteger(
      efEssential ?? String(Math.max(1, cash.data.expenseFixedVnd)),
      "Chi tiêu thiết yếu",
      1,
    );
    await api.assessEmergencyFund({
      essentialMonthlyVnd,
      currentLiquidVnd: cash.data.emergencyFund.currentVnd,
      incomeStructure: incomeOptions[efFactors.incomeStructure],
      jobSearchBuffer: efFactors.jobSearch,
      obligations: obligationOptions[efFactors.obligations],
    });
    await cash.reload();
    setEfOpen(false);
  });

  const missing = cash.error instanceof ApiError && [404, 409].includes(cash.error.status);
  const data = cash.data;
  const showSpendable = !!data && !detail && !scheduleOnly;
  const spending = useApi(
    () => showSpendable ? expenseApi(sessionId).context() : Promise.resolve(null),
    [sessionId, showSpendable, data?.schedule],
  );
  const months = (data?.categoryBreakdown?.monthlyTotals ?? []).map((month) => ({
    id: month.month,
    label: `T${Number(month.month.slice(5, 7))}`,
    income: month.inflowVnd,
    spend: month.recurringOutflowVnd,
    shock: month.oneOffOutflowVnd,
  }));

  const efRatio = data ? data.emergencyFund.currentVnd / Math.max(1, data.emergencyFund.targetVnd) : 0;

  const schedule = data?.schedule && (
    <CashflowSchedule sessionId={sessionId} schedule={data.schedule} onSaved={cash.setData} />
  );

  return (
    <PlannerScreen
      title={scheduleOnly ? "Kiểm tra lịch thu chi" : detail ? "Giao dịch theo nhóm" : "Dòng tiền"}
      back={scheduleOnly ? "/app/expense" : detail ? "/app/cash-flow" : "/app/data-source"}
      footer={
        data && !cash.error && (
          <BottomBar>
            <Button href={scheduleOnly ? "/app/expense" : "/app/plan"}>
              {scheduleOnly ? "Quay lại khoản chi gấp" : "Lập kế hoạch"}
            </Button>
          </BottomBar>
        )
      }
    >
      {missing ? <MissingCashflow /> : <RequestStatus loading={cash.loading} error={cash.error} retry={cash.reload} />}
      {detail && data && !cash.error && (
        <>
          <CashflowAmounts data={data} detail />
          <CashflowCategories key={`${sessionId}-${data.categoryBreakdown?.month}`} sessionId={sessionId} breakdown={data.categoryBreakdown} onUpdate={cash.setData} />
        </>
      )}
      {scheduleOnly && data && !cash.error && (
        schedule || <Notice tone="info">Chưa có lịch thu chi cho kỳ này.</Notice>
      )}
      {!detail && !scheduleOnly && data && !cash.error && (
        <>
          {!spending.loading && spending.data && <SpendableToday spending={spending.data} />}
          <CashflowAmounts data={data} detail={false} headingRef={overviewRef} />
          <Button href="/app/expense" variant="secondary">Kiểm tra khoản chi gấp</Button>

          {data.uncategorizedReviewItems.length > 0 && (
            <Card className="space-y-3 border-2 border-pink-200">
              <h2 className="text-sm font-semibold">{data.uncategorizedReviewItems.length} khoản chi cần phân loại</h2>
              <p className="text-xs text-muted">
                Chi một lần được loại khỏi chi thường kỳ và tính toàn bộ vào kỳ này.
              </p>
              <ul className="space-y-3">
                {data.uncategorizedReviewItems.map((row) => (
                  <li key={row.txId} className="rounded-field border border-line bg-canvas p-3">
                    <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
                      <span className="min-w-0 font-semibold wrap-anywhere">{row.memo || "Chuyển khoản chưa rõ nội dung"}</span>
                      <strong className="min-w-0 wrap-anywhere tnum">{vnd(row.amountVnd)}</strong>
                    </div>
                    <p className="mt-0.5 text-xs text-muted">Ngày {row.date.split("-").reverse().join("/")}</p>
                    <div className="mt-2.5 flex flex-wrap gap-1.5">
                      {reviewQuickCategories.map((opt) => (
                        <button
                          key={opt.value}
                          type="button"
                          disabled={review.pending}
                          onClick={async () => {
                            const updated = await review.submit(row.txId, opt.value);
                            if (updated) {
                              cash.setData(updated);
                              if (updated.uncategorizedReviewItems.length === 0) overviewRef.current?.focus();
                            }
                          }}
                          className="min-h-11 rounded-full border border-line bg-white px-3 py-1 text-xs font-semibold text-ink hover:border-ink hover:bg-ink hover:text-white disabled:opacity-50"
                        >
                          {opt.label}
                        </button>
                      ))}
                    </div>
                  </li>
                ))}
              </ul>
              <ErrorNotice error={review.error} />
            </Card>
          )}



          {schedule}

          <Card className="space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold">Quỹ khẩn cấp</h2>
              <Tag tone={data.emergencyFund.isSufficient ? "success" : "warn"}>
                {data.emergencyFund.isSufficient ? "Đã đủ quỹ" : "Chưa đủ quỹ"}
              </Tag>
            </div>
            <div className="flex flex-wrap items-baseline justify-between gap-1 text-sm">
              <span className="min-w-0 font-semibold wrap-anywhere tnum">{vnd(data.emergencyFund.currentVnd)}</span>
              <span className="min-w-0 text-xs wrap-anywhere text-muted">Mục tiêu {vnd(data.emergencyFund.targetVnd)}</span>
            </div>
            <ProgressBar value={efRatio} tone="pink" />
            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              {!data.emergencyFund.isSufficient && <p className="text-xs leading-relaxed text-muted">Piggy sẽ đề xuất mức góp cho quỹ trong kế hoạch.</p>}
              <Button
                type="button"
                variant="secondary"
                size="sm"
                fullWidth={false}
                className="px-3.5"
                onClick={() => {
                  const baseFixed = Math.max(1, data.expenseFixedVnd);
                  setEfEssential(String(baseFixed));
                  const monthsTarget = data.emergencyFund.targetVnd / baseFixed;
                  if (monthsTarget <= 3.5) {
                    setEfFactors({ incomeStructure: 0, jobSearch: 0, obligations: 0 });
                  }
                  setEfOpen(true);
                }}
              >
                Chỉnh mục tiêu quỹ
              </Button>
            </div>
          </Card>

          {data.leaks.length > 0 && (
            <PlannerDetails title="Các khoản có thể giảm">
              <Values
                rows={data.leaks.map((leak) => [
                  cashflowCategoryNames[leak.category] ?? leak.category,
                  `Tối đa ${vnd(leak.suggestedCutVnd)} mỗi tháng`,
                ])}
              />
            </PlannerDetails>
          )}

          {months.length > 0 && (
            <Card className="p-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-semibold">Thu chi {months.length} tháng gần nhất</h2>
                <Legend items={[{ label: "Thu", className: "bg-visor-200" }, { label: "Chi thường kỳ", className: "bg-ink" }, { label: "Đột xuất", className: "bg-pink-400" }]} />
              </div>
              <CashflowBars months={months} getBreakdown={({ month, direction }) => data.categoryBreakdown?.monthlyCategories
                ?.filter((item) => item.month === month && item.direction === direction)
                .map((item) => ({ label: cashflowCategoryNames[item.category] ?? item.category, amountVnd: item.amountVnd }))} />
            </Card>
          )}

          {data.categoryBreakdown && (
            <Button href="/app/cash-flow/detail" variant="secondary" size="md">Xem giao dịch theo nhóm</Button>
          )}
        </>
      )}

      <Sheet open={efOpen} onClose={() => setEfOpen(false)} label="Chỉnh mục tiêu quỹ khẩn cấp">
        <div className="space-y-1">
          <h2 className="text-lg font-semibold">Chỉnh mục tiêu quỹ khẩn cấp</h2>
          <p className="text-xs text-muted">Chọn số tháng chi tiêu bạn cần dự phòng.</p>
        </div>
        {data && (
          <div className="space-y-3">
            <NumberField
              label="Chi thiết yếu mỗi tháng (₫)"
              value={efEssential ?? String(Math.max(1, data.expenseFixedVnd))}
              onChange={setEfEssential}
            />
            <EmergencyFactorFields
              f={efFactors}
              set={(patch) => setEfFactors((cur) => ({ ...cur, ...patch }))}
              suggestedIncomeStructure={data.volatilityFlag ? 2 : null}
            />
            <div className="rounded-field bg-visor-50 px-3 py-2 text-xs text-muted">
              Số tháng dự phòng{" "}
              <strong className="text-ink">
                {dec(3 + [0, 1.5, 3][efFactors.incomeStructure] + efFactors.jobSearch + [0, 0.5, 3][efFactors.obligations])} tháng
              </strong>
            </div>
            <ErrorNotice error={saveEf.error} />
            <Button type="button" onClick={() => void saveEf.submit()} disabled={saveEf.pending}>
              {saveEf.pending ? "Đang cập nhật…" : "Lưu mục tiêu quỹ"}
            </Button>
          </div>
        )}
      </Sheet>
    </PlannerScreen>
  );
}
