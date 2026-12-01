import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Mascot } from "@/components/piggy";
import { Button } from "@/components/ui/Button";
import { Card, Notice } from "@/components/ui/primitives";
import { ApiError } from "@/core/api/client";
import { personas, plannerApi, productNames, type PlanReview } from "@/core/api/planner";
import { vnd } from "@/core/format";
import { useApi } from "@/core/useApi";
import {
  ErrorNotice, inputClass, MissingCashflow, NumberField, PlannerScreen, readInteger,
  RequestStatus, type SessionProps, usePlannerAction, Values,
} from "./shared";

import { PlanReviewCard } from "./PlanReviewCard";

const categoryNames: Record<string, string> = {
  EXPENSE_FIXED: "Chi cố định", EXPENSE_DINING: "Ăn uống", EXPENSE_SHOPPING: "Mua sắm",
  EXPENSE_OTHER: "Chi khác", UNCATEGORIZED: "Chưa phân loại",
};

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

export function SourceScreen({ sessionId }: SessionProps) {
  const api = plannerApi(sessionId);
  const router = useRouter();
  const state = useApi(api.state, [sessionId]);
  const [source, setSource] = useState<"sample" | "manual" | "csv">("sample");
  const [csv, setCsv] = useState<File>();
  const [consent, setConsent] = useState(false);
  const [personaId, setPersonaId] = useState(personas[0].id);
  const [income, setIncome] = useState("");
  const [fixed, setFixed] = useState("");
  const [variable, setVariable] = useState("");
  const [revoked, setRevoked] = useState<"manual" | "choose">();
  const save = usePlannerAction(async (revoke = false) => {
    if (revoke) return api.revokeConsent();
    if (source !== "manual") {
      if (!consent) throw new Error("Hãy đồng ý phân tích giao dịch hoặc chọn tự nhập.");
      if (source === "sample") return api.configure({ consentGranted: true, personaId });
      if (!csv) throw new Error("Hãy chọn tệp CSV.");
      return api.importCsv(await csv.text());
    }
    return api.configure({
      consentGranted: consent,
      manualCashflow: {
        incomeStableVnd: readInteger(income, "Thu nhập"),
        expenseFixedVnd: readInteger(fixed, "Chi cố định"),
        expenseVarAvgVnd: readInteger(variable, "Chi biến đổi"),
      },
    });
  });

  return (
    <PlannerScreen title="Nguồn dữ liệu thu chi">
      <form className="flex flex-col gap-3" onSubmit={async (event) => {
        event.preventDefault();
        if (await save.submit()) router.push("/app/cash-flow");
      }}>
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-2 font-semibold">Bạn muốn dùng dữ liệu nào?</legend>
          <label className="flex gap-2 text-sm"><input type="radio" name="source" checked={source === "sample"} onChange={() => { setSource("sample"); setConsent(false); }} /> Hồ sơ mô phỏng</label>
          <label className="flex gap-2 text-sm"><input type="radio" name="source" checked={source === "csv"} onChange={() => { setSource("csv"); setConsent(false); }} /> Tải sao kê CSV</label>
          <label className="flex gap-2 text-sm"><input type="radio" name="source" checked={source === "manual"} onChange={() => { setSource("manual"); setConsent(false); }} /> Tự nhập thu chi hàng tháng</label>
        </fieldset>
        {source !== "manual" ? (
          <>
            {source === "sample" ? <label className="flex flex-col gap-1.5 text-sm font-semibold">Hồ sơ mô phỏng
              <select value={personaId} onChange={(event) => setPersonaId(event.target.value)} className={inputClass}>
                {personas.map((persona) => <option key={persona.id} value={persona.id}>{persona.name}</option>)}
              </select>
            </label> : <label className="flex flex-col gap-1.5 text-sm font-semibold">
              Tệp sao kê CSV
              <input className={inputClass} type="file" accept=".csv,text/csv" onChange={(event) => setCsv(event.target.files?.[0])} />
              <span className="font-normal text-muted">Dùng các cột date,direction,amount_vnd,memo. Tệp chỉ dùng để phân tích thu chi.</span>
            </label>}
            <label className="flex items-start gap-2 rounded-card bg-white p-3 text-sm">
              <input type="checkbox" className="mt-1" checked={consent} onChange={(event) => setConsent(event.target.checked)} />
              Cho phép Piggy đọc giao dịch từ nguồn đã chọn để phân tích thu chi và lập kế hoạch.
            </label>
          </>
        ) : (
          <>
            <NumberField label="Thu nhập ổn định (VND/tháng)" value={income} onChange={setIncome} />
            <NumberField label="Chi cố định (VND/tháng)" value={fixed} onChange={setFixed} />
            <NumberField label="Chi biến đổi (VND/tháng)" value={variable} onChange={setVariable} />
            <label className="flex items-start gap-2 rounded-card bg-white p-3 text-sm">
              <input type="checkbox" className="mt-1" checked={consent} onChange={(event) => setConsent(event.target.checked)} />
              Dùng số dư quỹ mô phỏng đã có để tính phần dự phòng. Thu chi vẫn lấy từ số tôi nhập; nếu không chọn, hệ thống không đọc số dư quỹ.
            </label>
          </>
        )}
        <ErrorNotice error={save.error} />
        <Button type="submit" disabled={save.pending || (source !== "manual" && !consent) || (source === "csv" && !csv)}>
          {save.pending ? "Đang xử lý…" : "Phân tích dòng tiền"}
        </Button>
      </form>
      {state.data && (
        <Button variant="secondary" disabled={save.pending} onClick={async () => {
          const result = await save.submit(true);
          if (result) {
            setConsent(false);
            setRevoked("status" in result ? "choose" : "manual");
          }
        }}>Thu hồi quyền đọc giao dịch</Button>
      )}
      {revoked && <Notice tone="success" role="status">Đã thu hồi quyền đọc giao dịch. {revoked === "manual"
        ? "Bạn có thể tiếp tục với số thu chi đã nhập." : "Bạn có thể tự nhập thu chi để tiếp tục."}</Notice>}
    </PlannerScreen>
  );
}

export function LiveCashflowScreen({ sessionId }: SessionProps) {
  const api = plannerApi(sessionId);
  const cash = useApi(api.cashflow, [sessionId]);
  const state = useApi(api.state, [sessionId]);
  const [protectedIds, setProtectedIds] = useState<string[]>();
  const [review, setReview] = useState<PlanReview | null>();
  const [direction, setDirection] = useState<"INFLOW" | "OUTFLOW">("OUTFLOW");
  const [amount, setAmount] = useState("");
  const [memo, setMemo] = useState("");
  const [oneOff, setOneOff] = useState(false);
  const [treatment, setTreatment] = useState<{ txId: string; oneOff: boolean }>();
  const pendingTransaction = useRef<{ fingerprint: string; id: string } | null>(null);
  const classify = usePlannerAction((selected: { txId: string; oneOff: boolean }) => api.classifyExpense(selected.txId, selected.oneOff, protectedIds));
  const [wallet, setWallet] = useState<number>();
  const [alertText, setAlertText] = useState<string>();
  const simulate = usePlannerAction(() => {
    const value = readInteger(amount, "Số tiền", 1);
    const once = direction === "OUTFLOW" && oneOff;
    const fingerprint = JSON.stringify([direction, value, memo.trim(), protectedIds, once]);
    if (pendingTransaction.current?.fingerprint !== fingerprint) {
      pendingTransaction.current = { fingerprint, id: crypto.randomUUID() };
    }
    return api.simulate(direction, value, memo.trim(), protectedIds, once, pendingTransaction.current.id);
  });
  const missing = cash.error instanceof ApiError && [404, 409].includes(cash.error.status);
  const data = cash.data;
  const selectedExpense = data?.expenseTransactions?.find((row) => row.txId === treatment?.txId);

  return (
    <PlannerScreen title="Dòng tiền">
      {missing ? <MissingCashflow /> : <RequestStatus loading={cash.loading} error={cash.error} retry={cash.reload} />}
      {data && !cash.error && (
        <>
          <Card tone="pink">
            <h2 className="font-semibold">Tiền nhàn rỗi an toàn tháng này</h2>
            <p className="mt-1 text-2xl font-semibold">{vnd(data.safeSurplusVnd)}</p>
          </Card>
          <Card>
            <Values rows={[
              ["Thu nhập ổn định", vnd(data.incomeStableVnd)],
              ["Chi cố định", vnd(data.expenseFixedVnd)],
              ["Chi biến đổi trung bình", vnd(data.expenseVarAvgVnd)],
              ["Chi một lần trong tháng đã xác nhận", vnd(data.oneOffExpenseVnd ?? 0)],
              ["Khoản dư theo thu chi định kỳ", vnd(data.regularSafeSurplusVnd ?? data.safeSurplusVnd)],
              ["Quỹ khẩn cấp ghi nhận", vnd(data.emergencyFund.currentVnd)],
              ["Mục tiêu quỹ khẩn cấp", vnd(data.emergencyFund.targetVnd)],
            ]} />
            {data.volatilityFlag && <Notice>Thu nhập biến động. Piggy dùng mức thu nhập thận trọng để tính khoản dư.</Notice>}
          </Card>
          {data.leaks.length > 0 && <Card>
            <h2 className="font-semibold">Khoản chi có thể giảm mỗi tháng</h2>
            <Values rows={data.leaks.map((leak) => [categoryNames[leak.category] ?? leak.category, vnd(leak.suggestedCutVnd)])} />
          </Card>}
          {data.uncategorizedReviewItems.length > 0 && <Card>
            <h2 className="font-semibold">Giao dịch cần xem lại</h2>
            <ul className="mt-2 space-y-2 text-sm">
              {data.uncategorizedReviewItems.map((row) => <li key={row.txId}>{row.date} · {row.memo || "Thiếu nội dung"} · {vnd(row.amountVnd)}</li>)}
            </ul>
          </Card>}
          {data.sourceKind === "HISTORY" && (data.expenseTransactions?.length ?? 0) > 0 && <Card>
            <h2 className="font-semibold">Xác nhận khoản chi một lần trong lịch sử</h2>
            <p className="mt-2 text-sm">Chọn đúng giao dịch đã có. Khoản chi một lần được loại khỏi chi định kỳ và chỉ trừ vào tháng phát sinh. Phân loại lại không trừ tiền ví.</p>
            <ul className="mt-3 max-h-80 space-y-3 overflow-y-auto text-sm">
              {data.expenseTransactions?.map((row) => <li key={row.txId} className="border-t border-gray-100 pt-2">
                <p>{row.date} · {row.memo || "Thiếu nội dung"} · {vnd(row.amountVnd)}</p>
                <p>{row.oneOff ? "Đã xác nhận: chi một lần" : (categoryNames[row.category] ?? row.category)}</p>
                <Button size="sm" variant="secondary" disabled={classify.pending} onClick={() => setTreatment({ txId: row.txId, oneOff: !row.oneOff })}>
                  {row.oneOff ? "Đưa lại vào chi định kỳ" : "Đánh dấu chi một lần"}
                </Button>
              </li>)}
            </ul>
            {treatment && <div className="mt-3 flex flex-col gap-2" role="group" aria-label="Xác nhận phân loại giao dịch">
              <p className="text-sm">{selectedExpense?.date} · {selectedExpense?.memo || "Giao dịch đã chọn"} · {vnd(selectedExpense?.amountVnd ?? 0)}: xác nhận {treatment.oneOff ? "chỉ phát sinh một lần" : "tính vào chi định kỳ"}? Việc này chỉ tính lại phương án, chưa thay kế hoạch đã lưu.</p>
              <Button disabled={classify.pending} onClick={async () => {
                const result = await classify.submit(treatment);
                if (result) {
                  cash.setData(result.updatedCashflow); setReview(result.planReview); setAlertText(result.agentAlert);
                  setTreatment(undefined); state.reload();
                }
              }}>{classify.pending ? "Đang tính lại…" : "Xác nhận phân loại giao dịch này"}</Button>
              <Button variant="secondary" disabled={classify.pending} onClick={() => setTreatment(undefined)}>Hủy</Button>
            </div>}
            <ErrorNotice error={classify.error} />
          </Card>}
          {alertText && <Notice role="status">{alertText}</Notice>}
          <Button href="/app/goal/chat">Tiếp tục đặt mục tiêu</Button>
          <Button href="/app/emergency/fund" variant="secondary">Đánh giá quỹ khẩn cấp</Button>
          <Button href="/app/data-source" variant="secondary">Đổi nguồn hoặc sửa số nhập tay</Button>
          <Card>
            <form className="flex flex-col gap-3" onSubmit={async (event) => {
              event.preventDefault();
              const result = await simulate.submit();
              if (result) {
                cash.setData(result.updatedCashflow);
                setWallet(result.newWalletBalanceVnd);
                setReview(result.planReview);
                setAlertText(result.agentAlert);
                state.reload();
                setAmount("");
                pendingTransaction.current = null;
              }
            }}>
              <h2 className="font-semibold">Ghi giao dịch vào ví mô phỏng</h2>
              <label className="flex flex-col gap-1.5 text-sm font-semibold">Loại giao dịch
                <select className={inputClass} value={direction} onChange={(event) => setDirection(event.target.value === "INFLOW" ? "INFLOW" : "OUTFLOW")}>
                  <option value="OUTFLOW">Chi ra</option><option value="INFLOW">Nạp tiền thử</option>
                </select>
              </label>
              {state.data?.activePlan && <fieldset className="flex flex-col gap-2 text-sm">
                <legend className="font-semibold">Mục tiêu cần giữ nguyên số tiền và thời hạn</legend>
                {state.data.activePlan.goals.map((goal) => <label key={goal.goalId} className="flex items-center gap-2">
                  <input type="checkbox" checked={(protectedIds ?? state.data?.protectedGoalIds ?? []).includes(goal.goalId)} onChange={(event) => {
                    const previous = protectedIds ?? state.data?.protectedGoalIds ?? [];
                    setProtectedIds(event.target.checked ? [...previous, goal.goalId] : previous.filter((id) => id !== goal.goalId));
                  }} />{goal.title}
                </label>)}
              </fieldset>}
              {direction === "OUTFLOW" && data.sourceKind === "HISTORY" && <label className="flex items-start gap-2 text-sm">
                <input type="checkbox" checked={oneOff} onChange={(event) => setOneOff(event.target.checked)} />
                Khoản chi này chỉ phát sinh một lần, không đưa vào chi định kỳ
              </label>}
              <NumberField label="Số tiền giao dịch (VND)" value={amount} onChange={setAmount} />
              <label className="flex flex-col gap-1.5 text-sm font-semibold">Nội dung (tùy chọn)
                <input className={inputClass} value={memo} onChange={(event) => setMemo(event.target.value)} />
              </label>
              <ErrorNotice error={simulate.error} />
              <Button variant="secondary" type="submit" disabled={simulate.pending || !amount}>
                {simulate.pending ? "Đang ghi giao dịch…" : "Ghi giao dịch mô phỏng"}
              </Button>
              {wallet !== undefined && <Notice tone="success" role="status">Số dư ví mô phỏng: {vnd(wallet)}.</Notice>}
            </form>
          </Card>
          {(review ?? state.data?.planReview) && <PlanReviewCard key={(review ?? state.data?.planReview)?.reviewId} review={(review ?? state.data?.planReview)!} sessionId={sessionId} onSaved={() => { setReview(null); state.reload(); }} />}
        </>
      )}
    </PlannerScreen>
  );
}
