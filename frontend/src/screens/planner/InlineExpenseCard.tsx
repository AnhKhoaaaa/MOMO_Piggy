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
  expenseContextKey,
  originalExplanation,
  onConfirmed,
}: {
  sessionId: string;
  caseId: string;
  revision?: number;
  expenseContextKey: string;
  originalExplanation?: string;
  onConfirmed?: () => void;
}) {
  const requestKey = `${sessionId}:${caseId}:${revision ?? ""}:${expenseContextKey}`;
  const [loadedKey, setLoadedKey] = useState("");
  const [view, setView] = useState<ExpenseView | null>(null);
  const [mutating, setMutating] = useState(false);
  const [error, setError] = useState("");
  const busy = mutating || loadedKey !== requestKey;

  useEffect(() => {
    let active = true;
    function reload() {
      expenseApi(sessionId).read(caseId).then((saved) => {
        if (!active) return;
        setView((current) => current?.caseId === saved.caseId &&
          (current.revision > saved.revision || (current.receipt && !saved.receipt)) ? current : saved);
        setError("");
        setLoadedKey(requestKey);
      }).catch(() => {
        if (!active) return;
        setView(null);
        setError("Chưa tải được khoản chi.");
        setLoadedKey(requestKey);
      });
    }
    reload();
    window.addEventListener("focus", reload);
    return () => {
      active = false;
      window.removeEventListener("focus", reload);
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
    if (!view || busy || view.requiresRefresh) return;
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
    if (!view || busy || view.requiresRefresh) return;
    setMutating(true);
    setError("");
    try {
      const next = await expenseApi(sessionId).confirm(view);
      setView(next);
      if (next.receipt) onConfirmed?.();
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

  if (view.requiresRefresh && !view.receipt) return (
    <Notice tone="warn" role="alert" className="space-y-2 text-xs">
      <p>Phiếu chi {vnd(view.terms.amountVnd)} hết hiệu lực vì dữ liệu đã thay đổi.</p>
      <Button size="sm" variant="secondary" disabled={busy} onClick={() => void updateTerms({ planAdjustmentRequested: view.terms.planAdjustmentRequested })}>
        Tính lại phiếu chi
      </Button>
      {error && <p>{error}</p>}
    </Notice>
  );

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

  const longTermMonthly = r.longTermMonthlyVnd ?? r.currentCommittedVnd;
  const capacityShort = r.planId && r.currentCapacityAfterVnd < longTermMonthly;

  return (
    <div className="space-y-2.5 rounded-field border border-visor-200 bg-canvas/70 p-3 text-xs @container">
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <strong className="text-sm text-ink">
            Khoản dự định chi · {vnd(view.terms.amountVnd)}
          </strong>
          <Tag tone={f.status === "FEASIBLE" ? "success" : f.status === "SHORTFALL" ? "warn" : "info"}>
            {f.status === "FEASIBLE" ? "Đủ tiền · Chưa chi" : f.status === "NEEDS_INPUT" ? "Cần bổ sung" :
              f.missingVnd > 0 ? `Thiếu ${vnd(f.missingVnd)}` : "Chưa đủ tiền"}
          </Tag>
        </div>
        <Link className="inline-flex min-h-8 items-center font-semibold text-visor-700 underline" href={detailHref}>
          Mở khoản chi
        </Link>
      </div>
      <p className="text-muted">Ngày dự kiến: {dateInVietnamese(view.terms.dueDate)}</p>
      {view.revision === revision && originalExplanation && (
        <PlannerDetails title="Giải thích khi lập phiếu">
          <p className="whitespace-pre-line text-muted">{originalExplanation}</p>
        </PlannerDetails>
      )}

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
      ) : (
        <div className="grid grid-cols-2 gap-2">
          <div className="rounded-field border border-line bg-white p-2.5">
            <p className="text-[11px] text-muted">Trả từ ví</p>
            <p className="mt-0.5 text-sm font-semibold text-ink tnum">{vnd(f.fromWalletVnd)}</p>
          </div>
          <div className="rounded-field border border-line bg-white p-2.5">
            <p className="text-[11px] text-muted">Rút quỹ dự phòng</p>
            <p className="mt-0.5 text-sm font-semibold text-ink tnum">{vnd(f.fromReserveVnd)}</p>
            {f.fromReserveVnd === 0 && <p className="text-[10px] text-success-700">Giữ nguyên quỹ</p>}
          </div>
          <div className="rounded-field border border-line bg-white p-2.5">
            <p className="text-[11px] text-muted">Số tiền có thể dùng sau chi</p>
            <p className="mt-0.5 text-sm font-semibold text-ink tnum">
              {availableAfter != null ? vnd(availableAfter) : "—"}
            </p>
          </div>
          {r.planId ? (
            <div className={`rounded-field border p-2.5 ${capacityShort ? "border-warn-300 bg-warn-50" : "border-line bg-white"}`}>
              <p className="text-[11px] text-muted">Góp mục tiêu kỳ này</p>
              <p className={`mt-0.5 text-sm font-semibold tnum ${capacityShort ? "text-warn-700" : "text-ink"}`}>
                {vnd(r.currentCapacityAfterVnd)}
              </p>
              <p className="text-[10px] text-muted tnum">Kế hoạch: {vnd(longTermMonthly)}/tháng</p>
            </div>
          ) : (
            <div className="rounded-field border border-line bg-white p-2.5">
              <p className="text-[11px] text-muted">Còn thiếu</p>
              <p className="mt-0.5 text-sm font-semibold text-ink tnum">{vnd(f.missingVnd)}</p>
            </div>
          )}
        </div>
      )}

      {f.status !== "NEEDS_INPUT" && (
        <p className="tnum text-muted">Tiền dùng được từ ví sau khi chừa khoản phải trả <strong>{vnd(f.walletCapacityVnd)}</strong></p>
      )}
      {f.status === "FEASIBLE" && availableAfter != null && capacityShort && (
        <Notice tone="warn" className="text-xs leading-relaxed">
          Nếu chi, kỳ này có thể góp <strong className="tnum">{vnd(r.currentCapacityAfterVnd)}</strong>. Mức góp theo kế hoạch là {vnd(r.currentCommittedVnd)}.
        </Notice>
      )}

      {r.planId && (
        <PlannerDetails title="Tùy chọn điều chỉnh">
          <Checkbox disabled={busy} checked={view.terms.keepCurrentContributions}
            onChange={(checked) => void updateTerms({ keepCurrentContributions: checked })}>
            Giữ đủ mức góp kế hoạch kỳ này
          </Checkbox>
          <label className="block space-y-1 font-semibold">Mục tiêu cho phép giảm góp
            <select aria-label="Mục tiêu cho phép giảm góp" className="min-h-11 w-full rounded-field border border-line bg-white px-2" value={view.terms.flexibleGoalId ?? ""} disabled={busy}
              onChange={(event) => void updateTerms({ flexibleGoalId: event.target.value || null })}>
              <option value="">Theo thứ tự ưu tiên đã lưu</option>
              {r.goals.map((g) => <option key={g.goalId} value={g.goalId}>{g.title}</option>)}
            </select>
          </label>
        </PlannerDetails>
      )}

      {r.riskLockWarning && (
        <Notice tone={r.triggersRiskLock ? "danger" : "warn"} className="text-xs">
          {r.riskLockWarning}
        </Notice>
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

      {f.questions.length > 0 && !view.terms.calendarReviewed && (
        <Notice tone="info" className="text-xs">
          <span>{f.questions[0]}</span>
          {(f.questions.some((q) => q.includes("lịch thu chi") || q.includes("ngày dự kiến"))) && (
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
