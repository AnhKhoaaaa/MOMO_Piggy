"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Checkbox, Notice, Tag } from "@/components/ui/primitives";
import { expenseApi, hasDifferentExpenseSources, type ExpenseAlternative, type ExpenseTerms, type ExpenseView } from "@/core/api/expense";
import { vnd } from "@/core/format";
import { ExpensePlanPreviewCard } from "./ExpensePlanPreviewCard";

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
  const tone = option.missingVnd > 0 ? "warn" : option.status === "FEASIBLE" ? "success" : "info";
  const badge =
    option.missingVnd > 0
      ? `Thiếu ${vnd(option.missingVnd)}`
      : option.status === "FEASIBLE"
        ? "Đủ nguồn"
        : "Chờ xác nhận lịch";
  return (
    <button
      type="button"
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
      <span className="tnum text-[11px] text-muted">
        Ví {vnd(option.fromWalletVnd)} · Quỹ {vnd(option.fromReserveVnd)}
      </span>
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
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Không tải được khoản cần chi.");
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
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không cập nhật được phiếu chi.");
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
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không xác nhận được khoản chi.");
    } finally {
      setMutating(false);
    }
  }

  const detailHref = `/app/expense?caseId=${encodeURIComponent(caseId)}`;

  if (!view && busy) {
    return <p className="rounded-field border border-line bg-canvas p-2.5 text-xs text-muted">Đang tải thẻ nguồn tiền…</p>;
  }
  if (!view) {
    return (
      <Notice tone="warn" className="text-xs">
        {error || "Không mở được khoản cần chi."}{" "}
        <Link className="font-semibold underline" href={detailHref}>Mở khoản cần chi</Link>
      </Notice>
    );
  }

  const r = view.review;
  const f = r.funding;

  if (view.terms.deferred) return <Notice tone="info">Đã hoãn khoản chi {vnd(view.terms.amountVnd)}. Ví, quỹ và kế hoạch đã lưu giữ nguyên.</Notice>;

  if (view.receipt) {
    return (
      <div className="space-y-2 rounded-field border border-line bg-canvas/80 p-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-1.5">
          <strong className="text-ink">Khoản cần chi · Đã ghi nhận</strong>
          <Tag tone="success">Sandbox</Tag>
        </div>
        <Notice tone="success" className="text-xs">
          Đã chi <strong className="tnum">{vnd(view.receipt.paidVnd)}</strong> (rút quỹ{" "}
          <strong className="tnum">{vnd(view.receipt.reserveUsedVnd)}</strong>). Ví còn{" "}
          <strong className="tnum">{vnd(view.receipt.walletAfterVnd)}</strong> · Quỹ còn{" "}
          <strong className="tnum">{vnd(view.receipt.reserveAfterVnd)}</strong>.
        </Notice>
        <Link className="inline-block text-xs font-semibold text-visor-700 underline" href={detailHref}>
          Xem biên nhận & lịch bù →
        </Link>
        {view.terms.planAdjustmentRequested && <Link className="block font-semibold text-visor-700 underline" href="/app/debit">Xem và xác nhận mức góp kỳ này →</Link>}
      </div>
    );
  }

  return (
    <div className="space-y-2.5 rounded-field border border-visor-200 bg-canvas/70 p-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <strong className="text-ink">
            Chi {vnd(view.terms.amountVnd)} · {view.terms.dueDate}
          </strong>
          <Tag tone={f.status === "FEASIBLE" ? "success" : f.status === "SHORTFALL" ? "warn" : "info"}>
            v{view.revision}
          </Tag>
        </div>
        <Link className="font-semibold text-visor-700 underline" href={detailHref}>
          Tùy chỉnh →
        </Link>
      </div>

      {r.alternatives && hasDifferentExpenseSources(r.alternatives) ? (
        <div className="grid grid-cols-1 gap-2 min-[340px]:grid-cols-2">
          <OptionTile
            title="Dùng ví, giữ quỹ dự phòng"
            option={r.alternatives.keepReserve}
            selected={!view.terms.allowReserve}
            disabled={busy}
            onSelect={() => void updateTerms({ allowReserve: false })}
          />
          <OptionTile
            title="Dùng thêm quỹ nếu thiếu"
            option={r.alternatives.useReserve}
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

      {f.bills.length > 0 && (
        <div className="space-y-1.5 rounded-field bg-white p-2.5">
          <span className="block font-semibold text-ink">Hóa đơn cần giữ trong kỳ</span>
          {f.bills.map((b) => (
            <Checkbox
              key={b.id}
              disabled={busy}
              checked={view.terms.protectedBillIds.includes(b.id)}
              onChange={(checked) =>
                void updateTerms({
                  protectedBillIds: checked
                    ? [...view.terms.protectedBillIds, b.id]
                    : view.terms.protectedBillIds.filter((id) => id !== b.id),
                })
              }
              className="text-xs"
            >
              <span className="font-medium text-ink">{b.name}</span>{" "}
              <span className="tnum text-muted">· {vnd(b.amountVnd)} ({b.dueDate})</span>
            </Checkbox>
          ))}
        </div>
      )}

      <Checkbox
        disabled={busy}
        checked={view.terms.calendarReviewed}
        onChange={(checked) => void updateTerms({ calendarReviewed: checked })}
        className="text-xs"
      >
        Tôi đã kiểm tra lịch hóa đơn, ngày lương và tiền sinh hoạt đến cuối kỳ.
      </Checkbox>

      {f.questions.length > 0 && (
        <Notice tone="info" className="text-xs">
          <span>{f.questions[0]}</span>
          {(view.terms.calendarReviewed ||
            f.questions.some((q) => q.includes("lịch thu chi") || q.includes("ngày dự kiến"))) && (
            <Link
              href="/app/cash-flow"
              className="mt-1.5 inline-block font-semibold text-visor-700 underline"
            >
              Mở lịch thu chi →
            </Link>
          )}
        </Notice>
      )}

      {r.recovery && (r.recovery.keep || r.recovery.refillFirst) && (
        <div className="space-y-1 rounded-field bg-white p-2.5 text-[11px] text-muted">
          <strong className="block text-xs text-ink">
            Dự kiến bù quỹ ({vnd(r.recovery.budgetVnd)}/kỳ · lãi 0%)
          </strong>
          {r.recovery.keep && (
            <p className="tnum">
              • Giữ mục tiêu: kỳ tới bù <strong className="text-ink">{vnd(r.recovery.keep.nextRefillVnd)}</strong>
              {r.recovery.keep.refillCompletionPeriod !== null
                ? ` · đủ quỹ sau ${r.recovery.keep.refillCompletionPeriod} kỳ`
                : " · chưa đủ nguồn bù"}
            </p>
          )}
          {r.recovery.refillFirst && (
            <p className="tnum">
              • Bù quỹ trước: kỳ tới bù <strong className="text-ink">{vnd(r.recovery.refillFirst.nextRefillVnd)}</strong>
              {r.recovery.refillFirst.refillCompletionPeriod !== null
                ? ` · đủ quỹ sau ${r.recovery.refillFirst.refillCompletionPeriod} kỳ`
                : ""}
            </p>
          )}
        </div>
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
            {busy ? "Đang xử lý…" : `Xác nhận chi ${vnd(view.terms.amountVnd)} trong sandbox`}
          </Button>
        ) : (
          <Notice tone="info" className="text-xs">
            Khoản chi dự kiến ngày {view.terms.dueDate}. Khi đến hạn, mở lại thẻ để xác nhận chi.
          </Notice>
        )
      )}
    </div>
  );
}
