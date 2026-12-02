"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AiBubble } from "@/components/piggy";
import { Button } from "@/components/ui/Button";
import { Card, Checkbox, Notice, Tag } from "@/components/ui/primitives";
import { ApiError } from "@/core/api/client";
import {
  expenseApi,
  hasDifferentExpenseSources,
  type BudgetScenario,
  type ExpenseAlternative,
  type ExpenseContextView,
  type ExpenseTerms,
  type ExpenseView,
} from "@/core/api/expense";
import { vnd } from "@/core/format";
import { useQueryParam } from "@/lib/useQueryParam";
import { inputClass, MissingCashflow, PlannerDetails, PlannerScreen, type SessionProps } from "./shared";
import { ExpensePlanPreviewCard } from "./ExpensePlanPreviewCard";

const SAMPLE_STORIES = [
  "Mai cần 3 triệu sửa laptop, giữ tiền học phí.",
  "Hôm nay cần 2 triệu khám bệnh, cho dùng quỹ dự phòng nếu thiếu.",
] as const;

function defaults(today?: string): ExpenseTerms {
  const dueDate = today ?? new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Ho_Chi_Minh" }).format(new Date());
  return {
    amountVnd: 0,
    dueDate,
    allowReserve: false,
    walletFloorVnd: 0,
    reserveFloorVnd: 0,
    protectedBillIds: [],
    keepCurrentContributions: false,
    calendarReviewed: false,
    futureBudgetCapVnd: null,
    flexibleGoalId: null,
    periods: 2,
  };
}

function ScenarioCard({ title, value, periods, accent }: {
  title: string;
  value: BudgetScenario;
  periods: number;
  accent?: boolean;
}) {
  return (
    <Card className={accent ? "space-y-2 border border-visor-300 bg-visor-50/40" : "space-y-2 border border-line"}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-ink">{title}</h3>
        <Tag tone={value.outstandingVnd === 0 ? "success" : "visor"}>
          {value.refillCompletionPeriod === 0
            ? "Không cần bù"
            : value.refillCompletionPeriod !== null
              ? `Bù đủ sau ${value.refillCompletionPeriod} kỳ`
              : "Chưa đủ nguồn bù"}
        </Tag>
      </div>
      <p className="text-xs text-muted">
        Kỳ tới bù <strong className="tnum text-ink">{vnd(value.nextRefillVnd)}</strong> · Sau {periods} kỳ còn{" "}
        <strong className="tnum text-ink">{vnd(value.outstandingVnd)}</strong> cần bù.
      </p>
      {value.goals.length > 0 && (
        <div className="space-y-1.5 border-t border-line pt-2 text-xs">
          {value.goals.map((g) => (
            <div key={g.goalId} className="flex flex-wrap items-baseline justify-between gap-1">
              <span className="font-semibold text-ink">{g.title}</span>
              <span className="tnum text-muted">
                Kỳ tới {vnd(g.nextVnd)} ·{" "}
                {g.completionPeriod === null
                  ? "Chưa xác định kỳ đạt"
                  : g.completionPeriod === 0
                    ? "Đã đủ vốn"
                    : `Đạt kỳ ${g.completionPeriod}`}
              </span>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

function AlternativeCard({
  title,
  option,
  active,
  disabled,
  onSelect,
}: {
  title: string;
  option: ExpenseAlternative;
  active: boolean;
  disabled: boolean;
  onSelect: () => void;
}) {
  const statusTone =
    option.missingVnd > 0 ? "warn" : option.status === "FEASIBLE" ? "success" : "info";
  const statusLabel =
    option.missingVnd > 0
      ? `Thiếu ${vnd(option.missingVnd)}`
      : option.status === "FEASIBLE"
        ? "Đủ nguồn"
        : "Chờ xác nhận lịch";
  return (
    <div
      className={`flex min-w-0 flex-col justify-between gap-2 rounded-card border p-3 text-xs ${
        active ? "border-visor-600 bg-visor-50/50" : "border-line bg-white"
      }`}
    >
      <div className="space-y-1.5">
        <div className="flex flex-wrap items-center justify-between gap-1">
          <strong className="text-ink">{title}</strong>
          <Tag tone={statusTone}>{statusLabel}</Tag>
        </div>
        <div className="space-y-0.5 text-muted">
          <p className="tnum">Ví tự do: <strong className="text-ink">{vnd(option.fromWalletVnd)}</strong></p>
          <p className="tnum">Quỹ dự phòng: <strong className="text-ink">{vnd(option.fromReserveVnd)}</strong></p>
          <p className="tnum">Quỹ còn: <strong className="text-ink">{vnd(option.reserveAfterVnd)}</strong></p>
        </div>
        {option.triggersRiskLock && (
          <p className="text-[11px] font-medium text-danger-700">Sẽ kích hoạt khóa rủi ro quỹ đầu tư.</p>
        )}
      </div>
      <Button
        size="sm"
        variant={active ? "secondary" : "primary"}
        disabled={disabled || active}
        onClick={onSelect}
      >
        {active ? "Đang chọn" : "Chọn phương án này"}
      </Button>
    </div>
  );
}

export function ExpenseDecisionScreen({ sessionId }: SessionProps) {
  const api = expenseApi(sessionId);
  const key = "piggy.expense:" + sessionId;
  const requestedCaseId = useQueryParam("caseId");
  const [ctx, setCtx] = useState<ExpenseContextView | null>(null);
  const [missingCashflow, setMissingCashflow] = useState(false);
  const [terms, setTerms] = useState<ExpenseTerms>(() => defaults());
  const [latestRecovery, setLatestRecovery] = useState<ExpenseView["review"]["recovery"]>(null);
  const [view, setView] = useState<ExpenseView | null>(null);
  const [story, setStory] = useState("");
  const [hint, setHint] = useState("");
  const [ambiguousHint, setAmbiguousHint] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);
  const [dirty, setDirty] = useState(false);
  const [paidStory, setPaidStory] = useState(false);

  useEffect(() => {
    let active = true;
    async function restore() {
      try {
        const client = expenseApi(sessionId);
        const id = requestedCaseId || sessionStorage.getItem(key);
        const [contextResult, savedResult] = await Promise.allSettled([
          client.context(),
          id ? client.read(id) : Promise.resolve(null),
        ]);
        if (!active) return;
        if (contextResult.status === "fulfilled") {
          setCtx(contextResult.value);
          setMissingCashflow(false);
          if (savedResult.status !== "fulfilled" || !savedResult.value) {
            setTerms((old) => ({
              ...old,
              dueDate: old.amountVnd ? old.dueDate : contextResult.value.today,
            }));
          }
        } else if (contextResult.reason instanceof ApiError && contextResult.reason.status === 409) {
          setMissingCashflow(true);
        }
        if (savedResult.status === "fulfilled" && savedResult.value) {
          setView(savedResult.value);
          setTerms(savedResult.value.terms);
          sessionStorage.setItem(key, savedResult.value.caseId);
        } else if (savedResult.status === "rejected" && id) {
          setError(savedResult.reason instanceof Error ? savedResult.reason.message : "Không tải được phiếu đã xem.");
        }
      } finally {
        if (active) setBusy(false);
      }
    }
    void restore();
    return () => { active = false; };
  }, [key, requestedCaseId, sessionId]);

  function change(patch: Partial<ExpenseTerms>) {
    setTerms((old) => ({ ...old, ...patch }));
    setDirty(true);
    setError("");
  }

  async function run(task: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await task();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không xử lý được yêu cầu.");
    } finally {
      setBusy(false);
    }
  }

  function accept(next: ExpenseView) {
    setView(next);
    setTerms(next.terms);
    setDirty(false);
    sessionStorage.setItem(key, next.caseId);
  }

  function restart() {
    sessionStorage.removeItem(key);
    setLatestRecovery(null);
    setTerms(defaults(ctx?.today));
    setView(null);
    setStory("");
    setHint("");
    setAmbiguousHint("");
    setPaidStory(false);
    setDirty(false);
    setError("");
  }

  async function analyzeStory(textToAnalyze: string) {
    const trimmed = textToAnalyze.trim();
    if (!trimmed) return;
    await run(async () => {
      const result = await api.suggest(trimmed);
      const isPaid = result.event === "PAID";
      setPaidStory(isPaid);
      const bills = view?.review.funding.bills ?? ctx?.bills ?? [];
      const matchedIds = result.matchedBillIds ?? [];
      const ambiguousIds = result.ambiguousBillIds ?? [];
      const nextDueDate = result.dueDate ?? (terms.dueDate || ctx?.today || defaults().dueDate);
      const nextAmount = result.amountVnd ?? terms.amountVnd;
      const nextTerms: ExpenseTerms = {
        ...terms,
        amountVnd: nextAmount,
        dueDate: nextDueDate,
        allowReserve: result.allowReserve ?? terms.allowReserve,
        protectedBillIds: matchedIds.length ? matchedIds : terms.protectedBillIds,
        flexibleGoalId: result.matchedFlexibleGoalId ?? terms.flexibleGoalId,
      };
      setTerms(nextTerms);
      setDirty(true);

      if (ambiguousIds.length > 0) {
        const names = bills.filter((b) => ambiguousIds.includes(b.id)).map((b) => b.name).join(", ");
        setAmbiguousHint(`Có nhiều hóa đơn khớp với “${result.protectedQuote ?? "yêu cầu"}” (${names}). Hãy đánh dấu đúng khoản cần giữ bên dưới.`);
      } else {
        setAmbiguousHint("");
      }

      if (isPaid) {
        setHint("Piggy nhận diện khoản này đã thanh toán. Hãy đối chiếu lịch sử giao dịch để tránh chi trùng hai lần.");
        return;
      }

      const matchedNames = bills.filter((b) => matchedIds.includes(b.id)).map((b) => b.name);
      const summaryParts = [
        result.amountVnd ? `Số tiền: ${vnd(result.amountVnd)}.` : "Chưa rõ số tiền cần chi.",
        result.dueDate ? `Hạn chi: ${result.dueDate}.` : `Đang giữ ngày ${nextDueDate}.`,
        matchedNames.length
          ? `Đã tự gắn hóa đơn cần giữ: ${matchedNames.join(", ")}.`
          : result.protectedQuote
            ? `Điều muốn giữ: “${result.protectedQuote}”. Hãy kiểm tra đối chiếu với lịch bên dưới.`
            : null,
        result.allowReserve === true
          ? "Cho phép dùng quỹ dự phòng lần này."
          : result.allowReserve === false
            ? "Giữ nguyên quỹ dự phòng."
            : null,
      ].filter(Boolean);
      setHint(summaryParts.join(" "));

      if (Number.isSafeInteger(nextTerms.amountVnd) && nextTerms.amountVnd > 0 && nextTerms.dueDate) {
        accept(await api.preview(nextTerms, view));
      }
    });
  }

  async function applyReserveChoice(allowReserve: boolean) {
    const nextTerms: ExpenseTerms = { ...terms, allowReserve };
    await run(async () => {
      accept(await api.preview(nextTerms, view));
    });
  }

  const r = !dirty ? view?.review : undefined;
  const recovery = latestRecovery ?? r?.recovery ?? null;
  const availableBills = view?.review.funding.bills ?? ctx?.bills ?? [];
  const availableGoals = view?.review.goals ?? ctx?.goals ?? [];
  const walletNow = r ? r.walletVnd : ctx?.walletVnd;
  const reserveNow = r ? r.reserveVnd : ctx?.reserveVnd;
  const efTargetNow = r?.efTargetVnd ?? ctx?.efTargetVnd;

  if (missingCashflow) {
    return (
      <PlannerScreen title="Trước khi chi" back="/app/plan">
        <MissingCashflow title="Bạn cần cấu hình nguồn thu chi trước khi kiểm tra nguồn tiền cho khoản cần chi." />
      </PlannerScreen>
    );
  }

  return (
    <PlannerScreen title="Có khoản cần chi" subtitle="Chọn nguồn trả, hoãn chi hoặc tính lại kế hoạch" back="/app/plan">
      {walletNow !== undefined && reserveNow !== undefined && !view?.receipt && (
        <Card className="space-y-2 border border-line">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-visor-700">Nguồn tiền sandbox hiện có</span>
            <Link className="text-xs font-semibold text-visor-700 underline" href="/app/cash-flow">
              Xem lịch thu chi
            </Link>
          </div>
          <div className="grid grid-cols-2 gap-2 text-xs">
            <div className="rounded-field bg-canvas p-2.5">
              <span className="block text-muted">Ví hiện có</span>
              <strong className="tnum text-sm text-ink">{vnd(walletNow)}</strong>
            </div>
            <div className="rounded-field bg-canvas p-2.5">
              <span className="block text-muted">Quỹ dự phòng dùng ngay</span>
              <strong className="tnum text-sm text-ink">{vnd(reserveNow)}</strong>
              {efTargetNow ? <span className="tnum block text-[11px] text-muted">Mục tiêu: {vnd(efTargetNow)}</span> : null}
            </div>
          </div>
          {availableBills.length > 0 && (
            <p className="text-xs text-muted">
              Đang có <strong className="text-ink">{availableBills.length} hóa đơn</strong> chưa trả trong kỳ (tổng{" "}
              <strong className="tnum text-ink">{vnd(availableBills.reduce((sum, b) => sum + b.amountVnd, 0))}</strong>).
            </p>
          )}
          {ctx && ctx.scheduleWarnings.length > 0 && (
            <Notice tone="info" className="text-xs">{ctx.scheduleWarnings[0]}</Notice>
          )}
        </Card>
      )}

      {view?.receipt ? (
        <Card className="space-y-3 border border-line">
          <Notice tone="success">
            Đã chi <strong className="tnum">{vnd(view.receipt.paidVnd)}</strong> trong sandbox. Đã dùng{" "}
            <strong className="tnum">{vnd(view.receipt.reserveUsedVnd)}</strong> từ quỹ dự phòng.
          </Notice>
          <div className="grid grid-cols-2 gap-2 text-xs">
            <div className="rounded-field bg-canvas p-2.5">
              <span className="block text-muted">Ví sau khi chi</span>
              <strong className="tnum text-sm text-ink">{vnd(view.receipt.walletAfterVnd)}</strong>
            </div>
            <div className="rounded-field bg-canvas p-2.5">
              <span className="block text-muted">Quỹ dự phòng còn</span>
              <strong className="tnum text-sm text-ink">{vnd(view.receipt.reserveAfterVnd)}</strong>
            </div>
          </div>
          <p className="tnum text-xs text-muted">
            Đã góp bù <strong className="text-ink">{vnd(view.actuallyRefilledVnd)}</strong> · Còn cần bù{" "}
            <strong className="text-ink">{vnd(Math.max(0, view.receipt.reserveUsedVnd - view.actuallyRefilledVnd))}</strong>.
          </p>
          <p className="break-all text-[11px] text-muted">Biên nhận: {view.receipt.expenseTxId}</p>
          <Button
            variant="secondary"
            disabled={busy}
            onClick={() => void run(async () => {
              const updated = await api.recovery(view.caseId);
              accept(await api.read(view.caseId));
              setLatestRecovery(updated);
            })}
          >
            Tính lại lịch bù theo số thực góp
          </Button>
          <Button onClick={restart}>Xem một khoản chi khác</Button>
        </Card>
      ) : (
        <fieldset disabled={busy} className="space-y-3 text-sm">
          <Card tone="pink" className="space-y-2.5 border border-pink-200">
            <div className="flex items-center justify-between gap-2">
              <strong className="text-sm text-ink">Kể Piggy AI nghe khoản sắp chi</strong>
              <Tag tone="visor">Trợ lý AI</Tag>
            </div>
            <label className="block">
              <span className="sr-only">Lời kể gửi cho AI</span>
              <textarea
                rows={2}
                className={inputClass}
                maxLength={1000}
                value={story}
                onChange={(e) => setStory(e.target.value)}
                placeholder="VD: Mai cần 3 triệu sửa laptop, giữ tiền học phí, cho dùng quỹ nếu thiếu."
              />
            </label>
            <div className="flex flex-wrap gap-1.5">
              {SAMPLE_STORIES.map((sample) => (
                <button
                  key={sample}
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    setStory(sample);
                    void analyzeStory(sample);
                  }}
                  className="rounded-full border border-pink-200 bg-white px-2.5 py-1 text-left text-[11px] font-medium text-ink hover:bg-pink-50"
                >
                  {sample}
                </button>
              ))}
            </div>
            <Button
              variant="primary"
              size="sm"
              disabled={!story.trim()}
              onClick={() => void analyzeStory(story)}
            >
              Phân tích & tính phương án
            </Button>
          </Card>

          {hint && <AiBubble><p className="text-xs leading-relaxed">{hint}</p></AiBubble>}
          {ambiguousHint && <Notice tone="warn">{ambiguousHint}</Notice>}

          {paidStory ? (
            <Button variant="secondary" onClick={restart}>Bắt đầu một khoản chưa trả</Button>
          ) : (
            <Card className="space-y-3 border border-line">
              <div className="grid grid-cols-1 gap-3 min-[340px]:grid-cols-2">
                <label className="block space-y-1">
                  <span className="text-xs font-semibold text-muted">Khoản cần chi (đ)</span>
                  <input
                    type="number"
                    min="1"
                    step="1"
                    className={inputClass}
                    value={terms.amountVnd || ""}
                    onChange={(e) => change({ amountVnd: Number(e.target.value) })}
                  />
                </label>
                <label className="block space-y-1">
                  <span className="text-xs font-semibold text-muted">Ngày cần trả</span>
                  <input
                    type="date"
                    className={inputClass}
                    value={terms.dueDate}
                    onChange={(e) => change({ dueDate: e.target.value })}
                  />
                </label>
              </div>

              {availableBills.length > 0 && (
                <div className="space-y-2 rounded-field bg-canvas p-3">
                  <p className="text-xs font-semibold text-ink">Hóa đơn cần giữ đúng hạn trong kỳ</p>
                  {availableBills.map((b) => (
                    <Checkbox
                      key={b.id}
                      checked={terms.protectedBillIds.includes(b.id)}
                      onChange={(checked) =>
                        change({
                          protectedBillIds: checked
                            ? [...terms.protectedBillIds, b.id]
                            : terms.protectedBillIds.filter((id) => id !== b.id),
                        })
                      }
                      className="text-xs"
                    >
                      <span className="font-medium text-ink">{b.name}</span>{" "}
                      <span className="tnum text-muted">· {vnd(b.amountVnd)} · {b.dueDate}</span>
                    </Checkbox>
                  ))}
                </div>
              )}

              <div className="space-y-2.5">
                <Checkbox
                  checked={terms.calendarReviewed}
                  onChange={(checked) => change({ calendarReviewed: checked })}
                  className="text-xs"
                >
                  Tôi đã kiểm tra lịch hóa đơn, ngày lương và tiền sinh hoạt đến cuối kỳ.
                </Checkbox>
                <Checkbox
                  checked={terms.allowReserve}
                  onChange={(checked) => change({ allowReserve: checked })}
                  className="text-xs"
                >
                  Cho phép dùng quỹ dự phòng riêng cho lần này
                </Checkbox>
              </div>

              <PlannerDetails title="Tùy chỉnh nâng cao (sàn giữ & lịch bù)">
                <label className="block space-y-1">
                  <span className="text-xs font-semibold text-muted">Giữ thêm trong ví ngoài hóa đơn (đ)</span>
                  <input
                    type="number"
                    min="0"
                    className={inputClass}
                    value={terms.walletFloorVnd || ""}
                    placeholder="0"
                    onChange={(e) => change({ walletFloorVnd: Number(e.target.value) })}
                  />
                </label>
                {terms.allowReserve && (
                  <label className="block space-y-1">
                    <span className="text-xs font-semibold text-muted">Mức tối thiểu muốn giữ trong quỹ (đ)</span>
                    <input
                      type="number"
                      min="0"
                      className={inputClass}
                      value={terms.reserveFloorVnd || ""}
                      placeholder="0"
                      onChange={(e) => change({ reserveFloorVnd: Number(e.target.value) })}
                    />
                  </label>
                )}
                <Checkbox
                  checked={terms.keepCurrentContributions}
                  onChange={(checked) => change({ keepCurrentContributions: checked })}
                  className="text-xs"
                >
                  Giữ đủ mức góp kế hoạch kỳ này
                </Checkbox>
                <label className="block space-y-1">
                  <span className="text-xs font-semibold text-muted">Trần góp mỗi kỳ sau (đ)</span>
                  <input
                    type="number"
                    className={inputClass}
                    value={terms.futureBudgetCapVnd ?? ""}
                    placeholder="Theo dòng tiền và kế hoạch hiện tại"
                    onChange={(e) => change({ futureBudgetCapVnd: e.target.value === "" ? null : Number(e.target.value) })}
                  />
                </label>
                <label className="block space-y-1">
                  <span className="text-xs font-semibold text-muted">Số kỳ muốn so sánh</span>
                  <input
                    type="number"
                    min="1"
                    max="12"
                    className={inputClass}
                    value={terms.periods}
                    onChange={(e) => change({ periods: Number(e.target.value) })}
                  />
                </label>
                {availableGoals.length > 0 && (
                  <label className="block space-y-1">
                    <span className="text-xs font-semibold text-muted">Mục tiêu có thể giảm góp để bù quỹ</span>
                    <select
                      className={inputClass}
                      value={terms.flexibleGoalId ?? ""}
                      onChange={(e) => change({ flexibleGoalId: e.target.value || null })}
                    >
                      <option value="">Giữ mức góp mọi mục tiêu</option>
                      {availableGoals.map((g) => (
                        <option key={g.goalId} value={g.goalId}>{g.title}</option>
                      ))}
                    </select>
                  </label>
                )}
              </PlannerDetails>

              <Button
                disabled={!Number.isSafeInteger(terms.amountVnd) || terms.amountVnd <= 0 || !terms.dueDate}
                onClick={() => void run(async () => accept(await api.preview(terms, view)))}
              >
                Tính nguồn tiền và tác động
              </Button>
            </Card>
          )}
        </fieldset>
      )}

      {busy && <p role="status" className="text-center text-xs text-muted">Piggy đang tính toán…</p>}
      {error && (
        <Notice tone="warn" role="alert">
          {error}{" "}
          {view && (
            <button
              type="button"
              className="font-semibold underline"
              onClick={() => void run(async () => accept(await api.read(view.caseId)))}
            >
              Tải lại phiếu
            </button>
          )}
        </Notice>
      )}

      {r && (
        <div className="space-y-3 text-sm" aria-live="polite">
          {!view?.receipt && (
            <>
              {r.groundedSummary && (
                <AiBubble>
                  <p className="text-xs leading-relaxed">{r.groundedSummary}</p>
                </AiBubble>
              )}

              {r.riskLockWarning && (
                <Notice tone={r.triggersRiskLock ? "danger" : "warn"}>
                  {r.riskLockWarning}
                </Notice>
              )}

              {r.alternatives && hasDifferentExpenseSources(r.alternatives) && (
                <section className="space-y-2">
                  <h2 className="text-xs font-semibold uppercase tracking-wide text-muted">
                    Các nguồn trả khác nhau
                  </h2>
                  <div className="grid grid-cols-1 gap-2 min-[340px]:grid-cols-2">
                    <AlternativeCard
                      title="Dùng ví, giữ quỹ dự phòng"
                      option={r.alternatives.keepReserve}
                      active={!terms.allowReserve}
                      disabled={busy}
                      onSelect={() => void applyReserveChoice(false)}
                    />
                    <AlternativeCard
                      title="Dùng thêm quỹ nếu thiếu"
                      option={r.alternatives.useReserve}
                      active={terms.allowReserve}
                      disabled={busy}
                      onSelect={() => void applyReserveChoice(true)}
                    />
                  </div>
                </section>
              )}

              <Card className="space-y-2 border border-line text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold text-ink">
                    {r.funding.status === "FEASIBLE"
                      ? "Phương án chi · chưa chuyển tiền"
                      : r.funding.status === "SHORTFALL"
                        ? "Chưa đủ tiền theo điều kiện đã chọn"
                        : "Cần xác nhận lại dữ liệu"}
                  </h2>
                  <Tag tone={r.funding.status === "FEASIBLE" ? "success" : r.funding.status === "SHORTFALL" ? "warn" : "info"}>
                    Phiếu v{view?.revision}
                  </Tag>
                </div>
                {r.funding.questions.map((q) => (
                  <Notice key={q} tone="info">{q}</Notice>
                ))}
                <p className="tnum text-muted">
                  Từ ví <strong className="text-ink">{vnd(r.funding.fromWalletVnd)}</strong> · Từ quỹ{" "}
                  <strong className="text-ink">{vnd(r.funding.fromReserveVnd)}</strong> · Còn thiếu{" "}
                  <strong className="text-ink">{vnd(r.funding.missingVnd)}</strong>.
                </p>
                {r.funding.baselineShortfallVnd > 0 && (
                  <Notice tone="warn">
                    Lịch gốc đã thiếu <strong className="tnum">{vnd(r.funding.baselineShortfallVnd)}</strong> trước khi thêm khoản chi.
                  </Notice>
                )}
                {r.funding.walletAfterPaymentVnd !== null && (
                  <p className="tnum text-muted">
                    Sau các hóa đơn cùng ngày và khoản chi dự kiến: ví còn{" "}
                    <strong className="text-ink">{vnd(r.funding.walletAfterPaymentVnd)}</strong>, quỹ còn{" "}
                    <strong className="text-ink">{vnd(r.funding.reserveAfterVnd)}</strong>.
                  </p>
                )}
                {!!r.currentCommittedVnd && (
                  <div className="space-y-1 border-t border-line pt-2">
                    <p className="tnum text-muted">
                      Kế hoạch kỳ này cần <strong className="text-ink">{vnd(r.currentCommittedVnd)}</strong>. Sau chi có thể góp tối đa{" "}
                      <strong className="text-ink">{vnd(r.currentCapacityAfterVnd)}</strong>, còn thiếu{" "}
                      <strong className="text-ink">{vnd(r.currentCommitmentGapVnd)}</strong>.
                    </p>
                    {r.currentGoals.map((g) => (
                      <p key={g.goalId} className="tnum text-muted">
                        <strong className="text-ink">{g.title}</strong> · kỳ này dự định {vnd(g.plannedVnd)} →{" "}
                        {g.afterVnd === null ? "cần chọn lại mức góp" : vnd(g.afterVnd)}
                      </p>
                    ))}
                  </div>
                )}
              </Card>
            </>
          )}

          {recovery && (
            <section className="space-y-2.5">
              <h2 className="text-sm font-semibold text-ink">Tác động lên kế hoạch các kỳ sau</h2>
              {!latestRecovery && r.earlierRefillVnd > 0 && (
                <Notice tone="info">
                  Lịch bù chung đã bao gồm <strong className="tnum">{vnd(r.earlierRefillVnd)}</strong> chưa bù từ các khoản chi trước.
                </Notice>
              )}
              <p className="text-xs text-muted">
                Ngân sách chung <strong className="tnum text-ink">{vnd(recovery.budgetVnd)}/kỳ</strong>. {recovery.note}
              </p>
              {recovery.commitmentGapVnd > 0 && (
                <Notice tone="warn">
                  Mỗi kỳ thiếu <strong className="tnum">{vnd(recovery.commitmentGapVnd)}</strong> để giữ toàn bộ mức góp cũ.
                </Notice>
              )}
              {recovery.keep && <ScenarioCard title="Giữ mức góp mục tiêu" value={recovery.keep} periods={recovery.periods} />}
              {recovery.refillFirst && (
                <ScenarioCard
                  title="Dành phần góp linh hoạt để bù quỹ trước"
                  value={recovery.refillFirst}
                  periods={recovery.periods}
                  accent
                />
              )}
            </section>
          )}

          {!view?.receipt && view && !view.terms.deferred && <>
            {r.planPreview && <ExpensePlanPreviewCard preview={r.planPreview} />}
            {r.planId && <Button variant="secondary" disabled={busy || r.funding.status !== "FEASIBLE"}
              onClick={() => void run(async () => accept(await api.planPreview(view)))}>Tính lại kế hoạch theo phương án này</Button>}
            <Button variant="secondary" disabled={busy}
              onClick={() => void run(async () => accept(await api.preview({ ...view.terms, deferred: true, planAdjustmentRequested: false }, view)))}>Hoãn khoản chi, giữ kế hoạch</Button>
          </>}
          {!view?.receipt && view && r.funding.status === "FEASIBLE" && (
            r.today === terms.dueDate ? (
              <Button disabled={busy} onClick={() => void run(async () => accept(await api.confirm(view)))}>
                Xác nhận chi {vnd(terms.amountVnd)} trong sandbox
              </Button>
            ) : (
              <Notice tone="info">
                Đây là khoản chi dự kiến ngày {terms.dueDate}. Khi đến hạn, hãy mở lại và tính lại trước khi xác nhận.
              </Notice>
            )
          )}
        </div>
      )}
    </PlannerScreen>
  );
}
