import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card, Notice } from "@/components/ui/primitives";
import { plannerApi, productNames, type Draft } from "@/core/api/planner";
import { vnd } from "@/core/format";
import { useApi } from "@/core/useApi";
import { ErrorNotice, PlannerScreen, RequestStatus, type SessionProps, usePlannerAction, Values } from "./shared";

export function LiveDebitScreen({ sessionId }: SessionProps) {
  const api = plannerApi(sessionId);
  const state = useApi(api.state, [sessionId]);
  const active = state.data?.activePlan;
  const draftKey = `piggy.planner.draft:${sessionId}`;
  const stored = useApi(async () => {
    const entry = sessionStorage.getItem(draftKey);
    return entry ? JSON.parse(entry) as Draft : null;
  }, [draftKey]);
  const [receipt, setReceipt] = useState<Awaited<ReturnType<typeof api.execute>>>();
  const draft = stored.data && active?.planId === stored.data.planId && active.version === stored.data.planVersion ? stored.data : null;
  const prepare = usePlannerAction(api.draft);
  const execute = usePlannerAction(api.execute);
  const busy = prepare.pending || execute.pending;
  const wallet = state.data?.walletBalanceVnd;
  const enough = draft != null && wallet !== undefined && wallet >= draft.totalVnd;
  const canPrepare = active?.status === "DRAFT" && active.simulation.plannedMonthlyVnd > 0;

  return (
    <PlannerScreen title="Phiếu góp kỳ đầu" back="/app/plan">
      <RequestStatus loading={state.loading || stored.loading} error={state.error ?? stored.error} retry={() => { state.reload(); stored.reload(); }} />
      {!state.loading && !state.error && !active && <Notice tone="info">Hãy lưu kế hoạch trước khi tạo phiếu góp.</Notice>}
      {active?.status === "DRAFT" && !canPrepare && <Notice tone="info">Kế hoạch hiện có mức góp 0 ₫. Xem lại kế hoạch trước khi tạo phiếu góp.</Notice>}
      {canPrepare && !draft && !stored.loading && !state.loading && !state.error && (
        <Button disabled={busy} onClick={async () => {
          const result = await prepare.submit(active.planId);
          if (result) {
            sessionStorage.setItem(draftKey, JSON.stringify(result));
            stored.setData(result);
            state.reload();
          }
        }}>{prepare.pending ? "Đang tạo phiếu…" : "Tạo phiếu góp kỳ đầu"}</Button>
      )}
      {draft && active?.status === "DRAFT" && !receipt && <Card className="flex flex-col gap-3">
        <h2 className="font-semibold">Xem lại phiếu góp · Kế hoạch v{draft.planVersion}</h2>
        <Values rows={[
          ...draft.transfers.map(({ productId, amountVnd }): [string, string] => [productNames[productId] ?? productId, vnd(amountVnd)]),
          ["Tổng trích từ ví mô phỏng", vnd(draft.totalVnd)],
          ...(wallet !== undefined ? [["Số dư ví trước khi góp", vnd(wallet)] as [string, string]] : []),
          ...(enough ? [["Số dư dự kiến sau khi góp", vnd(wallet - draft.totalVnd)] as [string, string]] : []),
        ]} />
        {!enough && wallet !== undefined && <Notice>Số dư ví chưa đủ. Có thể nạp tiền thử từ màn dòng tiền.</Notice>}
        <Button disabled={busy || state.loading || !!state.error || !enough} onClick={async () => {
          const result = await execute.submit(draft);
          if (result) setReceipt(result);
          state.reload();
        }}>{execute.pending ? "Đang kiểm tra kết quả…" : `Xác nhận trích ${vnd(draft.totalVnd)} từ ví mô phỏng`}</Button>
        <Button variant="ghost" disabled={busy} onClick={() => {
          sessionStorage.removeItem(draftKey);
          stored.setData(null);
        }}>Bỏ phiếu đang xem</Button>
      </Card>}
      <ErrorNotice error={prepare.error ?? execute.error} />
      {receipt ? <Card className="flex flex-col gap-2">
        <h2 className="font-semibold" role="status">Đã góp kỳ đầu trên ví mô phỏng</h2>
        <Values rows={[
          ["Đã chuyển", vnd(receipt.debitedWalletVnd)],
          ["Số dư ví sau khi góp", vnd(receipt.newWalletBalanceVnd)],
          ...receipt.updatedBuckets.map(({ productId, balanceVnd }): [string, string] => [productNames[productId] ?? productId, vnd(balanceVnd)]),
        ]} />
        <ul className="space-y-1 text-xs text-muted">
          {receipt.transactions.map(({ transactionId, productId }) => <li className="break-all" key={transactionId}>{productNames[productId] ?? productId} · {transactionId}</li>)}
        </ul>
      </Card> : active?.status === "EXECUTED" && <>
        <Notice tone="success">Kế hoạch này đã góp kỳ đầu trên ví mô phỏng.</Notice>
        {draft && <Button variant="secondary" disabled={busy} onClick={async () => {
          const result = await execute.submit(draft);
          if (result) setReceipt(result);
        }}>Tải lại biên nhận</Button>}
      </>}
      <Button href="/app/cash-flow" variant="secondary">Về dòng tiền</Button>
    </PlannerScreen>
  );
}
