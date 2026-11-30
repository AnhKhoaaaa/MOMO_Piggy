import { useState } from "react";
import { useRouter } from "next/navigation";
import { Mascot } from "@/components/piggy";
import { Button } from "@/components/ui/Button";
import { Card, Notice } from "@/components/ui/primitives";
import { ApiError } from "@/core/api/client";
import { personas, plannerApi, productNames } from "@/core/api/planner";
import { vnd } from "@/core/format";
import { useApi } from "@/core/useApi";
import {
  ErrorNotice, inputClass, MissingCashflow, NumberField, PlannerScreen, readInteger,
  RequestStatus, type SessionProps, usePlannerAction, Values,
} from "./shared";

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
      consentGranted: false,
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
          <label className="flex gap-2 text-sm"><input type="radio" name="source" checked={source === "sample"} onChange={() => setSource("sample")} /> Hồ sơ mô phỏng</label>
          <label className="flex gap-2 text-sm"><input type="radio" name="source" checked={source === "csv"} onChange={() => setSource("csv")} /> Tải sao kê CSV</label>
          <label className="flex gap-2 text-sm"><input type="radio" name="source" checked={source === "manual"} onChange={() => setSource("manual")} /> Tự nhập thu chi hàng tháng</label>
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
  const [direction, setDirection] = useState<"INFLOW" | "OUTFLOW">("OUTFLOW");
  const [amount, setAmount] = useState("");
  const [memo, setMemo] = useState("");
  const [wallet, setWallet] = useState<number>();
  const simulate = usePlannerAction(() => api.simulate(direction, readInteger(amount, "Số tiền", 1), memo.trim()));
  const missing = cash.error instanceof ApiError && [404, 409].includes(cash.error.status);
  const data = cash.data;

  return (
    <PlannerScreen title="Dòng tiền">
      {missing ? <MissingCashflow /> : <RequestStatus loading={cash.loading} error={cash.error} retry={cash.reload} />}
      {data && !cash.error && (
        <>
          <Card tone="pink">
            <h2 className="font-semibold">Tiền nhàn rỗi an toàn mỗi tháng</h2>
            <p className="mt-1 text-2xl font-semibold">{vnd(data.safeSurplusVnd)}</p>
          </Card>
          <Card>
            <Values rows={[
              ["Thu nhập ổn định", vnd(data.incomeStableVnd)],
              ["Chi cố định", vnd(data.expenseFixedVnd)],
              ["Chi biến đổi trung bình", vnd(data.expenseVarAvgVnd)],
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
                setAmount("");
              }
            }}>
              <h2 className="font-semibold">Ghi giao dịch vào ví mô phỏng</h2>
              <label className="flex flex-col gap-1.5 text-sm font-semibold">Loại giao dịch
                <select className={inputClass} value={direction} onChange={(event) => setDirection(event.target.value === "INFLOW" ? "INFLOW" : "OUTFLOW")}>
                  <option value="OUTFLOW">Chi ra</option><option value="INFLOW">Nạp tiền thử</option>
                </select>
              </label>
              <NumberField label="Số tiền giao dịch (VND)" value={amount} onChange={setAmount} />
              <label className="flex flex-col gap-1.5 text-sm font-semibold">Nội dung (tùy chọn)
                <input className={inputClass} value={memo} onChange={(event) => setMemo(event.target.value)} />
              </label>
              <ErrorNotice error={simulate.error} />
              <Button variant="secondary" type="submit" disabled={simulate.pending || !amount}>
                {simulate.pending ? "Đang ghi giao dịch…" : "Ghi giao dịch mô phỏng"}
              </Button>
              {wallet !== undefined && <Notice tone="success" role="status">Đã ghi giao dịch. Số dư ví {vnd(wallet)}. Hãy tính lại kế hoạch nếu khoản dư thay đổi.</Notice>}
            </form>
          </Card>
        </>
      )}
    </PlannerScreen>
  );
}
