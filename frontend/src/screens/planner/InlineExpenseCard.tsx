"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Checkbox, Notice, Tag } from "@/components/ui/primitives";
import { expenseApi, type ExpenseAlternative, type ExpenseTerms, type ExpenseView } from "@/core/api/expense";
import { vnd } from "@/core/format";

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
            {option.goalDelayPeriods ? ` · chậm ~${option.goalDelayPeriods} kỳ` : ""}
          </span>
        ) : (
          <span className="tnum text-[11px] text-muted">
            {option.goalDelayPeriods === 0
              ? "Không làm chậm kế hoạch"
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
          saved.review.funding.questions.some(
            (q) => q.includes("lịch thu chi") || q.includes("ngày dự kiến"),
          );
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
        setError(err instanceof Error ? err.message : "Không tải được phiếu chi gấp.");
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
      const next = await expenseApi(sessionId).preview({ ...view.terms, ...patch }, view);
      setView(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không cập nhật được phiếu chi.");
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
        {error || "Không mở được phiếu chi gấp."}{" "}
        <Link className="font-semibold underline" href={detailHref}>Mở màn Chi gấp</Link>
      </Notice>
    );
  }

  const r = view.review;
  const f = r.funding;

  if (view.receipt) {
    return (
      <div className="space-y-2 rounded-field border border-line bg-canvas/80 p-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-1.5">
          <strong className="text-ink">Phiếu chi gấp · Đã thực thi</strong>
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

      {r.alternatives && (
        <div className="grid grid-cols-1 gap-2 min-[340px]:grid-cols-2">
          <OptionTile
            title="Giữ quỹ · Trừ kế hoạch"
            option={r.alternatives.keepReserve}
            selected={!view.terms.allowReserve}
            disabled={busy}
            onSelect={() => void updateTerms({ allowReserve: false })}
          />
          <OptionTile
            title="Dùng quỹ khẩn cấp"
            option={r.alternatives.useReserve}
            selected={view.terms.allowReserve}
            disabled={busy}
            onSelect={() => void updateTerms({ allowReserve: true })}
          />
        </div>
      )}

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
