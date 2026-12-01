import { useState } from "react";
import { BottomBar, Eyebrow, Mascot, ResultHero, SimFooter } from "@/components/piggy";
import { Button } from "@/components/ui/Button";
import { Card, KV, Notice, Sheet } from "@/components/ui/primitives";
import { ApiError } from "@/core/api/client";
import { plannerApi, productNames, type Draft, type WithdrawalCapacity } from "@/core/api/planner";
import { vnd } from "@/core/format";
import { useApi } from "@/core/useApi";
import { useQueryParam } from "@/lib/useQueryParam";
import { InstallmentProposalCard } from "./InstallmentProposalCard";
import { ErrorNotice, PlannerScreen, PlannerTraceDetails, RequestStatus, type SessionProps, usePlannerAction, Values } from "./shared";

const authMethods: Record<string, string> = {
  PIN_OR_DEVICE_BIOMETRIC: "PIN hoặc sinh trắc học thiết bị",
  PIN: "PIN",
  SMART_OTP: "Smart OTP",
  BIOMETRIC_CCCD_VNEID: "Sinh trắc học CCCD/VNeID",
};

const displayDate = (isoDate: string) => isoDate.split("-").reverse().join("/");

function WithdrawalSummary({ capacity, planned, wallet }: {
  capacity: WithdrawalCapacity;
  planned: number;
  wallet: number;
}) {
  const { availableNowVnd, remainingMonthlyVnd, scheduleLimitVnd, limitingDate, bills, baselineShortfallVnd } = capacity;
  const dueDate = limitingDate && displayDate(limitingDate);
  return <Card className="flex flex-col gap-3">
    <Values rows={[
      ["Có thể trích ngay", vnd(availableNowVnd)],
      ["Ngân sách góp còn lại trong tháng", vnd(remainingMonthlyVnd)],
      ["Mức góp theo kế hoạch", vnd(planned)],
    ]} />
    {capacity.confirmedItemCount === 0 && <p className="text-sm text-muted">
      Lịch tháng này chưa có khoản xác nhận. Số trên dựa vào số dư ví và ngân sách góp còn lại.
    </p>}
    {dueDate && planned > scheduleLimitVnd && <Notice tone="info">
      {baselineShortfallVnd > 0 && <p>Ngay cả khi chưa góp, dự kiến thiếu {vnd(baselineShortfallVnd)} vào ngày {dueDate}.</p>}
      <p>Nếu trích {vnd(planned)}, dự kiến thiếu {vnd(baselineShortfallVnd + planned - scheduleLimitVnd)} vào ngày {dueDate} khi đến lượt trả:</p>
      <ul className="mt-2 space-y-1">
        {bills.map((bill, index) => <li key={index}>{bill.name} · {vnd(bill.amountVnd)} · hạn {displayDate(bill.dueDate)}</li>)}
      </ul>
    </Notice>}
    {planned > remainingMonthlyVnd && <Notice tone="info">Mức góp của phiếu vượt ngân sách còn lại trong tháng.</Notice>}
    {planned > wallet && <Notice tone="info">Số dư ví hiện tại chưa đủ cho mức góp theo kế hoạch.</Notice>}
    {planned > availableNowVnd && <div className="flex flex-wrap gap-2">
      <Button href="/app/cash-flow" variant="secondary" size="sm">Kiểm tra lịch thu chi</Button>
      <Button href="/app/plan" variant="secondary" size="sm">Chỉnh mức góp</Button>
    </div>}
  </Card>;
}

export function LiveDebitShortage(props: SessionProps) {
  return <LiveDebitScreen {...props} showShortage />;
}

export function LiveDebitScreen({ sessionId, showShortage = false }: SessionProps & { showShortage?: boolean }) {
  const api = plannerApi(sessionId);
  const state = useApi(() => api.state(true), [sessionId]);
  const active = state.data?.activePlan;
  const proposalId = useQueryParam("proposal");
  const pending = state.data?.installmentProposal;
  const proposal = proposalId && pending?.proposalId === proposalId ? pending : undefined;
  const draftKey = `piggy.planner.draft:${sessionId}`;
  const stored = useApi(async () => {
    const entry = sessionStorage.getItem(draftKey);
    return entry ? JSON.parse(entry) as Draft : null;
  }, [draftKey]);
  const [receipt, setReceipt] = useState<Awaited<ReturnType<typeof api.execute>>>();
  const [shortageOpen, setShortageOpen] = useState(showShortage);
  const [conflict, setConflict] = useState<{ planId: string; message: string }>();
  const draft = stored.data && active?.planId === stored.data.planId && active.version === stored.data.planVersion
    && (!proposalId || stored.data.proposalId === proposalId) ? stored.data : null;
  const authDraft = draft && active?.status === "DRAFT" && !receipt ? draft : null;
  const auth = useApi(() => authDraft ? api.authPolicy(authDraft) : Promise.resolve(null), [authDraft?.draftId]);

  function clearDraft() {
    sessionStorage.removeItem(draftKey);
    stored.setData(null);
  }

  async function withConflictRecovery<T>(planId: string, action: () => Promise<T>): Promise<T> {
    try {
      return await action();
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        const scheduleChanged = error.body !== null && typeof error.body === "object"
          && "code" in error.body && error.body.code === "WITHDRAWAL_SCHEDULE";
        if (!scheduleChanged) {
          clearDraft();
          setConflict({ planId, message: error.message });
        }
        state.reload();
      }
      throw error;
    }
  }

  const prepare = usePlannerAction((planId: string) => withConflictRecovery(planId, () => api.draft(planId, proposal?.proposalId)));
  const execute = usePlannerAction((input: Draft) => withConflictRecovery(input.planId, () => api.execute(input)));
  const busy = prepare.pending || execute.pending;
  const wallet = state.data?.walletBalanceVnd;
  const capacity = state.data?.withdrawalCapacity;
  const planned = draft?.totalVnd ?? proposal?.proposedTotalVnd ?? (proposalId ? 0 : active?.simulation.plannedMonthlyVnd ?? 0);
  const withinCapacity = capacity != null && planned <= capacity.availableNowVnd;
  const enough = draft != null && wallet !== undefined && wallet >= draft.totalVnd;
  const blocked = conflict && (state.loading || !active || conflict.planId === active.planId) ? conflict : undefined;
  const canPrepare = active?.status === "DRAFT" && planned > 0 && withinCapacity && !blocked;
  const awaitingConfirmation = draft && active?.status === "DRAFT" && !receipt;
  const shortfall = capacity && active?.status === "DRAFT" ? Math.max(0, planned - capacity.availableNowVnd) : 0;

  return (
    <PlannerScreen title={awaitingConfirmation ? "Phiếu chờ xác nhận" : "Phiếu góp kỳ đầu"}
      subtitle={active ? `Kế hoạch v${active.version} · Kỳ 1` : undefined} back="/app/plan"
      footer={awaitingConfirmation ? <BottomBar>
        <Button disabled={busy || state.loading || !!state.error || auth.loading || !enough || !withinCapacity} onClick={async () => {
          const result = await execute.submit(draft);
          if (result) setReceipt(result);
          state.reload();
        }}>{execute.pending ? "Đang kiểm tra kết quả…" : `Xác nhận trích ${vnd(draft.totalVnd)}`}</Button>
        <Button variant="ghost" disabled={busy} onClick={clearDraft}>Hủy phiếu</Button>
      </BottomBar> : undefined}>
      <RequestStatus loading={(state.loading && !state.data) || (stored.loading && !stored.data)}
        error={state.error ?? stored.error} retry={() => { state.reload(); stored.reload(); }} />
      {!state.loading && !state.error && !active && <Notice tone="info">Hãy lưu kế hoạch trước khi tạo phiếu góp.</Notice>}
      {proposal && !receipt && <InstallmentProposalCard proposal={proposal} showLink={false} />}
      {!state.loading && proposalId && !proposal && !draft && <Notice tone="info">
        Đề xuất đã thay đổi hoặc hết hiệu lực. <Button href="/app/plan" variant="ghost">Về kế hoạch để xem lại</Button>
      </Notice>}
      {active?.status === "DRAFT" && active.simulation.plannedMonthlyVnd === 0 && <Notice tone="info">Kế hoạch hiện có mức góp 0 ₫. Xem lại kế hoạch trước khi tạo phiếu góp.</Notice>}
      {!state.loading && !state.error && active?.status === "DRAFT" && planned > 0 && !awaitingConfirmation && <Card className="rounded-hero">
        <p className="text-sm text-muted">Tổng trích kỳ này</p>
        <p className="mt-1 text-[32px] leading-tight font-semibold tnum wrap-anywhere">{vnd(planned)}</p>
        <p className="mt-1 text-xs text-muted">{proposal ? "Mức góp theo đề xuất kỳ này" : `Mức góp kỳ đầu theo kế hoạch v${active.version}`} · Ví mô phỏng</p>
      </Card>}
      {!state.loading && !state.error && shortfall > 0 && <Card tone="pink" className="flex flex-col gap-2">
        <Eyebrow tone="danger">Khoản dư kỳ này không đủ</Eyebrow>
        <Button variant="secondary" size="sm" onClick={() => setShortageOpen(true)}>Xem khoản thiếu</Button>
      </Card>}
      {!state.loading && !state.error && active?.status === "DRAFT" && planned > 0 && wallet !== undefined &&
        (!awaitingConfirmation || !withinCapacity) && (
        capacity ? <WithdrawalSummary capacity={capacity} planned={planned} wallet={wallet} />
          : <Notice tone="info">Hãy thiết lập nguồn thu chi để Piggy tính số tiền có thể trích.</Notice>
      )}
      {blocked && <Notice tone="info" role="alert">
        <p>Thông tin kế hoạch đã thay đổi. Hãy tính lại kế hoạch để tạo phiếu mới.</p>
        <p className="mt-1 text-xs">{blocked.message}</p>
        <Button className="mt-3" href="/app/plan" variant="secondary" size="sm">Về kế hoạch để tính lại</Button>
      </Notice>}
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
      {awaitingConfirmation && <>
        <Card className="rounded-hero">
          <p className="mb-2 text-xs break-all text-muted">Mã phiếu {draft.draftId}</p>
          <h2 className="text-sm text-muted">Tổng trích kỳ này</h2>
          <p className="my-1 text-[32px] leading-tight font-semibold tnum wrap-anywhere">{vnd(draft.totalVnd)}</p>
          <p className="text-xs text-muted">{draft.proposalId ? "Mức góp theo đề xuất kỳ này" : `Mức góp kỳ đầu theo kế hoạch v${draft.planVersion}`}</p>
        </Card>
        <Card className="rounded-hero px-4 py-1">
          {wallet !== undefined && <KV label="Số dư ví trước khi góp" note="Ví mô phỏng" value={vnd(wallet)} />}
          {enough && <KV label="Số dư dự kiến sau khi góp" value={vnd(wallet - draft.totalVnd)} />}
          {draft.transfers.map(({ productId, amountVnd }) => <div key={productId}>
            <KV label={productNames[productId] ?? productId} value={vnd(amountVnd)} bold />
            {productId === "TUI_THAN_TAI" && <Notice className="mb-2">Sản phẩm hợp tác kinh doanh với Finsight. Không phải tiền gửi ngân hàng và không thuộc bảo hiểm tiền gửi.</Notice>}
          </div>)}
          <KV label="Phiên bản kế hoạch" value={`v${draft.planVersion}`} last />
        </Card>
        {auth.loading ? <p className="text-sm text-muted" role="status">Đang kiểm tra cấp xác thực dự kiến…</p>
          : auth.error ? <div className="flex flex-col gap-2">
            <p className="text-sm text-muted" role="status">Chưa xác định được cấp xác thực dự kiến của phiếu.</p>
            <Button variant="secondary" size="sm" onClick={auth.reload}>Thử kiểm tra lại</Button>
          </div> : auth.data && <Notice tone="info">
            <strong>Xác thực dự kiến · {auth.data.tierLabel}</strong>
            <p>{auth.data.methods.map((method) => authMethods[method] ?? method).join(" + ")}</p>
            <p className="text-xs">Mô phỏng theo TT 50/2024.</p>
          </Notice>}
        <p className="text-xs leading-relaxed text-muted">Lợi suất mô phỏng có thể thay đổi. Piggy chỉ trích tiền kỳ này khi bạn xác nhận.</p>
      </>}
      {!blocked && <ErrorNotice error={prepare.error ?? execute.error} />}
      {receipt ? <Card className="flex flex-col gap-2">
        <div role="status"><ResultHero title="Đã góp kỳ đầu trên ví mô phỏng" /></div>
        <Values rows={[
          ["Đã chuyển", vnd(receipt.debitedWalletVnd)],
          ["Số dư ví sau khi góp", vnd(receipt.newWalletBalanceVnd)],
          ...receipt.updatedBuckets.map(({ productId, balanceVnd }): [string, string] => [productNames[productId] ?? productId, vnd(balanceVnd)]),
        ]} />
        <PlannerTraceDetails trace={receipt.trace} />
        {!receipt.trace && <ul className="space-y-1 text-xs text-muted">
          {receipt.transactions.map(({ transactionId, productId }) => <li className="break-all" key={transactionId}>{productNames[productId] ?? productId} · {transactionId}</li>)}
        </ul>}
      </Card> : active?.status === "EXECUTED" && <>
        <Notice tone="success">Kế hoạch này đã góp kỳ đầu trên ví mô phỏng.</Notice>
        {draft && <Button variant="secondary" disabled={busy} onClick={async () => {
          const result = await execute.submit(draft);
          if (result) setReceipt(result);
        }}>Tải lại biên nhận</Button>}
      </>}
      {!awaitingConfirmation && <Button href="/app/cash-flow" variant="secondary">Về dòng tiền</Button>}
      <SimFooter />
      {capacity && shortfall > 0 && <Sheet open={shortageOpen} onClose={() => setShortageOpen(false)} label="Khoản dư kỳ này không đủ">
        <div className="flex items-center gap-3">
          <Mascot expression="alert" size={62} />
          <div><Eyebrow tone="danger">Khoản dư kỳ này không đủ</Eyebrow>
            <h2 className="mt-1 text-lg leading-tight font-semibold">Kỳ này bạn còn thiếu<span className="block">{vnd(shortfall)}</span></h2></div>
        </div>
        <Notice tone="danger" className="text-ink">
          <KV label="Mức góp kỳ này" value={vnd(planned)} />
          <KV label="Có thể trích ngay" value={vnd(capacity.availableNowVnd)} />
          <KV label="Thiếu" value={vnd(shortfall)} bold last />
        </Notice>
        <Button disabled>Trích từ ví</Button>
        <Button href="/app/plan">Về kế hoạch để chỉnh mức góp</Button>
      </Sheet>}
    </PlannerScreen>
  );
}
