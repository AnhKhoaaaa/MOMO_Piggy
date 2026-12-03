"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Checkbox, Notice, Tag } from "@/components/ui/primitives";
import { expenseApi, hasDifferentExpenseSources, type ExpenseAlternative, type ExpenseTerms, type ExpenseView } from "@/core/api/expense";
import { dateInVietnamese, vnd } from "@/core/format";
import { ExpensePlanPreviewCard } from "./ExpensePlanPreviewCard";
import { PlannerDetails } from "./shared";

function OptionTile({
  title,
  option,
  selected,
  disabled,
  onSelect,
}: {
  title: string;
  option: ExpenseAlternative;
  selected: boolean;
  disabled: boolean;
  onSelect: () => void;
}) {
  const tone = option.status === "NEEDS_INPUT" ? "info" : option.status === "FEASIBLE" ? "success" : "warn";
  const badge =
    option.status === "NEEDS_INPUT" ? "Cần xác nhận" : option.status === "FEASIBLE" ? "Đủ tiền"
      : option.missingVnd > 0 ? `Thiếu ${vnd(option.missingVnd)}` : "Cần bù tiền hóa đơn";
  return (
    <button
      type="button"
      aria-pressed={selected}
      disabled={disabled || selected}
      onClick={onSelect}
      className={`flex min-w-0 flex-col gap-1 rounded-field border p-2.5 text-left text-xs transition-colors ${
        selected
          ? "border-visor-600 bg-visor-50/70"
          : "border-line bg-white hover:border-visor-300 hover:bg-canvas/60"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-1">
        <strong className="text-ink">{title}</strong>
        <Tag tone={tone}>{badge}</Tag>
      </div>
      {option.fromReserveVnd > 0 && (
        <span className="tnum text-xs text-muted">Dùng {vnd(option.fromReserveVnd)} từ quỹ</span>
      )}
      {!option.allowReserve ? (
        option.planGapVnd && option.planGapVnd > 0 ? (
          <span className="tnum text-[11px] font-medium text-warn-700">
            Kế hoạch hụt {vnd(option.planGapVnd)}
          </span>
        ) : (
          <span className="tnum text-[11px] text-muted">
            {option.goalDelayPeriods === 0
              ? "Chưa thấy thiếu mức góp kỳ này"
              : `Quỹ còn: ${vnd(option.reserveAfterVnd)}`}
          </span>
        )
      ) : (
        <span className="tnum text-[11px] text-muted">
          Quỹ còn: <strong className="text-ink">{vnd(option.reserveAfterVnd)}</strong>
          {option.refillPeriods ? ` · bù ~${option.refillPeriods} kỳ` : ""}
        </span>
      )}
      {option.triggersRiskLock && (
        <span className="text-[11px] font-medium text-danger-700">Khóa rủi ro quỹ đầu tư</span>
      )}
    </button>
  );
}

export function InlineExpenseCard({
  sessionId,
  caseId,
  revision,
  onConfirmed,
}: {
  sessionId: string;
  caseId: string;
  revision?: number;
  onConfirmed?: () => void;
}) {
  const requestKey = `${sessionId}:${caseId}:${revision ?? ""}`;
  const [loadedKey, setLoadedKey] = useState("");
  const [view, setView] = useState<ExpenseView | null>(null);
  const [mutating, setMutating] = useState(false);
  const [error, setError] = useState("");
  const busy = mutating || loadedKey !== requestKey;

  useEffect(() => {
    let active = true;
    expenseApi(sessionId)
      .read(caseId)
      .then(async (saved) => {
        if (!active) return;
        const needsScheduleSync =
          saved.receipt === null &&
          saved.review.scheduleNeedsConfirmation === true;
        if (needsScheduleSync) {
          try {
            const ctx = await expenseApi(sessionId).context();
            if (active && ctx.scheduleReady) {
              const refreshed = await expenseApi(sessionId).preview(saved.terms, saved);
              if (active) {
                setView(refreshed);
                setError("");
                setLoadedKey(requestKey);
                return;
              }
            }
          } catch {
            // Fall back to saved view if background refresh fails
          }
        }
        setView(saved);
        setError("");
        setLoadedKey(requestKey);
      })
      .catch(() => {
        if (!active) return;
        setView(null);
        setError("Chưa tải được khoản chi.");
        setLoadedKey(requestKey);
      });
    return () => {
      active = false;
    };
  }, [sessionId, caseId, requestKey]);

  async function updateTerms(patch: Partial<ExpenseTerms>) {
    if (!view || busy) return;
    setMutating(true);
    setError("");
    try {
      const next = await expenseApi(sessionId).preview({ ...view.terms, planAdjustmentRequested: false, ...patch }, view);
      setView(next);
    } catch {
      setError("Chưa cập nhật được khoản chi. Hãy thử lại.");
    } finally {
      setMutating(false);
    }
  }

  async function requestPlanPreview() {
    if (!view || busy) return;
    setMutating(true);
    setError("");
    try {
      setView(await expenseApi(sessionId).planPreview(view));
      onConfirmed?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Chưa tính lại được kế hoạch.");
    } finally {
      setMutating(false);
    }
  }

  async function handleConfirm() {
    if (!view || busy) return;
    setMutating(true);
    setError("");
    try {
      const next = await expenseApi(sessionId).confirm(view);
      setView(next);
      onConfirmed?.();
    } catch {
      setError("Chưa nhận được kết quả. Mở khoản chi để kiểm tra trạng thái hoặc thử lại.");
    } finally {
      setMutating(false);
    }
  }

  const detailHref = `/app/expense?caseId=${encodeURIComponent(caseId)}`;

  if (loadedKey !== requestKey) {
    return <p className="rounded-field border border-line bg-canvas p-2.5 text-xs text-muted">Đang tải khoản chi…</p>;
  }
  if (!view) {
    return (
      <Notice tone="warn" className="text-xs">
        {error || "Không mở được khoản cần chi."}{" "}
        <Link className="inline-flex min-h-9 items-center font-semibold underline" href={detailHref}>Mở khoản chi</Link>
      </Notice>
    );
  }

  const r = view.review;
  const f = r.funding;
  const alternatives = r.alternatives;
  const availableAfter = view.receipt ? view.receipt.availableAfterVnd : f.availableAfterPaymentVnd;

  if (view.terms.deferred) return <Notice tone="info">Đã hoãn khoản chi {vnd(view.terms.amountVnd)}. Ví, quỹ và kế hoạch đã lưu giữ nguyên.</Notice>;

  if (view.receipt) {
    return (
      <div className="space-y-2 rounded-field border border-line bg-canvas/80 p-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-1.5">
          <strong className="text-ink">Đã chi {vnd(view.receipt.paidVnd)}</strong>
          <Tag tone="success">Ví mô phỏng</Tag>
        </div>
        {availableAfter != null && <p>Số tiền có thể dùng sau chi <strong>{vnd(availableAfter)}</strong></p>}
        <Link className="inline-flex min-h-9 items-center font-semibold text-visor-700 underline" href={detailHref}>
          Xem biên nhận
        </Link>
        {view.terms.planAdjustmentRequested && <Link className="block font-semibold text-visor-700 underline" href="/app/debit">Xem và xác nhận mức góp kỳ này →</Link>}
      </div>
    );
  }

  return (
    <div className="space-y-2.5 rounded-field border border-visor-200 bg-canvas/70 p-3 text-xs @container">
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <strong className="text-ink">
            Khoản cần chi {vnd(view.terms.amountVnd)}
          </strong>
          <Tag tone={f.status === "FEASIBLE" ? "success" : f.status === "SHORTFALL" ? "warn" : "info"}>
            {f.status === "FEASIBLE" ? "Chưa chi" : f.status === "NEEDS_INPUT" ? "Cần bổ sung" :
              f.missingVnd > 0 ? `Thiếu ${vnd(f.missingVnd)}` : "Chưa đủ tiền"}
          </Tag>
        </div>
        <Link className="inline-flex min-h-9 items-center font-semibold text-visor-700 underline" href={detailHref}>
          Mở khoản chi
        </Link>
      </div>
      <p className="text-muted">Ngày cần trả {dateInVietnamese(view.terms.dueDate)}</p>

      {f.status !== "NEEDS_INPUT" && alternatives && hasDifferentExpenseSources(alternatives) ? (
        <div className="grid grid-cols-1 gap-2 @min-[420px]:grid-cols-2">
          <OptionTile
            title="Chỉ dùng tiền trong ví"
            option={alternatives.keepReserve}
            selected={!view.terms.allowReserve}
            disabled={busy}
            onSelect={() => void updateTerms({ allowReserve: false })}
          />
          <OptionTile
            title="Dùng thêm quỹ dự phòng"
            option={alternatives.useReserve}
            selected={view.terms.allowReserve}
            disabled={busy}
            onSelect={() => void updateTerms({ allowReserve: true })}
          />
        </div>
      ) : <p>{f.status === "FEASIBLE" ? "Nguồn trả đã đối chiếu" : "Nguồn trả ước tính"}: ví {vnd(f.fromWalletVnd)}, quỹ {vnd(f.fromReserveVnd)}; còn thiếu {vnd(f.missingVnd)}. Hãy xem tác động lên mức góp trước khi quyết định.</p>}

      {r.planId && <div className="space-y-2 rounded-field bg-white p-2.5">
        <p>Mức góp dài hạn đang lưu: <strong>{vnd(r.longTermMonthlyVnd ?? r.currentCommittedVnd)}/tháng</strong>. Ngân sách góp kỳ này sau chi: <strong>{vnd(r.currentCapacityAfterVnd)}</strong>.</p>
        <p className="text-muted">Dùng quỹ là lựa chọn nguồn trả; không mặc định giữ nguyên được toàn bộ mức góp hoặc thời hạn mục tiêu.</p>
        <label className="block space-y-1 font-semibold">Mục tiêu cho phép giảm góp
          <select aria-label="Mục tiêu cho phép giảm góp" className="min-h-11 w-full rounded-field border border-line bg-white px-2" value={view.terms.flexibleGoalId ?? ""} disabled={busy}
            onChange={(event) => void updateTerms({ flexibleGoalId: event.target.value || null })}>
            <option value="">Theo thứ tự ưu tiên đã lưu</option>
            {r.goals.map((g) => <option key={g.goalId} value={g.goalId}>{g.title}</option>)}
          </select>
        </label>
      </div>}

      {r.riskLockWarning && (
        <Notice tone={r.triggersRiskLock ? "danger" : "warn"} className="text-xs">
          {r.riskLockWarning}
        </Notice>
      )}

      {f.status === "FEASIBLE" && availableAfter != null && (
        <p>Số tiền có thể dùng sau chi <strong>{vnd(availableAfter)}</strong></p>
      )}

      {f.bills.length > 0 && (
        <PlannerDetails title="Các hóa đơn đã chừa tiền">
          <ul>
            {f.bills.map((bill) => <li key={bill.id}>{bill.name} · {vnd(bill.amountVnd)}</li>)}
          </ul>
        </PlannerDetails>
      )}

      <Checkbox
        disabled={busy}
        checked={view.terms.calendarReviewed}
        onChange={(checked) => void updateTerms({ calendarReviewed: checked })}
        className="text-xs"
      >
        Tôi đã kiểm tra lịch thu chi.
      </Checkbox>

      {f.questions.length > 0 && (
        <Notice tone="info" className="text-xs">
          <span>{f.questions[0]}</span>
          {(view.terms.calendarReviewed ||
            f.questions.some((q) => q.includes("lịch thu chi") || q.includes("ngày dự kiến"))) && (
            <Link
              href="/app/cash-flow?view=schedule"
              className="mt-1.5 inline-block font-semibold text-visor-700 underline"
            >
              Mở lịch thu chi →
            </Link>
          )}
        </Notice>
      )}

      {r.recovery && (f.fromReserveVnd > 0 || r.earlierRefillVnd > 0) && (r.recovery.keep || r.recovery.refillFirst) && (
        <PlannerDetails title="Xem dự kiến bù quỹ">
          <p>Mức có thể dành mỗi kỳ {vnd(r.recovery.budgetVnd)}</p>
          {r.recovery.keep && (
            <p className="tnum">
              Giữ mức góp · Bù {vnd(r.recovery.keep.nextRefillVnd)} kỳ tới
              {r.recovery.keep.refillCompletionPeriod !== null
                ? ` · bù hết khoản đã rút sau ${r.recovery.keep.refillCompletionPeriod} kỳ`
                : " · chưa đủ nguồn bù"}
            </p>
          )}
          {r.recovery.refillFirst && (
            <p className="tnum">
              Ưu tiên bù quỹ · Bù {vnd(r.recovery.refillFirst.nextRefillVnd)} kỳ tới
              {r.recovery.refillFirst.refillCompletionPeriod !== null
                ? ` · bù hết khoản đã rút sau ${r.recovery.refillFirst.refillCompletionPeriod} kỳ`
                : ""}
            </p>
          )}
        </PlannerDetails>
      )}

      {error && <Notice tone="warn" className="text-xs">{error}</Notice>}

      {r.planPreview && <ExpensePlanPreviewCard preview={r.planPreview} />}
      {r.planId && <Button size="sm" variant="secondary" disabled={busy || f.status !== "FEASIBLE"} onClick={() => void requestPlanPreview()}>
        {busy ? "Đang xử lý…" : "Tính lại kế hoạch theo phương án này"}
      </Button>}
      <Button size="sm" variant="secondary" disabled={busy} onClick={() => void updateTerms({ deferred: true })}>Hoãn khoản chi, giữ kế hoạch</Button>

      {f.status === "FEASIBLE" && (
        r.today === view.terms.dueDate ? (
          <Button size="sm" disabled={busy} onClick={() => void handleConfirm()}>
            {busy ? "Đang xử lý…" : `Xác nhận chi ${vnd(view.terms.amountVnd)} trên ví mô phỏng`}
          </Button>
        ) : (
          <Notice tone="info" className="text-xs">
            Có thể xác nhận chi khi đến hạn.
          </Notice>
        )
      )}
    </div>
  );
}
