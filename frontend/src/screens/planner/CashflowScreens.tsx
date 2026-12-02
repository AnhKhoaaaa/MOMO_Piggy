import { useState } from "react";
import { useRouter } from "next/navigation";
import { BottomBar, DesignIcon, Mascot } from "@/components/piggy";
import { Button, TextLink } from "@/components/ui/Button";
import { Card, Checkbox, Notice, PillTabs, ProgressBar, Sheet, Tag } from "@/components/ui/primitives";
import { CashflowBars, Legend } from "@/components/charts";
import { ApiError } from "@/core/api/client";
import { newIdentifier, personas, plannerApi, productNames } from "@/core/api/planner";
import { dec, num, vnd } from "@/core/format";
import type { EmergencyFactors } from "@/core/types";
import { useApi } from "@/core/useApi";
import { cn } from "@/lib/cn";
import { useQueryParam } from "@/lib/useQueryParam";
import { EmergencyFactorFields } from "../flow/EmergencyFundScreen";
import { CashflowCategories } from "./CashflowCategories";
import {
  ErrorNotice, inputClass, MissingCashflow, NumberField, PlannerScreen, readInteger,
  RequestStatus, type SessionProps, usePlannerAction, Values,
} from "./shared";

const categoryNames: Record<string, string> = {
  EXPENSE_FIXED: "Chi cố định",
  EXPENSE_DINING: "Ăn uống",
  EXPENSE_SHOPPING: "Mua sắm",
  EXPENSE_OTHER: "Chi khác",
  UNCATEGORIZED: "Chưa phân loại",
};

const reviewQuickCategories = [
  { value: "EXPENSE_FIXED", label: "Chi cố định" },
  { value: "EXPENSE_DINING", label: "Ăn uống" },
  { value: "EXPENSE_SHOPPING", label: "Mua sắm" },
  { value: "EXPENSE_OTHER", label: "Chi khác" },
  { value: "ONE_OFF", label: "Chi 1 lần" },
] as const;

const personaRoles: Record<string, [string, string, string]> = {
  minh_anh: ["M", "Mới đi làm", "Thu nhập 13tr/tháng · hay rò rỉ mua sắm/ăn uống · đang xây quỹ khẩn cấp."],
  tuan_kiet: ["T", "Đi làm ổn định", "Thu nhập 26tr/tháng · đã đủ quỹ khẩn cấp 45tr · phù hợp demo đa mục tiêu."],
  thao_vy: ["V", "Freelancer", "Thu nhập biến động 12–28tr/tháng · thử thách bài toán đàm phán 3 phương án."],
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

const consentKey = (sessionId: string) => `piggy.consent:${sessionId}`;
const aiConsentKey = (sessionId: string) => `piggy.aiConsent:${sessionId}`;

export function LiveConsentScreen({ sessionId }: SessionProps) {
  const router = useRouter();
  const [read, setRead] = useState(true);
  const [ai, setAi] = useState(false);

  function continueNext() {
    sessionStorage.setItem(consentKey(sessionId), read ? "1" : "0");
    sessionStorage.setItem(aiConsentKey(sessionId), read && ai ? "1" : "0");
    router.push(read ? "/app/data-source" : "/app/data-source?mode=manual");
  }

  return (
    <PlannerScreen
      title="Đồng ý dữ liệu"
      subtitle="Xác nhận 1 lần trước khi phân tích"
      back="/app"
      footer={
        <BottomBar>
          <Button onClick={continueNext}>
            {read ? "Đồng ý & chọn dữ liệu →" : "Tiếp tục với tự nhập 3 số →"}
          </Button>
        </BottomBar>
      }
    >
      <div className="space-y-1">
        <h2 className="text-[20px] leading-tight font-semibold">Piggy dùng dữ liệu của bạn thế nào?</h2>
        <p className="text-[13px] leading-relaxed text-muted">
          Chỉ cần xác nhận một lần tại đây. Bạn có thể đổi nguồn hoặc thu hồi quyền bất cứ lúc nào.
        </p>
      </div>
      <Checkbox checked={read} onChange={(v) => { setRead(v); if (!v) setAi(false); }} className="rounded-card border border-line bg-white p-3.5">
        <span className="block text-[15px] font-semibold">Cho phép Piggy đọc giao dịch từ hồ sơ mẫu / file CSV</span>
        <dl className="mt-2 grid grid-cols-[88px_1fr] gap-1 text-xs leading-relaxed">
          <dt className="text-muted">Loại dữ liệu</dt><dd>Ngày, số tiền, loại thu/chi và nội dung giao dịch trong cửa sổ phân tích</dd>
          <dt className="text-muted">Mục đích</dt><dd>Tính thu nhập chuẩn, chi cố định, chi biến đổi và tiền nhàn rỗi thực tế</dd>
        </dl>
      </Checkbox>
      {read && (
        <Checkbox checked={ai} onChange={setAi} className="rounded-card border border-line bg-white p-3.5 text-xs leading-relaxed">
          <span className="block text-sm font-semibold">Tùy chọn · Hỗ trợ phân loại giao dịch lạ bằng AI</span>
          <span className="mt-1 block text-muted">Chỉ gửi cụm từ gợi ý danh mục (đã bỏ tên riêng và số tài khoản).</span>
        </Checkbox>
      )}
      <Notice tone="info">
        Nếu bỏ chọn đọc giao dịch, bạn vẫn có thể tự nhập 3 con số thu/chi mỗi tháng để lập kế hoạch.
      </Notice>
    </PlannerScreen>
  );
}

export function PlannerHome({ sessionId, newSession }: SessionProps & { newSession: () => void }) {
  const state = useApi(plannerApi(sessionId).state, [sessionId]);
  const active = state.data?.activePlan;
  return (
    <PlannerScreen title="Piggy · Hoạch định Đa mục tiêu" back={null}>
      <Card tone="pink" className="flex items-center gap-3">
        <Mascot expression="happy" size={72} />
        <div className="min-w-0">
          <h2 className="text-lg font-semibold">Kế hoạch tài chính của bạn</h2>
          <p className="text-sm text-muted">
            Chuyển dữ liệu dòng tiền thành kế hoạch đa mục tiêu có thể đàm phán và mô phỏng thực thi từng kỳ.
          </p>
        </div>
      </Card>
      <RequestStatus loading={state.loading} error={state.error} retry={state.reload} />
      {state.data ? (
        <>
          <Card className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-semibold">Ví mô phỏng · Kỳ {state.data.currentPeriod ?? 1}</h2>
              <Tag tone="visor">{state.data.executedPeriods ?? 0} kỳ đã góp</Tag>
            </div>
            <p className="text-2xl font-semibold tnum">{vnd(state.data.walletBalanceVnd)}</p>
            <Values rows={state.data.buckets.map((bucket) => [productNames[bucket.productId] ?? bucket.productId, vnd(bucket.balanceVnd)])} />
          </Card>
          <div className="grid gap-2 sm:grid-cols-2">
            {active ? (
              <>
                <Button href="/app/debit">Mở Dashboard Thực thi →</Button>
                <Button href="/app/plan" variant="secondary">Xem hoặc sửa kế hoạch đã lưu</Button>
              </>
            ) : (
              <>
                <Button href="/app/plan">Lập kế hoạch mục tiêu →</Button>
                <Button href="/app/cash-flow" variant="secondary">Xem dòng tiền</Button>
              </>
            )}
          </div>
          <Button onClick={newSession} variant="ghost">Bắt đầu phiên mô phỏng mới</Button>
        </>
      ) : state.data === null && (
        <div className="space-y-3">
          <Card className="space-y-2.5">
            <h3 className="text-sm font-semibold">4 bước từ dòng tiền đến kế hoạch tối ưu</h3>
            <ol className="space-y-2 text-xs leading-relaxed text-ink">
              <li className="flex gap-2">
                <span className="grid size-5 shrink-0 place-items-center rounded-full bg-visor-50 font-bold text-visor-700">1</span>
                <span><strong>Chọn dữ liệu:</strong> Dùng hồ sơ mẫu, tải sao kê CSV hoặc tự nhập 3 số thu/chi.</span>
              </li>
              <li className="flex gap-2">
                <span className="grid size-5 shrink-0 place-items-center rounded-full bg-visor-50 font-bold text-visor-700">2</span>
                <span><strong>Chốt tiền nhàn rỗi:</strong> Xác nhận giao dịch chưa rõ 1 chạm và kiểm tra quỹ khẩn cấp.</span>
              </li>
              <li className="flex gap-2">
                <span className="grid size-5 shrink-0 place-items-center rounded-full bg-visor-50 font-bold text-visor-700">3</span>
                <span><strong>Hoạch định cùng Piggy AI:</strong> Đặt 2–3 mục tiêu bằng tiếng Việt tự nhiên, so sánh 3 phương án đánh đổi từ Solver.</span>
              </li>
              <li className="flex gap-2">
                <span className="grid size-5 shrink-0 place-items-center rounded-full bg-visor-50 font-bold text-visor-700">4</span>
                <span><strong>Mô phỏng thực thi &amp; biến cố:</strong> Theo dõi theo mục tiêu/quỹ và để AI tính lại phương án Trước/Sau khi có chi tiêu bất ngờ.</span>
              </li>
            </ol>
          </Card>
          <Notice tone="info" className="text-xs leading-relaxed">
            Piggy mô phỏng phân bổ theo 6 nhóm tài sản tổng quát (không khuyến nghị mua, bán hoặc nắm giữ mã cổ phiếu hay quỹ cụ thể).
          </Notice>
          <Button href="/app/consent">Bắt đầu lập kế hoạch với Piggy →</Button>
        </div>
      )}
    </PlannerScreen>
  );
}

export function SourceScreen({ sessionId, switchSession }: SessionProps & { switchSession: (id: string) => void }) {
  const api = plannerApi(sessionId);
  const router = useRouter();
  const state = useApi(api.state, [sessionId]);
  const initialMode = useQueryParam("mode");
  const sampleData = useApi(api.personas);

  const savedConsent = typeof window !== "undefined" ? sessionStorage.getItem(consentKey(sessionId)) : null;
  const savedAiConsent = typeof window !== "undefined" ? sessionStorage.getItem(aiConsentKey(sessionId)) === "1" : false;

  const [picked, setSource] = useState<"sample" | "csv" | "manual">();
  const source = picked ?? (initialMode === "manual" ? "manual" : "sample");
  const [csv, setCsv] = useState<File>();
  const [inlineConsent, setInlineConsent] = useState(savedConsent !== "0");
  const consent = savedConsent === "1" ? true : inlineConsent;
  const aiConsent = savedAiConsent;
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
      if (!consent) throw new Error("Hãy xác nhận đồng ý đọc giao dịch hoặc chuyển sang tự nhập 3 số.");
      if (source === "sample") {
        const nextSession = needsNewSession ? newIdentifier() : sessionId;
        sessionStorage.setItem(consentKey(nextSession), "1");
        sessionStorage.setItem(aiConsentKey(nextSession), aiConsent ? "1" : "0");
        const result = await plannerApi(nextSession).configure({
          consentGranted: true,
          personaId,
          aiCategorizationGranted: aiConsent,
        });
        if (needsNewSession) switchSession(nextSession);
        return result;
      }
      if (!csv) throw new Error("Hãy chọn tệp sao kê CSV.");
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

  return (
    <PlannerScreen
      title="Bước 1 · Chọn nguồn dữ liệu"
      subtitle="Hồ sơ mẫu hoặc tải sao kê CSV"
      back="/app/consent"
      footer={
        <BottomBar tone="canvas" className="pb-[max(24px,env(safe-area-inset-bottom))]">
          <Button
            form="planner-source"
            type="submit"
            disabled={
              state.loading ||
              save.pending ||
              (source !== "manual" && !consent) ||
              (source === "csv" && !csv) ||
              (source === "manual" && (manualData.loading || !!manualData.error || !manualValid))
            }
          >
            {save.pending
              ? "Đang phân tích dòng tiền…"
              : needsNewSession
                ? "Mở phiên mới & phân tích dòng tiền →"
                : "Phân tích dòng tiền →"}
          </Button>
        </BottomBar>
      }
    >
      <form
        id="planner-source"
        className="flex flex-col gap-3"
        onSubmit={async (event) => {
          event.preventDefault();
          if (await save.submit()) router.push("/app/cash-flow");
        }}
      >
        <PillTabs
          label="Chọn nguồn dữ liệu"
          value={source}
          onChange={setSource}
          tabs={[
            { value: "sample", label: "Hồ sơ mẫu" },
            { value: "csv", label: "Tải CSV" },
            { value: "manual", label: "Tự nhập" },
          ]}
        />

        {needsNewSession && (
          <Notice tone="info">
            Đổi sang hồ sơ khác sẽ mở một phiên mô phỏng sạch mới.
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
                  onClick={() => setPersonaId(persona.id)}
                  className={cn(
                    "flex items-start gap-3 rounded-card border bg-white p-3.5 text-left transition-all",
                    selected ? "border-ink ring-1 ring-inset ring-ink" : "border-line hover:border-visor-400",
                  )}
                >
                  <span className="grid size-11 shrink-0 place-items-center rounded-full bg-pink-50 font-semibold text-pink-700">{initial}</span>
                  <span className="min-w-0 flex-1 space-y-1">
                    <strong className="block text-[15px]">{sample?.name ?? persona.name} · {role}</strong>
                    {sample && selected ? (
                      <span className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)] gap-x-2 text-xs leading-[1.55]">
                        <span className="text-muted">Thu nhập</span><span>{sample.monthlyIncomeVnd.map((value) => num(value / 1_000_000)).join(" · ")} triệu</span>
                        <span className="text-muted">Chi cố định</span><span>{vnd(sample.fixedExpenseVnd)}/tháng</span>
                        <span className="text-muted">Quỹ khẩn cấp sẵn có</span><span>{vnd(sample.initialEmergencyFundVnd)}</span>
                      </span>
                    ) : (
                      <span className="block text-xs leading-relaxed text-muted">{note}</span>
                    )}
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
                  "p-2 text-xs text-muted file:mr-3 file:cursor-pointer file:rounded-full file:border-0 file:bg-visor-50 file:px-3.5 file:py-1.5 file:text-xs file:font-semibold file:text-ink hover:file:bg-visor-100",
                )}
                type="file"
                accept=".csv,text/csv"
                onChange={(event) => setCsv(event.target.files?.[0])}
              />
            </label>
            <p className="text-xs leading-relaxed text-muted">
              Định dạng 4 cột: <code>date,direction,amount_vnd,memo</code> (ví dụ <code>2026-11-01,INFLOW,24000000,Luong</code>).
            </p>
            <Button type="button" variant="secondary" size="sm" onClick={downloadSampleCsv}>
              Tải tệp CSV mẫu để thử ngay
            </Button>
          </Card>
        )}

        {source === "manual" && (
          <Card className="flex flex-col gap-3">
            <RequestStatus loading={manualData.loading} error={manualData.error} retry={manualData.reload} />
            {!manualData.loading && !manualData.error && (
              <>
                <NumberField
                  label="Thu nhập ổn định hàng tháng (VND)"
                  placeholder="Ví dụ: 20000000"
                  value={manualValues.income}
                  onChange={(value) => setManualEdits((current) => ({ ...current, income: value }))}
                />
                <NumberField
                  label="Chi cố định hàng tháng (VND)"
                  placeholder="Ví dụ: 6000000"
                  value={manualValues.fixed}
                  onChange={(value) => setManualEdits((current) => ({ ...current, fixed: value }))}
                />
                <NumberField
                  label="Chi tiêu linh hoạt trung bình (VND)"
                  placeholder="Ví dụ: 4000000"
                  value={manualValues.variable}
                  onChange={(value) => setManualEdits((current) => ({ ...current, variable: value }))}
                />
              </>
            )}
          </Card>
        )}

        {source !== "manual" && (
          savedConsent === "1" ? (
            <div className="flex items-center justify-between gap-2 rounded-card bg-success-50 px-3.5 py-2.5 text-xs text-success-700">
              <span>Đã đồng ý đọc lịch sử giao dịch để phân tích dòng tiền.</span>
              <LinkButton href="/app/consent" />
            </div>
          ) : (
            <Checkbox checked={inlineConsent} onChange={setInlineConsent} className="rounded-card bg-white p-3 text-xs leading-relaxed">
              Đồng ý cho Piggy đọc dữ liệu giao dịch từ nguồn đã chọn để tính tiền nhàn rỗi.
            </Checkbox>
          )
        )}

        <ErrorNotice error={save.error} />
      </form>
    </PlannerScreen>
  );
}

function LinkButton({ href }: { href: string }) {
  return <TextLink href={href} className="shrink-0 text-xs">Đổi quyền</TextLink>;
}

export function LiveCashflowDetail(props: SessionProps) {
  return <LiveCashflowScreen {...props} detail />;
}

const incomeOptions = ["dual", "single", "variable"] as const;
const obligationOptions = ["low", "medium", "high"] as const;

export function LiveCashflowScreen({ sessionId, detail = false }: SessionProps & { detail?: boolean }) {
  const api = plannerApi(sessionId);
  const cash = useApi(api.cashflow, [sessionId]);
  const review = usePlannerAction(api.reviewCashflow);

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
  const months = (data?.categoryBreakdown?.monthlyTotals ?? []).map((month) => ({
    id: month.month,
    label: `T${Number(month.month.slice(5, 7))}`,
    income: month.inflowVnd,
    spend: month.recurringOutflowVnd,
    shock: month.oneOffOutflowVnd,
  }));

  const efRatio = data ? data.emergencyFund.currentVnd / Math.max(1, data.emergencyFund.targetVnd) : 0;

  return (
    <PlannerScreen
      title={detail ? "Chi tiết phân tích dòng tiền" : "Bước 2 · Dòng tiền & Tiền nhàn rỗi"}
      subtitle={data ? "Nền tảng để lập kế hoạch đa mục tiêu" : undefined}
      back="/app/data-source"
      footer={
        data && !cash.error && (
          <BottomBar tone="canvas" sticky={false} className="pt-2 pb-4">
            <Button href="/app/plan">Lập kế hoạch mục tiêu với Piggy AI →</Button>
          </BottomBar>
        )
      }
    >
      {missing ? <MissingCashflow /> : <RequestStatus loading={cash.loading} error={cash.error} retry={cash.reload} />}
      {data && !cash.error && (
        <>
          <Card tone="pink" className="space-y-2 p-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold">Tiền nhàn rỗi thực tế mỗi tháng</h2>
              <Tag tone="white">Dư an toàn</Tag>
            </div>
            <p className="break-words text-3xl font-semibold tnum">{vnd(data.safeSurplusVnd)}<span className="text-sm font-normal text-muted">/tháng</span></p>
            <div className="grid grid-cols-3 gap-1.5 pt-1 text-xs sm:gap-2">
              <div className="min-w-0 rounded-xl bg-white/80 p-2 sm:p-2.5">
                <span className="block text-[11px] text-muted sm:text-xs">Thu nhập chuẩn</span>
                <strong className="tnum block whitespace-nowrap text-[12px] sm:text-sm">{vnd(data.incomeStableVnd)}</strong>
              </div>
              <div className="min-w-0 rounded-xl bg-white/80 p-2 sm:p-2.5">
                <span className="block text-[11px] text-muted sm:text-xs">Chi cố định</span>
                <strong className="tnum block whitespace-nowrap text-[12px] sm:text-sm">{vnd(data.expenseFixedVnd)}</strong>
              </div>
              <div className="min-w-0 rounded-xl bg-white/80 p-2 sm:p-2.5">
                <span className="block text-[11px] text-muted sm:text-xs">Chi biến đổi</span>
                <strong className="tnum block whitespace-nowrap text-[12px] sm:text-sm">{vnd(data.expenseVarAvgVnd)}</strong>
              </div>
            </div>
            {data.periodBudgetVnd != null && data.periodBudgetVnd !== data.safeSurplusVnd && (
              <p className="text-xs text-ink">
                Ngân sách kỳ hiện tại: <strong className="tnum">{vnd(data.periodBudgetVnd)}</strong> (đã trừ chi đột xuất {vnd(data.oneOffExpenseVnd)}).
              </p>
            )}
          </Card>

          {data.uncategorizedReviewItems.length > 0 && (
            <Card className="space-y-3 border-2 border-pink-200">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-sm font-semibold">Cần xác nhận {data.uncategorizedReviewItems.length} khoản chi chưa rõ</h2>
                <Tag tone="pink">1 chạm</Tag>
              </div>
              <p className="text-xs text-muted">
                Chọn đúng nhóm để Piggy chốt chính xác tiền nhàn rỗi (khoản chi một lần không làm giảm dư dài hạn).
              </p>
              <ul className="space-y-3">
                {data.uncategorizedReviewItems.map((row) => (
                  <li key={row.txId} className="rounded-field border border-line bg-canvas p-3">
                    <div className="flex items-baseline justify-between gap-2 text-sm">
                      <span className="font-semibold wrap-anywhere">{row.memo || "Giao dịch chuyển khoản chưa có nội dung"}</span>
                      <strong className="tnum shrink-0">{vnd(row.amountVnd)}</strong>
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
                            if (updated) cash.setData(updated);
                          }}
                          className="rounded-full border border-line bg-white px-3 py-1 text-xs font-semibold text-ink hover:border-ink hover:bg-ink hover:text-white disabled:opacity-50"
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

          <Card className="space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-semibold">Đề xuất Quỹ khẩn cấp mặc định</h2>
                <p className="text-xs text-muted">Dự phòng trước khi đầu tư rủi ro cao</p>
              </div>
              <Tag tone={data.emergencyFund.isSufficient ? "success" : "warn"}>
                {data.emergencyFund.isSufficient ? "Đã đủ quỹ" : "Đang xây quỹ"}
              </Tag>
            </div>
            <div className="flex items-baseline justify-between text-sm">
              <span className="tnum font-semibold">{vnd(data.emergencyFund.currentVnd)}</span>
              <span className="text-xs text-muted">Mục tiêu {vnd(data.emergencyFund.targetVnd)}</span>
            </div>
            <ProgressBar value={efRatio} tone="pink" />
            <div className="flex flex-col gap-2.5 pt-1 sm:flex-row sm:items-center sm:justify-between">
              <span className="min-w-0 flex-1 text-xs leading-relaxed text-muted">
                {data.emergencyFund.isSufficient
                  ? "Quỹ dự phòng đã vững, có thể phân bổ ngay cho các mục tiêu."
                  : "Piggy tự trích một phần nhỏ mỗi tháng vào Túi Thần Tài cho tới khi đủ quỹ."}
              </span>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                fullWidth={false}
                className="shrink-0 self-start px-3.5 sm:self-center"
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
                Tùy chỉnh kỹ hơn
              </Button>
            </div>
          </Card>

          {data.leaks.length > 0 && (
            <Card className="space-y-1.5">
              <h2 className="text-sm font-semibold">Điểm rò rỉ dòng tiền có thể tối ưu</h2>
              <p className="text-xs text-muted">Gợi ý cắt giảm khi cần bù ngân sách cho các mục tiêu lớn:</p>
              <Values
                rows={data.leaks.map((leak) => [
                  categoryNames[leak.category] ?? leak.category,
                  `Có thể giảm tới ${vnd(leak.suggestedCutVnd)}/tháng`,
                ])}
              />
            </Card>
          )}

          {months.length > 0 && (
            <Card className="p-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-semibold">Thu và chi 3 tháng quan sát</h2>
                <Legend items={[{ label: "Thu", className: "bg-visor-200" }, { label: "Chi định kỳ", className: "bg-ink" }, { label: "Chi 1 lần", className: "bg-pink-400" }]} />
              </div>
              <CashflowBars months={months} />
            </Card>
          )}

          {data.categoryBreakdown && (
            <details className="rounded-card border border-line bg-white p-3">
              <summary className="cursor-pointer text-sm font-semibold">Xem chi tiết giao dịch theo nhóm</summary>
              <div className="mt-3">
                <CashflowCategories key={`${sessionId}-${data.categoryBreakdown.month}`} sessionId={sessionId} breakdown={data.categoryBreakdown} detail />
              </div>
            </details>
          )}
        </>
      )}

      <Sheet open={efOpen} onClose={() => setEfOpen(false)} label="Tùy chỉnh Quỹ khẩn cấp">
        <div className="space-y-1">
          <h2 className="text-lg font-semibold">Tùy chỉnh Quỹ khẩn cấp</h2>
          <p className="text-xs text-muted">Điều chỉnh 3 yếu tố thu nhập &amp; nghĩa vụ để tính hệ số tháng dự phòng phù hợp.</p>
        </div>
        {data && (
          <div className="space-y-3">
            <NumberField
              label="Chi tiêu thiết yếu mỗi tháng (VND)"
              value={efEssential ?? String(Math.max(1, data.expenseFixedVnd))}
              onChange={setEfEssential}
            />
            <EmergencyFactorFields
              f={efFactors}
              set={(patch) => setEfFactors((cur) => ({ ...cur, ...patch }))}
              suggestedIncomeStructure={data.volatilityFlag ? 2 : null}
            />
            <div className="rounded-field bg-visor-50 px-3 py-2 text-xs text-muted">
              Hệ số dự kiến:{" "}
              <strong className="text-ink">
                {dec(3 + [0, 1.5, 3][efFactors.incomeStructure] + efFactors.jobSearch + [0, 0.5, 3][efFactors.obligations])} tháng
              </strong>
            </div>
            <ErrorNotice error={saveEf.error} />
            <div className="flex gap-2">
              <Button type="button" onClick={() => void saveEf.submit()} disabled={saveEf.pending}>
                {saveEf.pending ? "Đang cập nhật…" : "Lưu mục tiêu quỹ"}
              </Button>
              <Button type="button" variant="ghost" fullWidth={false} className="shrink-0 px-4" onClick={() => setEfOpen(false)}>Đóng</Button>
            </div>
          </div>
        )}
      </Sheet>
    </PlannerScreen>
  );
}
