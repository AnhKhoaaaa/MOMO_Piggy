import { useState } from "react";
import { useRouter } from "next/navigation";
import { BottomBar, DesignIcon, Mascot } from "@/components/piggy";
import { Button, TextLink } from "@/components/ui/Button";
import { Card, Checkbox, KV, Notice, OptionTile } from "@/components/ui/primitives";
import { CashflowBars, Legend } from "@/components/charts";
import { ApiError } from "@/core/api/client";
import { defaultUnassessedRiskCap, newIdentifier, personas, plannerApi, productNames, type InstallmentProposal, type PlannerTrace } from "@/core/api/planner";
import { num, vnd } from "@/core/format";
import { useApi } from "@/core/useApi";
import { cn } from "@/lib/cn";
import { useQueryParam } from "@/lib/useQueryParam";
import { CashflowCategories } from "./CashflowCategories";
import { CashflowSchedule } from "./CashflowSchedule";
import { InstallmentProposalCard } from "./InstallmentProposalCard";
import {
  ErrorNotice, inputClass, MissingCashflow, NumberField, PlannerScreen, PlannerTraceDetails, readInteger,
  RequestStatus, type SessionProps, usePlannerAction, Values,
} from "./shared";

const categoryNames: Record<string, string> = {
  EXPENSE_FIXED: "Chi cố định", EXPENSE_DINING: "Ăn uống", EXPENSE_SHOPPING: "Mua sắm",
  EXPENSE_OTHER: "Chi khác", UNCATEGORIZED: "Chưa phân loại",
};

const sourceOptions = [
  { value: "csv", title: "Ví mô phỏng", subtitle: "Sao kê CSV" },
  { value: "sample", title: "Hồ sơ mẫu", subtitle: "Dữ liệu giả lập" },
  { value: "manual", title: "Tự nhập", subtitle: "3 con số" },
] as const;

const personaRoles: Record<string, [string, string, string]> = {
  minh_anh: ["M", "Mới đi làm", "Thu nhập đều, đang xây quỹ khẩn cấp."],
  tuan_kiet: ["T", "Đi làm ổn định", "Có khoản dự phòng, lập kế hoạch cho mục tiêu mới."],
  thao_vy: ["V", "Freelancer", "Thu nhập thay đổi theo tháng."],
};

export function LiveConsentScreen() {
  const [read, setRead] = useState(false);
  return <PlannerScreen title="Quyền riêng tư" subtitle="Bước 1 · Đồng ý dữ liệu" back="/app/intro"
    footer={<BottomBar><Button href={read ? "/app/data-source" : "/app/data-source?mode=manual"}>Tiếp tục</Button></BottomBar>}>
    <div className="space-y-1">
      <h2 className="text-[21px] leading-tight font-semibold">Piggy dùng dữ liệu của bạn thế nào?</h2>
      <p className="text-[13px] leading-relaxed text-muted">Bạn chọn nguồn dữ liệu trước khi Piggy bắt đầu phân tích.</p>
    </div>
    <Checkbox checked={read} onChange={setRead} className="rounded-card border border-line bg-white p-3.5">
      <span className="block text-[15px] font-semibold">Cho phép đọc lịch sử giao dịch ví mô phỏng</span>
      <dl className="mt-2 grid grid-cols-[92px_1fr] gap-1 text-xs leading-relaxed">
        <dt className="text-muted">Loại dữ liệu</dt><dd>Số tiền, ngày và nội dung giao dịch trong cửa sổ phân tích</dd>
        <dt className="text-muted">Mục đích</dt><dd>Tính thu, chi và khoản dư để lập kế hoạch</dd>
        <dt className="text-muted">Quyền của bạn</dt><dd>Xác nhận theo nguồn và có thể thu hồi tại màn chọn nguồn</dd>
      </dl>
    </Checkbox>
    <Card className="flex gap-3 border border-line">
      <span aria-hidden className="grid size-[22px] shrink-0 place-items-center rounded-full border border-visor-700 text-xs text-visor-700">i</span>
      <div className="space-y-2 text-[13px] leading-relaxed">
        <h2 className="text-[15px] font-semibold">Trò chuyện với trợ lý AI</h2>
        <p>Khi bạn gửi tin nhắn, Piggy dùng nội dung cuộc trò chuyện để hiểu mục tiêu và giải thích kết quả. Nếu bạn bật quyền phân loại bằng AI, Piggy chỉ gửi các cụm từ gợi ý danh mục từ giao dịch chưa rõ.</p>
      </div>
    </Card>
    <p className="px-3 text-[13px] leading-relaxed text-muted">Bạn có thể tiếp tục bằng ba số thu chi tự nhập. Tin nhắn trong phiên được lưu để Piggy nhớ bối cảnh.</p>
  </PlannerScreen>;
}

export function PlannerHome({ sessionId, newSession }: SessionProps & { newSession: () => void }) {
  const state = useApi(plannerApi(sessionId).state, [sessionId]);
  return (
    <PlannerScreen title="Piggy" back={null}>
      <Card tone="pink" className="flex items-center gap-3">
        <Mascot expression="happy" size={70} />
        <div><h2 className="text-lg font-semibold">Kế hoạch tài chính của bạn</h2><p className="text-sm">Thử lập mục tiêu và góp kỳ đầu trên ví mô phỏng.</p></div>
      </Card>
      <RequestStatus loading={state.loading} error={state.error} retry={state.reload} />
      {state.data ? (
        <>
          <Card>
            <h2 className="font-semibold">Số dư ví mô phỏng</h2>
            <p className="mt-2 text-2xl font-semibold">{vnd(state.data.walletBalanceVnd)}</p>
            <Values rows={state.data.buckets.map((bucket) => [productNames[bucket.productId] ?? bucket.productId, vnd(bucket.balanceVnd)])} />
          </Card>
          <Button href="/app/cash-flow">Xem dòng tiền</Button>
          {state.data.activePlan && <Button href="/app/plan" variant="secondary">Xem kế hoạch đã lưu</Button>}
          <Button onClick={newSession} variant="ghost">Bắt đầu phiên mô phỏng mới</Button>
        </>
      ) : state.data === null && <Button href="/app/intro">Bắt đầu với Piggy</Button>}
    </PlannerScreen>
  );
}

export function SourceScreen({ sessionId, switchSession }: SessionProps & { switchSession: (id: string) => void }) {
  const api = plannerApi(sessionId);
  const router = useRouter();
  const state = useApi(api.state, [sessionId]);
  const initialMode = useQueryParam("mode");
  const sampleData = useApi(api.personas);
  const [picked, setSource] = useState<(typeof sourceOptions)[number]["value"]>();
  const source = picked ?? (initialMode === "manual" ? "manual" : "sample");
  const [csv, setCsv] = useState<File>();
  const [consent, setConsent] = useState(false);
  const [aiConsent, setAiConsent] = useState(false);
  const [pickedPersona, setPersonaId] = useState<string>();
  const personaId = pickedPersona ?? state.data?.cashflowPersonaId ?? "thao_vy";
  const needsNewSession = source === "sample" && !!state.data?.hasWalletActivity && state.data.cashflowPersonaId !== personaId;
  const sourceLabel = state.data?.cashflowSource === "PERSONA"
    ? personas.find((item) => item.id === state.data?.cashflowPersonaId)?.name ?? "Hồ sơ mẫu"
    : { CSV: "Sao kê CSV", MANUAL: "Nhập tay", WALLET: "Ví mô phỏng" }[state.data?.cashflowSource ?? "MANUAL"];
  const hasManual = state.data?.cashflowSource === "MANUAL";
  const manualData = useApi(() => hasManual && source === "manual" ? api.cashflow() : Promise.resolve(null), [sessionId, hasManual, source]);
  const [manualEdits, setManualEdits] = useState<Partial<Record<"income" | "fixed" | "variable", string>>>({});
  const manualValues = {
    income: manualEdits.income ?? (manualData.data ? String(manualData.data.incomeStableVnd) : ""),
    fixed: manualEdits.fixed ?? (manualData.data ? String(manualData.data.expenseFixedVnd) : ""),
    variable: manualEdits.variable ?? (manualData.data ? String(manualData.data.expenseVarAvgVnd) : ""),
  };
  const [pickedManualStep, setManualStep] = useState<number>();
  const manualStep = pickedManualStep ?? (hasManual ? 3 : 0);
  const manualFields = [
    { key: "income", label: "Bạn thường nhận bao nhiêu mỗi tháng?", hint: "Nhập số tiền thực nhận đều đặn. Bỏ qua khoản thưởng hoặc thu nhập chỉ có một lần.", example: "12000000" },
    { key: "fixed", label: "Mỗi tháng bạn phải trả bao nhiêu?", hint: "Cộng tiền nhà, điện nước, học phí hoặc các khoản phải trả định kỳ. Nếu không có, nhập 0.", example: "4500000" },
    { key: "variable", label: "Bạn thường chi thêm bao nhiêu mỗi tháng?", hint: "Ước tính tiền ăn, đi lại và mua sắm. Bỏ qua chi phí bất thường như sửa xe. Nếu không có, nhập 0.", example: "2500000" },
  ] as const;
  const manualField = manualFields[manualStep];
  const manualValid = Object.values(manualValues).every((value) => /^\d+$/.test(value) && Number.isSafeInteger(Number(value)));
  const [revoked, setRevoked] = useState<"manual" | "choose">();
  const revokeAi = usePlannerAction(async () => {
    await api.revokeAiConsent();
    setAiConsent(false);
    state.reload();
  });
  const save = usePlannerAction(async (revoke = false) => {
    if (revoke) return api.revokeConsent();
    if (source !== "manual") {
      if (!consent) throw new Error("Hãy đồng ý phân tích giao dịch hoặc chọn tự nhập.");
      if (source === "sample") {
        const nextSession = needsNewSession ? newIdentifier() : sessionId;
        const result = await plannerApi(nextSession).configure({ consentGranted: true, personaId, aiCategorizationGranted: aiConsent });
        if (needsNewSession) switchSession(nextSession);
        return result;
      }
      if (!csv) throw new Error("Hãy chọn tệp CSV.");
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

  return (
    <PlannerScreen title="Chọn nguồn dữ liệu" back="/app/consent" footer={<BottomBar tone="canvas" className="pb-[max(30px,env(safe-area-inset-bottom))]">
      <Button form="planner-source" type="submit" disabled={state.loading || save.pending || (source !== "manual" && !consent) || (source === "csv" && !csv) ||
        (source === "manual" && (manualData.loading || !!manualData.error || (manualField ? !/^\d+$/.test(manualValues[manualField.key]) : !manualValid)))}>
        {save.pending ? "Đang xử lý…" : needsNewSession ? "Mở phiên mới với hồ sơ đã chọn"
          : source === "sample" ? `Dùng hồ sơ ${personas.find((p) => p.id === personaId)?.name}`
            : source === "manual" && manualField ? "Tiếp tục" : "Phân tích dòng tiền"}
      </Button>
    </BottomBar>}>
      <form id="planner-source" className="flex flex-col gap-3" onSubmit={async (event) => {
        event.preventDefault();
        if (source === "manual" && manualField) {
          if (/^\d+$/.test(manualValues[manualField.key]) && Number.isSafeInteger(Number(manualValues[manualField.key]))) setManualStep(manualValid ? 3 : manualStep + 1);
          return;
        }
        if (await save.submit()) router.push("/app/cash-flow");
      }}>
        {state.data?.cashflowSource && <Notice tone="info">Nguồn đang dùng · {sourceLabel}</Notice>}
        {needsNewSession && <Notice tone="info">Hồ sơ này cần phiên mô phỏng mới. Số dư và kế hoạch của phiên hiện tại sẽ không chuyển sang phiên mới.</Notice>}
        <div role="group" aria-label="Nguồn dữ liệu" className="flex gap-2">
          {sourceOptions.map(({ value, title, subtitle }) => <OptionTile key={value} outline selected={source === value}
            onClick={() => setSource(value)} label={title} sub={subtitle} className="min-h-16 rounded-field text-[13px]" />)}
        </div>
        {source !== "manual" ? (
          <>
            {source === "sample" ? <div role="group" aria-label="Hồ sơ mô phỏng" className="flex flex-col gap-2.5">
              {personas.map((persona) => {
                const [initial, role, note] = personaRoles[persona.id];
                const selected = personaId === persona.id;
                const sample = sampleData.data?.find((entry) => entry.personaId === persona.id);
                return <button key={persona.id} type="button" aria-pressed={selected} onClick={() => setPersonaId(persona.id)}
                  className={cn("flex items-start gap-3 rounded-card border bg-white p-3.5 text-left", selected ? "border-ink ring-1 ring-inset ring-ink" : "border-line")}>
                  <span className="grid size-11 shrink-0 place-items-center rounded-full bg-visor-50 font-semibold">{initial}</span>
                  <span className="min-w-0 flex-1 space-y-1"><strong className="block text-[15px]">{sample?.name ?? persona.name} · {role}</strong>
                    {sample && selected ? <span className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)] gap-x-2 text-xs leading-[1.55]">
                      <span className="text-muted">Thu nhập mẫu</span><span>{sample.monthlyIncomeVnd.map((value) => num(value / 1_000_000)).join(" · ")} triệu</span>
                      <span className="text-muted">Chi cố định mẫu</span><span>{vnd(sample.fixedExpenseVnd)}/tháng</span>
                      <span className="text-muted">Quỹ có sẵn</span><span>{vnd(sample.initialEmergencyFundVnd)}</span>
                      <span className="text-muted">Rủi ro mặc định</span><strong>Mức {defaultUnassessedRiskCap}/5</strong>
                    </span> : <span className="block text-xs leading-relaxed text-muted">{note}</span>}
                  </span>
                  <span className={cn("grid size-6 shrink-0 place-items-center rounded-full", selected ? "bg-ink" : "border-2 border-visor-200")}>
                    {selected && <DesignIcon name="check" />}
                  </span>
                </button>;
              })}
            </div> : <label className="flex flex-col gap-1.5 rounded-card bg-white p-4 text-sm font-semibold">
              Tệp sao kê CSV
              <input className={inputClass} type="file" accept=".csv,text/csv" onChange={(event) => setCsv(event.target.files?.[0])} />
              <span className="font-normal text-muted">Dùng các cột date,direction,amount_vnd,memo. Tệp chỉ dùng để phân tích thu chi.</span>
            </label>}
            <Checkbox checked={consent} onChange={(checked) => {
              setConsent(checked);
              if (!checked) setAiConsent(false);
            }} className="rounded-card bg-white p-3 text-xs leading-relaxed">
              Cho phép Piggy đọc giao dịch từ nguồn đã chọn để phân tích dòng tiền.
            </Checkbox>
            {consent && <Checkbox checked={aiConsent} onChange={setAiConsent} className="rounded-card bg-white p-3 text-xs leading-relaxed">
              Tùy chọn · Cho phép gửi các cụm từ gợi ý danh mục đến nhà cung cấp AI khi Piggy chưa phân loại được.
            </Checkbox>}
          </>
        ) : (
          <Card className="flex flex-col gap-3">
            <RequestStatus loading={manualData.loading} error={manualData.error} retry={manualData.reload} />
            {!manualData.loading && !manualData.error && (manualField ? <div key={manualField.key} className="space-y-2">
              <p className="text-xs text-muted">Bước {manualStep + 1}/3 · Nhập thu chi theo tháng</p>
              <p className="text-sm text-muted">{manualField.hint}</p>
              <NumberField label={manualField.label + " (đ)"} placeholder={`Ví dụ: ${manualField.example}`} value={manualValues[manualField.key]}
                onChange={(value) => setManualEdits((current) => ({ ...current, [manualField.key]: value }))} />
            </div> : <>
              <h2 className="font-semibold">Kiểm tra số bạn đã nhập</h2>
              {(["Thu nhập thực nhận", "Khoản phải trả định kỳ", "Chi tiêu linh hoạt"] as const).map((label, index) =>
                <div key={label} className="flex items-center justify-between gap-2 border-b border-line pb-2 text-sm">
                  <div><p className="text-muted">{label}</p><strong>{vnd(Number(manualValues[manualFields[index].key]))}</strong></div>
                  <Button variant="ghost" size="sm" type="button" aria-label={`Sửa ${label.toLowerCase()}`} onClick={() => setManualStep(index)}>Sửa</Button>
                </div>)}
            </>)}
            {manualField && manualStep > 0 && <Button variant="ghost" size="sm" type="button" onClick={() => setManualStep(manualStep - 1)}>Quay lại</Button>}
          </Card>
        )}
        <ErrorNotice error={save.error} />
      </form>
      {state.data?.aiCategorizationGranted && <Button variant="secondary" disabled={revokeAi.pending || save.pending}
        onClick={() => void revokeAi.submit()}>Thu hồi quyền phân loại bằng AI</Button>}
      <ErrorNotice error={revokeAi.error} />
      {state.data && (
        <Button variant="secondary" disabled={save.pending} onClick={async () => {
          const result = await save.submit(true);
          if (result) {
            setConsent(false);
            setAiConsent(false);
            state.reload();
            setRevoked("status" in result ? "choose" : "manual");
          }
        }}>Thu hồi quyền đọc giao dịch</Button>
      )}
      {revoked && <Notice tone="success" role="status">Đã thu hồi quyền đọc giao dịch. {revoked === "manual"
        ? "Bạn có thể tiếp tục với số thu chi đã nhập." : "Bạn có thể tự nhập thu chi để tiếp tục."}</Notice>}
    </PlannerScreen>
  );
}

export function LiveCashflowDetail(props: SessionProps) {
  return <LiveCashflowScreen {...props} detail />;
}

export function LiveCashflowScreen({ sessionId, detail = false }: SessionProps & { detail?: boolean }) {
  const api = plannerApi(sessionId);
  const cash = useApi(api.cashflow, [sessionId]);
  const [direction, setDirection] = useState<"INFLOW" | "OUTFLOW">("OUTFLOW");
  const [amount, setAmount] = useState("");
  const [memo, setMemo] = useState("");
  const [oneOff, setOneOff] = useState(true);
  const [wallet, setWallet] = useState<number>();
  const [trace, setTrace] = useState<PlannerTrace | null>();
  const [budgetReduced, setBudgetReduced] = useState(false);
  const [proposal, setProposal] = useState<InstallmentProposal | null>();
  const simulate = usePlannerAction(() => api.simulate(direction, readInteger(amount, "Số tiền", 1), memo.trim(), oneOff));
  const updateOneOff = usePlannerAction(api.updateOneOff);
  const review = usePlannerAction(api.reviewCashflow);
  const missing = cash.error instanceof ApiError && [404, 409].includes(cash.error.status);
  const data = cash.data;
  const months = (data?.categoryBreakdown?.monthlyTotals ?? []).map((month) => ({
    id: month.month, label: `Tháng ${Number(month.month.slice(5, 7))}`,
    income: month.inflowVnd, spend: month.recurringOutflowVnd, shock: month.oneOffOutflowVnd,
  }));

  return (
    <PlannerScreen title={detail ? "Cách Piggy tính dòng tiền" : "Dòng tiền của bạn"}
      back={detail ? "/app/cash-flow" : "/app/data-source"}
      footer={data && !cash.error && <BottomBar tone="canvas" className="pb-[max(30px,env(safe-area-inset-bottom))]">
        <Button href={detail ? "/app/cash-flow" : "/app/goal/chat"}>{detail ? "Quay lại dòng tiền" : "Tiếp tục đặt mục tiêu"}</Button>
      </BottomBar>}>
      {missing ? <MissingCashflow /> : <RequestStatus loading={cash.loading} error={cash.error} retry={cash.reload} />}
      {data && !cash.error && (
        <>
          {!detail && <>
            <Card tone="pink" className="space-y-2 p-4">
              <h2 className="text-sm font-semibold">Ngân sách góp tháng này</h2>
              <p className="break-words text-3xl font-semibold tnum">{data.periodBudgetVnd == null ? "—" : vnd(data.periodBudgetVnd)}</p>
              <p className="text-xs leading-relaxed text-muted">Đã tính các khoản phát sinh tháng này. Số tiền trích còn phụ thuộc vào số đã góp, số dư ví và lịch thu chi.</p>
            </Card>
            <Card className="flex items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold">Khoản dư để lập kế hoạch</h2>
                <p className="text-xs text-muted">Ước tính cho mỗi tháng về sau</p>
              </div>
              <strong className="text-right tnum">{vnd(data.safeSurplusVnd)}</strong>
            </Card>
            <Card className="space-y-2">
              <h2 className="text-sm font-semibold">Kiểm tra số liệu và lịch thu chi</h2>
              <p className="text-xs text-muted">Xem các khoản cần bạn xác nhận và cách Piggy tính từ dữ liệu hiện có.</p>
              <Button href="/app/cash-flow/detail" variant="secondary" size="sm">Xem và chỉnh dòng tiền</Button>
            </Card>
          </>}
          {!detail && months.length > 0 && <Card className="p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold">Thu và chi theo tháng</h2>
              <Legend items={[{ label: "Thu", className: "bg-visor-200" }, { label: "Chi", className: "bg-ink" }, { label: "Đột xuất", className: "bg-pink-400" }]} />
            </div>
            <CashflowBars months={months} />
          </Card>}
          {!detail && data.leaks.length > 0 && <Card>
            <h2 className="font-semibold">Khoản chi có thể giảm mỗi tháng</h2>
            <Values rows={data.leaks.map((leak) => [categoryNames[leak.category] ?? leak.category, vnd(leak.suggestedCutVnd)])} />
          </Card>}
          {detail && <>
          {data.schedule && <CashflowSchedule key={data.schedule.month} sessionId={sessionId}
            schedule={data.schedule} onSaved={cash.setData} />}
          {data.uncategorizedReviewItems.length > 0 && <Card>
            <h2 className="font-semibold">Giao dịch cần chọn nhóm</h2>
            <p className="mt-1 text-xs text-muted">Piggy đã biết số tiền. Hãy chọn nhóm cho các khoản chi còn chưa rõ.</p>
            <ul className="mt-2 space-y-2 text-sm">
              {data.uncategorizedReviewItems.map((row) => <li className="space-y-1.5 border-b border-line py-2" key={row.txId}>
                <p className="wrap-anywhere">{row.date} · {row.memo || "Thiếu nội dung"} · {vnd(row.amountVnd)}</p>
                <select aria-label={`Xếp nhóm khoản chi ${row.memo || row.date}`} value="" disabled={review.pending} className={`${inputClass} w-full`}
                  onChange={async (event) => {
                    const result = await review.submit(row.txId, event.target.value);
                    if (result) cash.setData(result);
                  }}>
                  <option value="" disabled>Chọn nhóm để xác nhận</option>
                  <option value="EXPENSE_FIXED">Chi cố định</option><option value="EXPENSE_DINING">Ăn uống</option>
                  <option value="EXPENSE_SHOPPING">Mua sắm</option><option value="EXPENSE_OTHER">Chi khác</option>
                  <option value="ONE_OFF">Chi đột xuất</option>
                </select>
              </li>)}
            </ul>
            <ErrorNotice error={review.error} />
          </Card>}
            <details className="rounded-card border border-line bg-white px-3.5 py-3">
              <summary className="cursor-pointer text-sm font-semibold">Các số dùng để tính khoản dư</summary>
              <p className="mt-2 text-xs text-muted">Piggy lấy thu nhập ước tính trừ chi cố định và chi linh hoạt. Chi một lần chỉ giảm ngân sách tháng phát sinh.</p>
              <KV label="Thu nhập chuẩn" value={vnd(data.incomeStableVnd)} note={data.volatilityFlag ? "Tính thận trọng khi thu nhập biến động" : undefined} />
              <KV label="Chi cố định" value={vnd(data.expenseFixedVnd)} />
              <KV label="Chi linh hoạt" note="Trung bình trong kỳ quan sát hoặc theo số tự nhập" value={vnd(data.expenseVarAvgVnd)} />
              <KV label="Chi đột xuất tháng này" value={vnd(data.oneOffExpenseVnd)} />
              {!!data.manualPeriodSpendingVnd && <KV label="Chi khác đã ghi trong kỳ" value={vnd(data.manualPeriodSpendingVnd)} />}
              <KV label="Quỹ khẩn cấp" value={vnd(data.emergencyFund.currentVnd)} note={`Mục tiêu ${vnd(data.emergencyFund.targetVnd)}`} last />
            </details>
            <CashflowCategories key={`${sessionId}-${data.categoryBreakdown?.month ?? "manual"}`}
              sessionId={sessionId} breakdown={data.categoryBreakdown} detail />
          {(data.oneOffItems?.length ?? 0) > 0 && <Card>
            <details>
              <summary className="cursor-pointer font-semibold">Chi một lần và chi định kỳ khác nhau thế nào?</summary>
              <p className="my-2 text-sm"><strong>Chi một lần</strong> như sửa xe đột xuất chỉ làm giảm ngân sách tháng phát sinh.</p>
              <p className="my-2 text-sm"><strong>Chi cố định hằng tháng</strong> như tiền thuê nhà được tính vào mức chi dùng để lập kế hoạch lâu dài.</p>
              <details className="mt-3 rounded-field border border-line p-3">
              <summary className="cursor-pointer text-sm font-semibold">Sửa nhãn nếu Piggy tính sai</summary>
              <p className="my-2 text-xs text-muted">Danh sách này gồm cả chi bình thường. Chỉ đổi nhãn khi bạn biết khoản đó phát sinh một lần, hoặc đã bị đánh dấu nhầm.</p>
              <ul className="mt-2 divide-y divide-line">
                {data.oneOffItems.map((item) => <li key={item.txId} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                  <span className="wrap-anywhere">{item.date} · {item.memo || "Thiếu nội dung"} · {vnd(item.amountVnd)}
                    {item.oneOff && <span className="block text-muted">Chi một lần</span>}
                  </span>
                  <Button size="sm" variant="ghost" disabled={updateOneOff.pending} onClick={async () => {
                    const result = await updateOneOff.submit(item.txId, !item.oneOff);
                    if (result) cash.setData(result);
                  }}>{item.oneOff ? "Bỏ đánh dấu" : "Đánh dấu chi một lần"}</Button>
                </li>)}
              </ul>
              <ErrorNotice error={updateOneOff.error} />
              </details>
            </details>
          </Card>}
          </>}
          {!detail && <Button href="/app/emergency/essentials" variant="secondary">Đánh giá quỹ khẩn cấp</Button>}
          {detail && <TextLink href={data.categoryBreakdown ? "/app/data-source" : "/app/data-source?mode=manual"}>{data.categoryBreakdown ? "Đổi nguồn dữ liệu" : "Sửa số thu chi đã nhập"}</TextLink>}
          {!detail && <details className="rounded-card border border-line bg-white p-4">
            <summary className="cursor-pointer text-sm font-semibold">Thử ghi giao dịch mô phỏng</summary>
            <form className="mt-3 flex flex-col gap-3" onSubmit={async (event) => {
              event.preventDefault();
              const result = await simulate.submit();
              if (result) {
                setBudgetReduced((result.updatedCashflow.periodBudgetVnd ?? 0) < (data.periodBudgetVnd ?? 0));
                cash.setData(result.updatedCashflow);
                setWallet(result.newWalletBalanceVnd);
                setTrace(result.trace);
                setProposal(result.installmentProposal);
                setAmount("");
              }
            }}>
              <label className="flex flex-col gap-1.5 text-sm font-semibold">Loại giao dịch
                <select className={inputClass} value={direction} onChange={(event) => setDirection(event.target.value === "INFLOW" ? "INFLOW" : "OUTFLOW")}>
                  <option value="OUTFLOW">Chi ra</option><option value="INFLOW">Nạp tiền thử</option>
                </select>
              </label>
              <NumberField label="Số tiền giao dịch (VND)" value={amount} onChange={setAmount} />
              <label className="flex flex-col gap-1.5 text-sm font-semibold">Nội dung (tùy chọn)
                <input className={inputClass} value={memo} onChange={(event) => setMemo(event.target.value)} />
              </label>
              {direction === "OUTFLOW" && <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={oneOff} onChange={(event) => setOneOff(event.target.checked)} />
                Chi một lần trong kỳ này
              </label>}
              <ErrorNotice error={simulate.error} />
              <Button variant="secondary" type="submit" disabled={simulate.pending || !amount}>
                {simulate.pending ? "Đang ghi giao dịch…" : "Ghi giao dịch mô phỏng"}
              </Button>
              {wallet !== undefined && <Notice tone="success" role="status">Đã ghi giao dịch. Số dư ví {vnd(wallet)}.</Notice>}
              {budgetReduced && !proposal && <>
                <Notice tone="info">Ngân sách góp kỳ này đã giảm. Hãy kiểm tra mức góp kỳ này trước khi tạo phiếu.</Notice>
                <Button href="/app/plan" size="sm" variant="secondary">Kiểm tra kế hoạch</Button>
              </>}
              <PlannerTraceDetails trace={trace} />
            </form>
          </details>}
          {proposal && <InstallmentProposalCard proposal={proposal} />}
        </>
      )}
    </PlannerScreen>
  );
}
