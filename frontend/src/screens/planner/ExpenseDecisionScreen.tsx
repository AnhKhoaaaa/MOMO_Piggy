"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AiBubble } from "@/components/piggy";
import { Button } from "@/components/ui/Button";
import { Card, Checkbox, Notice, Tag } from "@/components/ui/primitives";
import { ApiError } from "@/core/api/client";
import {
  expenseApi,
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

const displayDate = (date: string) => date.split("-").reverse().join("/");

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
              ? `Bù hết khoản đã rút sau ${value.refillCompletionPeriod} kỳ`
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
                    : `Dự kiến sau ${g.completionPeriod} kỳ`}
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
    option.status === "NEEDS_INPUT" ? "info" : option.status === "FEASIBLE" ? "success" : "warn";
  const statusLabel =
    option.status === "NEEDS_INPUT"
      ? "Cần xác nhận"
      : option.status === "FEASIBLE"
        ? "Đủ tiền"
        : option.missingVnd > 0 ? `Thiếu ${vnd(option.missingVnd)}` : "Cần bù tiền hóa đơn";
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
          <p className="tnum">Từ ví: <strong className="text-ink">{vnd(option.fromWalletVnd)}</strong></p>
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
    setCtx(null);
    void run(async () => {
      const refreshed = await api.context();
      setCtx(refreshed);
      setTerms(defaults(refreshed.today));
    });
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
        setAmbiguousHint(`Có nhiều hóa đơn khớp (${names}). Piggy đã chừa tiền cho mọi hóa đơn trong lịch.`);
      } else if (result.protectedQuote && matchedIds.length === 0 && !isPaid) {
        setAmbiguousHint(`Chưa tìm thấy “${result.protectedQuote}” trong lịch. Nhập số cần chừa ở phần Tùy chỉnh.`);
      } else {
        setAmbiguousHint("");
      }

      if (isPaid) {
        setHint("Piggy nhận diện khoản này đã thanh toán. Hãy đối chiếu lịch sử giao dịch để tránh chi trùng hai lần.");
        return;
      }

      const matchedNames = bills.filter((b) => matchedIds.includes(b.id)).map((b) => b.name);
      const summaryParts = [
        result.amountVnd ? vnd(result.amountVnd) : "Chưa rõ số tiền",
        result.dueDate ? `Hạn ${displayDate(result.dueDate)}` : null,
        matchedNames.length ? `Đã chừa tiền cho ${matchedNames.join(", ")}` : null,
      ].filter(Boolean);
      setHint(summaryParts.join(" · "));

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
  const recovery = r && (r.funding.fromReserveVnd > 0 || r.earlierRefillVnd > 0)
    ? latestRecovery ?? r.recovery
    : null;
  const availableBills = view?.review.funding.bills ?? ctx?.bills ?? [];
  const availableGoals = view?.review.goals ?? ctx?.goals ?? [];
  const alternatives = r?.alternatives;
  const compareSources = alternatives && alternatives.keepReserve.fromReserveVnd !== alternatives.useReserve.fromReserveVnd;
  const receipt = view?.receipt;
  const receiptAvailable = receipt?.availableAfterVnd ??
    (receipt && r ? Math.max(0, r.funding.walletCapacityVnd - r.funding.fromWalletVnd) : undefined);
  const receiptGap = receipt ? Math.max(0, (r?.efTargetVnd ?? 0) - receipt.reserveAfterVnd) : 0;

  if (missingCashflow) {
    return (
      <PlannerScreen title="Kiểm tra khoản chi gấp" back="/app/plan">
        <MissingCashflow title="Bạn cần cấu hình nguồn thu chi trước khi kiểm tra nguồn tiền cho khoản chi gấp." />
      </PlannerScreen>
    );
  }

  return (
    <PlannerScreen title="Kiểm tra khoản chi gấp" subtitle="Xem tiền có thể dùng và ảnh hưởng lên kế hoạch" back="/app/plan">
      {ctx && !receipt && (
        <Card className="space-y-2 border border-line">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-ink">Số tiền có thể dùng</h2>
            <Link className="text-xs font-semibold text-visor-700 underline" href="/app/cash-flow?view=schedule">
              Kiểm tra lịch thu chi
            </Link>
          </div>
          <p className="text-xl font-semibold tnum">{ctx.availableTodayVnd == null ? "Chưa đủ dữ liệu" : vnd(ctx.availableTodayVnd)}</p>
          <p className="text-xs text-muted">
            {ctx.scheduleReady ? "Hôm nay, sau khi chừa các khoản phải trả." : "Xác nhận lịch thu chi để tính số tiền hôm nay."}
          </p>
          <PlannerDetails title="Số dư ví và quỹ">
            <p className="text-xs">Số dư ví mô phỏng: {vnd(ctx.walletVnd)}</p>
            <p className="text-xs">Quỹ dự phòng: {vnd(ctx.reserveVnd)}</p>
          </PlannerDetails>
        </Card>
      )}

      {receipt ? (
        <Card className="space-y-3 border border-line">
          <Notice tone="success">Đã chi <strong>{vnd(receipt.paidVnd)}</strong> trên ví mô phỏng.</Notice>
          {receiptAvailable !== undefined && (
            <div>
              <h2 className="text-sm font-semibold text-ink">Số tiền có thể dùng sau chi</h2>
              <p className="text-xl font-semibold tnum">{vnd(receiptAvailable)}</p>
              <p className="text-xs text-muted">Đã chừa các khoản phải trả trong lịch.</p>
            </div>
          )}
          <p className="text-xs text-muted">
            Quỹ còn {vnd(receipt.reserveAfterVnd)}. {receiptGap > 0 && `Thiếu ${vnd(receiptGap)} để đạt mục tiêu quỹ.`}
          </p>
          {receipt.reserveUsedVnd > 0 && (
            <p className="text-xs text-muted">Đã rút {vnd(receipt.reserveUsedVnd)} · Còn phải bù {vnd(Math.max(0, receipt.reserveUsedVnd - (view?.actuallyRefilledVnd ?? 0)))}.</p>
          )}
          {(r?.currentCommittedVnd ?? 0) > 0 && r && (
            <>
              <p className="text-xs text-muted">
                Có thể góp tối đa {vnd(r.currentCapacityAfterVnd)} kỳ này.
                {r.currentCommitmentGapVnd > 0 && ` Thiếu ${vnd(r.currentCommitmentGapVnd)} so với kế hoạch.`}
              </p>
              <Button variant="secondary" href="/app/debit">Xem kỳ góp sau khoản chi</Button>
            </>
          )}
          <PlannerDetails title="Chi tiết biên nhận">
            <p className="text-xs">Số dư ví sau chi: {vnd(receipt.walletAfterVnd)}</p>
            <p className="text-xs break-all">Mã giao dịch: {receipt.expenseTxId}</p>
          </PlannerDetails>
          {recovery && (
            <Button variant="secondary" disabled={busy} onClick={() => view && void run(async () => {
              setLatestRecovery(await api.recovery(view.caseId));
              accept(await api.read(view.caseId));
            })}>
              Cập nhật lịch bù
            </Button>
          )}
          <Button disabled={busy} onClick={restart}>Kiểm tra khoản chi khác</Button>
        </Card>
      ) : (
        <fieldset disabled={busy} className="space-y-3 text-sm">
          <PlannerDetails title="Nhập bằng câu mô tả">
            <div className="space-y-2.5">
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
                Đọc nội dung và tính thử
              </Button>
            </div>
          </PlannerDetails>

          {hint && <AiBubble><p className="text-xs leading-relaxed">{hint}</p></AiBubble>}
          {ambiguousHint && <Notice tone="warn">{ambiguousHint}</Notice>}

          {paidStory ? (
            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" href="/app/cash-flow/detail">Xem giao dịch</Button>
              <Button onClick={restart}>Kiểm tra khoản khác</Button>
            </div>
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
                <PlannerDetails title="Các hóa đơn đã chừa tiền">
                  <ul className="space-y-1">
                    {availableBills.map((bill) => (
                      <li className="text-xs" key={bill.id}>{bill.name} · {vnd(bill.amountVnd)} · {displayDate(bill.dueDate)}</li>
                    ))}
                  </ul>
                </PlannerDetails>
              )}

              <div className="space-y-2.5">
                <Checkbox
                  checked={terms.calendarReviewed}
                  onChange={(checked) => change({ calendarReviewed: checked })}
                  className="text-xs"
                >
                  Tôi đã kiểm tra lịch thu chi.
                </Checkbox>
                <Checkbox
                  checked={terms.allowReserve}
                  onChange={(checked) => change({ allowReserve: checked })}
                  className="text-xs"
                >
                  Cho dùng quỹ dự phòng nếu ví thiếu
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
          {!receipt && (
            <>
              {r.funding.status === "NEEDS_INPUT" && (
                <Notice tone="info">
                  <strong>Cần xác nhận lịch hoặc điều kiện chi.</strong>{" "}
                  <Link href="/app/cash-flow?view=schedule" className="font-semibold underline">Kiểm tra lịch thu chi</Link>
                  <PlannerDetails title="Xem việc cần kiểm tra">
                    <ul className="list-disc space-y-1 pl-4 text-xs">
                      {r.funding.questions.map((q, index) => <li key={index}>{q}</li>)}
                    </ul>
                  </PlannerDetails>
                </Notice>
              )}

              {r.riskLockWarning && (
                <Notice tone={r.triggersRiskLock ? "danger" : "warn"}>
                  {r.riskLockWarning}
                </Notice>
              )}

              {r.funding.status !== "NEEDS_INPUT" && compareSources && alternatives && (
                <section className="space-y-2">
                  <h2 className="text-xs font-semibold uppercase tracking-wide text-muted">
                    So sánh nguồn tiền
                  </h2>
                  <div className="grid grid-cols-1 gap-2 min-[340px]:grid-cols-2">
                    <AlternativeCard
                      title="Giữ nguyên quỹ"
                      option={alternatives.keepReserve}
                      active={!terms.allowReserve}
                      disabled={busy}
                      onSelect={() => void applyReserveChoice(false)}
                    />
                    <AlternativeCard
                      title="Cho dùng quỹ nếu thiếu"
                      option={alternatives.useReserve}
                      active={terms.allowReserve}
                      disabled={busy}
                      onSelect={() => void applyReserveChoice(true)}
                    />
                  </div>
                </section>
              )}

              {r.funding.status !== "NEEDS_INPUT" && <Card className="space-y-2 border border-line text-xs">
                <h2 className="text-sm font-semibold text-ink">
                  {r.funding.status === "FEASIBLE" ? "Đủ tiền · Chưa chi" : "Chưa đủ tiền"}
                </h2>
                <p className="tnum text-muted">
                  Từ ví {vnd(r.funding.fromWalletVnd)} · Từ quỹ {vnd(r.funding.fromReserveVnd)}
                  {r.funding.missingVnd > 0 && ` · Thiếu ${vnd(r.funding.missingVnd)}`}
                </p>
                {r.funding.baselineShortfallVnd > 0 && (
                  <Notice tone="warn">Lịch đã thiếu {vnd(r.funding.baselineShortfallVnd)} trước khoản chi này.</Notice>
                )}
                {r.funding.availableAfterPaymentVnd != null && (
                  <p className="tnum text-ink">
                    Số tiền có thể dùng sau chi <strong>{vnd(r.funding.availableAfterPaymentVnd)}</strong>
                    <span className="block text-muted">Đã chừa các khoản phải trả trong lịch.</span>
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
              </Card>}
            </>
          )}

          {recovery && (
            <section className="space-y-2.5">
              <h2 className="text-sm font-semibold text-ink">Lịch bù quỹ và mục tiêu</h2>
              {!latestRecovery && r.earlierRefillVnd > 0 && (
                <Notice tone="info">
                  Lịch bù chung đã bao gồm <strong className="tnum">{vnd(r.earlierRefillVnd)}</strong> chưa bù từ các khoản chi trước.
                </Notice>
              )}
              <p className="text-xs text-muted">
                Ngân sách từ kỳ tới: <strong className="tnum text-ink">{vnd(recovery.budgetVnd)}/kỳ</strong>.
              </p>
              {recovery.commitmentGapVnd > 0 && (
                <Notice tone="warn">
                  Mỗi kỳ thiếu <strong className="tnum">{vnd(recovery.commitmentGapVnd)}</strong> để giữ toàn bộ mức góp cũ.
                </Notice>
              )}
              <PlannerDetails title="Giả định tính lịch bù"><p className="text-xs">{recovery.note}</p></PlannerDetails>
              {recovery.keep && <ScenarioCard title="Giữ mức góp mục tiêu" value={recovery.keep} periods={recovery.periods} />}
              {recovery.refillFirst && (
                <ScenarioCard
                  title="Ưu tiên bù quỹ"
                  value={recovery.refillFirst}
                  periods={recovery.periods}
                  accent
                />
              )}
            </section>
          )}

          {!receipt && view && !view.terms.deferred && <>
            {r.planPreview && <ExpensePlanPreviewCard preview={r.planPreview} />}
            {r.planId && <Button variant="secondary" disabled={busy || r.funding.status !== "FEASIBLE"}
              onClick={() => void run(async () => accept(await api.planPreview(view)))}>Tính lại kế hoạch theo phương án này</Button>}
            <Button variant="secondary" disabled={busy}
              onClick={() => void run(async () => accept(await api.preview({ ...view.terms, deferred: true, planAdjustmentRequested: false }, view)))}>Hoãn khoản chi, giữ kế hoạch</Button>
          </>}
          {!receipt && view && r.funding.status === "FEASIBLE" && (
            r.today === terms.dueDate ? (
              <Button disabled={busy} onClick={() => void run(async () => accept(await api.confirm(view)))}>
                Xác nhận chi {vnd(terms.amountVnd)} trên ví mô phỏng
              </Button>
            ) : (
              <Notice tone="info">
                Đến ngày {displayDate(terms.dueDate)}, mở lại phiếu để tính và xác nhận.
              </Notice>
            )
          )}
        </div>
      )}
    </PlannerScreen>
  );
}
