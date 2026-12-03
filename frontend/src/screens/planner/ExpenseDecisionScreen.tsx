"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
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
import { dateInVietnamese, vnd } from "@/core/format";
import { useQueryParam } from "@/lib/useQueryParam";
import { inputClass, MissingCashflow, PlannerDetails, PlannerScreen, type SessionProps } from "./shared";
import { ExpensePlanPreviewCard } from "./ExpensePlanPreviewCard";
import { ExpenseFundingSchedule } from "./ExpenseFundingSchedule";
import { concertExpense } from "./expensePresets";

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
        Bù quỹ kỳ tới: <strong className="tnum text-ink">{vnd(value.nextRefillVnd)}</strong> · Sau {periods} kỳ còn{" "}
        <strong className="tnum text-ink">{vnd(value.outstandingVnd)}</strong>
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
          {option.fromWalletVnd > 0 && <p className="tnum">Từ ví <strong className="text-ink">{vnd(option.fromWalletVnd)}</strong></p>}
          {option.fromReserveVnd > 0 && (
            <>
              <p className="tnum">Rút quỹ <strong className="text-ink">{vnd(option.fromReserveVnd)}</strong></p>
              <p className="tnum">Quỹ còn {vnd(option.reserveAfterVnd)}</p>
            </>
          )}
        </div>
        {option.triggersRiskLock && (
          <p className="text-[11px] font-medium text-danger-700">Mức rủi ro được phép sẽ giảm khi quỹ dự phòng thiếu.</p>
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
  const router = useRouter();
  const inFlight = useRef(false);
  const resultHeading = useRef<HTMLHeadingElement>(null);
  const focusAfterPreview = useRef(false);
  const key = "piggy.expense:" + sessionId;
  const requestedCaseId = useQueryParam("caseId");
  const requestedPreset = useQueryParam("preset");
  const startsConcertDraft = requestedPreset === concertExpense.id && !requestedCaseId;
  const backHref = startsConcertDraft ? "/app/debit" : "/app/plan";
  const [ctx, setCtx] = useState<ExpenseContextView | null>(null);
  const [missingCashflow, setMissingCashflow] = useState(false);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [terms, setTerms] = useState<ExpenseTerms>(() => defaults());
  const [latestRecovery, setLatestRecovery] = useState<ExpenseView["review"]["recovery"]>(null);
  const [view, setView] = useState<ExpenseView | null>(null);
  const scheduleHref = `/app/cash-flow?view=schedule${view ? `&caseId=${encodeURIComponent(view.caseId)}` : ""}`;
  const [story, setStory] = useState("");
  const [hint, setHint] = useState("");
  const [ambiguousHint, setAmbiguousHint] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);
  const [dirty, setDirty] = useState(false);
  const [paidStory, setPaidStory] = useState(false);
  const pendingCaseId = view && !view.receipt && !view.terms.deferred ? view.caseId : null;
  const pendingRevision = pendingCaseId ? view?.revision : undefined;

  useEffect(() => {
    let active = true;
    async function restore() {
      try {
        const client = expenseApi(sessionId);
        const id = startsConcertDraft ? null : requestedCaseId || sessionStorage.getItem(key);
        const [contextResult, savedResult] = await Promise.allSettled([
          client.context(),
          id ? client.read(id) : Promise.resolve(null),
        ]);
        if (!active) return;
        if (contextResult.status === "fulfilled") {
          setCtx(contextResult.value);
          setMissingCashflow(false);
          if (startsConcertDraft) {
            setView(null);
            setTerms({ ...defaults(contextResult.value.today), amountVnd: concertExpense.amountVnd });
          } else if (savedResult.status !== "fulfilled" || !savedResult.value) {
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
          setDirty(false);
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
  }, [key, loadAttempt, requestedCaseId, sessionId, startsConcertDraft]);

  useEffect(() => {
    if (!pendingCaseId || dirty) return;
    let active = true;
    function refreshOnFocus() {
      if (inFlight.current || !pendingCaseId) return;
      const client = expenseApi(sessionId);
      void Promise.all([client.read(pendingCaseId), client.context()]).then(([next, context]) => {
        if (!active || inFlight.current) return;
        setView(next);
        setTerms(next.terms);
        setCtx(context);
      }).catch(() => {
        // Confirmation still checks the current balance on the server.
      });
    }
    window.addEventListener("focus", refreshOnFocus);
    return () => {
      active = false;
      window.removeEventListener("focus", refreshOnFocus);
    };
  }, [dirty, pendingCaseId, pendingRevision, sessionId]);

  function change(patch: Partial<ExpenseTerms>) {
    setTerms((old) => ({ ...old, ...patch }));
    setDirty(true);
    setError("");
  }

  async function run(task: () => Promise<void>) {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError("");
    try {
      await task();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không xử lý được yêu cầu.");
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  useEffect(() => {
    if (!focusAfterPreview.current || !resultHeading.current) return;
    focusAfterPreview.current = false;
    resultHeading.current.focus();
  }, [view]);

  function accept(next: ExpenseView, focus = false) {
    focusAfterPreview.current = focus;
    setView(next);
    setTerms(next.terms);
    setDirty(false);
    sessionStorage.setItem(key, next.caseId);
  }

  function restart() {
    sessionStorage.removeItem(key);
    if (requestedCaseId || startsConcertDraft) router.replace("/app/expense", { scroll: false });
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
      const nextDueDate = result.dueDate ?? "";
      const nextAmount = result.amountVnd ?? 0;
      const nextTerms: ExpenseTerms = {
        ...terms,
        amountVnd: nextAmount,
        dueDate: nextDueDate,
        allowReserve: result.allowReserve ?? false,
        protectedBillIds: matchedIds,
        flexibleGoalId: result.matchedFlexibleGoalId ?? null,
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
        setHint("Theo mô tả, khoản này đã trả. Hãy đối chiếu lịch sử giao dịch trước khi chi thêm.");
        return;
      }

      const hasAmount = Number.isSafeInteger(nextAmount) && nextAmount > 0;
      setHint(!hasAmount ? "Nhập số tiền cần chi." : !nextDueDate ? "Chọn ngày cần trả." : "");
      if (hasAmount && nextDueDate) {
        accept(await api.preview(nextTerms, view), true);
      }
    });
  }

  async function applyReserveChoice(allowReserve: boolean) {
    const nextTerms: ExpenseTerms = { ...terms, allowReserve };
    await run(async () => {
      accept(await api.preview(nextTerms, view), true);
    });
  }

  const r = !dirty && !view?.requiresRefresh ? view?.review : undefined;
  const recovery = r && (r.funding.fromReserveVnd > 0 || r.earlierRefillVnd > 0)
    ? latestRecovery ?? r.recovery
    : null;
  const availableBills = r?.funding.bills ?? ctx?.bills ?? [];
  const availableGoals = r?.goals ?? ctx?.goals ?? [];
  const alternatives = r?.alternatives;
  const compareSources = alternatives && alternatives.keepReserve.fromReserveVnd !== alternatives.useReserve.fromReserveVnd;
  const receipt = view?.receipt;
  const receiptAvailable = receipt?.availableAfterVnd ??
    (receipt && r ? Math.max(0, r.funding.walletCapacityVnd - r.funding.fromWalletVnd) : undefined);

  if (missingCashflow) {
    return (
      <PlannerScreen title="Kiểm tra khoản chi gấp" back={backHref}>
        <MissingCashflow title="Nhập thu chi trước khi kiểm tra khoản chi gấp." />
      </PlannerScreen>
    );
  }

  if (!ctx && !view) {
    return (
      <PlannerScreen title="Kiểm tra khoản chi gấp" back={backHref}>
        {busy ? <p role="status" className="text-sm text-muted">Đang tải số tiền có thể dùng…</p> : (
          <>
            <Notice tone="warn" role="alert">Chưa tải được dữ liệu thu chi.</Notice>
            <Button type="button" variant="secondary" onClick={() => {
              setBusy(true);
              setError("");
              setLoadAttempt((attempt) => attempt + 1);
            }}>Thử tải lại</Button>
          </>
        )}
      </PlannerScreen>
    );
  }

  return (
    <PlannerScreen title="Kiểm tra khoản chi gấp" back={backHref}>
      {ctx && !receipt && (
        <Card className="space-y-2 border border-line">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-ink">Số tiền có thể dùng hôm nay</h2>
          </div>
          {ctx.availableTodayVnd == null ? (
            <p className="text-sm text-muted">Cần bổ sung lịch thu chi để tính khoản này.</p>
          ) : <>
            <p className="text-xl font-semibold wrap-anywhere tnum">{vnd(ctx.availableTodayVnd)}</p>
            {ctx.walletVnd > ctx.availableTodayVnd &&
              <p className="text-xs text-muted">Đã chừa {vnd(ctx.walletVnd - ctx.availableTodayVnd)} trong ví cho các khoản phải trả.</p>}
          </>}
          <div className="flex flex-wrap justify-between gap-x-2 border-t border-line pt-2 text-sm text-muted">
            <span>Số dư ví mô phỏng</span><strong className="tnum">{vnd(ctx.walletVnd)}</strong>
          </div>
          {!ctx.scheduleReady && (
            <Link className="inline-flex min-h-9 items-center text-xs font-semibold text-visor-700 underline" href={scheduleHref}>
              Kiểm tra lịch thu chi
            </Link>
          )}
          <PlannerDetails title="Quỹ dự phòng khả dụng"><p className="text-xs">{vnd(ctx.reserveVnd)}</p></PlannerDetails>
        </Card>
      )}

      {receipt ? (
        <Card className="space-y-3 border border-line">
          <Notice tone="success">Đã chi <strong>{vnd(receipt.paidVnd)}</strong> trên ví mô phỏng.</Notice>
          <div className="grid grid-cols-3 gap-2 text-xs">
            <div className="rounded-field border border-line bg-canvas p-2">
              <p className="text-[11px] text-muted">Tiền ví còn dùng được</p>
              <p className="mt-0.5 text-sm font-semibold text-ink tnum">{vnd(receiptAvailable ?? 0)}</p>
            </div>
            <div className="rounded-field border border-line bg-canvas p-2">
              <p className="text-[11px] text-muted">Quỹ dự phòng còn lại</p>
              <p className="mt-0.5 text-sm font-semibold text-ink tnum">{vnd(receipt.reserveAfterVnd)}</p>
            </div>
            <div className="rounded-field border border-line bg-canvas p-2">
              <p className="text-[11px] text-muted">Cần bù lại vào quỹ</p>
              <p className="mt-0.5 text-sm font-semibold text-visor-800 tnum">
                {vnd(Math.max(0, receipt.reserveUsedVnd - (view?.actuallyRefilledVnd ?? 0)))}
              </p>
            </div>
          </div>
          {(r?.currentCommittedVnd ?? 0) > 0 && r && (
            <>
              <p className="rounded-field bg-visor-50/70 px-2.5 py-2 text-xs text-ink">
                {r.currentCapacityAfterVnd === 0
                  ? (receipt.reserveUsedVnd > 0
                    ? "Kỳ này tạm dừng góp mục tiêu (0 đ) để ưu tiên bù quỹ dự phòng."
                    : "Kỳ này tạm dừng góp mục tiêu (0 đ) sau khoản chi.")
                  : `Kỳ này có thể góp tối đa ${vnd(r.currentCapacityAfterVnd)} cho mục tiêu.`}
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
          <PlannerDetails open title="Mô tả khoản chi bằng lời">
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
                Đọc mô tả khoản chi
              </Button>
            </div>
          </PlannerDetails>

          {hint && <Notice tone="info">{hint}</Notice>}
          {ambiguousHint && <Notice tone="warn">{ambiguousHint}</Notice>}

          {paidStory ? (
            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" href="/app/cash-flow/detail">Xem giao dịch</Button>
              <Button onClick={restart}>Kiểm tra khoản khác</Button>
            </div>
          ) : (
            <Card className="space-y-3 border border-line">
              {startsConcertDraft && <p className="text-sm font-semibold text-ink">{concertExpense.label}</p>}
              <div className="grid min-w-0 grid-cols-1 gap-3 @min-[540px]:grid-cols-2">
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
                  <span className="flex flex-wrap items-baseline justify-between gap-x-2 text-xs text-muted">
                    <span className="font-semibold">Ngày cần trả</span>
                    {terms.dueDate && <span aria-hidden>{dateInVietnamese(terms.dueDate)}</span>}
                  </span>
                  <input
                    aria-label="Ngày cần trả"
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
                  checked={terms.allowReserve}
                  onChange={(checked) => change({ allowReserve: checked })}
                  className="text-xs"
                >
                  Cho dùng quỹ dự phòng nếu ví thiếu
                </Checkbox>
              </div>

              <PlannerDetails title="Điều chỉnh tiền giữ lại và lịch bù">
                <label className="block space-y-1">
                  <span className="text-xs font-semibold text-muted">Tiền muốn giữ thêm trong ví (đ)</span>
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
                  <span className="text-xs font-semibold text-muted">Góp tối đa mỗi kỳ sau (đ)</span>
                  <input
                    type="number"
                    className={inputClass}
                    value={terms.futureBudgetCapVnd ?? ""}
                    placeholder="Theo dòng tiền và kế hoạch hiện tại"
                    onChange={(e) => change({ futureBudgetCapVnd: e.target.value === "" ? null : Number(e.target.value) })}
                  />
                </label>
                <label className="block space-y-1">
                  <span className="text-xs font-semibold text-muted">Số kỳ tính lịch bù</span>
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
                onClick={() => void run(async () => {
                  accept(await api.preview(terms, view), true);
                })}
              >
                Kiểm tra nguồn tiền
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

      {view?.requiresRefresh && (
        <Notice tone="warn" role="alert">
          <p>Phiếu chi hết hiệu lực vì dữ liệu đã thay đổi. Hãy tính lại trước khi xác nhận.</p>
          <Button size="sm" variant="secondary" disabled={busy} onClick={() => void run(async () => {
            accept(await api.preview(terms, view), true);
            setCtx(await api.context());
          })}>Tính lại phiếu chi</Button>
        </Notice>
      )}
      {r && (
        <section aria-labelledby="expense-result" className="space-y-3 text-sm">
          <h2 id="expense-result" ref={resultHeading} tabIndex={-1} className="text-sm font-semibold">
            {receipt ? "Ảnh hưởng sau khi chi" : "Kết quả kiểm tra"}
          </h2>
          {!receipt && (
            <>
              <ExpenseFundingSchedule
                events={r.funding.scheduleEvents}
                dependsOnExpectedIncome={r.funding.status === "FEASIBLE" && r.funding.dependsOnExpectedIncome}
                scheduleHref={scheduleHref}
              />
              {r.funding.status === "NEEDS_INPUT" && (
                <Notice tone="info">
                  <strong>Cần thêm thông tin để tính khoản chi.</strong>
                  <PlannerDetails title="Xem thông tin còn thiếu">
                    <ul className="list-disc space-y-1 pl-4 text-xs">
                      {r.funding.questions.map((q, index) => <li key={index}>{q}</li>)}
                    </ul>
                  </PlannerDetails>
                  <Link href={scheduleHref} className="inline-flex min-h-9 items-center font-semibold underline">Kiểm tra lịch thu chi</Link>
                </Notice>
              )}

              {r.riskLockWarning && (
                <Notice tone={r.triggersRiskLock ? "danger" : "warn"}>
                  {r.riskLockWarning}
                </Notice>
              )}

              {r.funding.status !== "NEEDS_INPUT" && compareSources && alternatives && (
                <section className="space-y-2">
                  <h3 className="text-sm font-semibold">Chọn cách chi</h3>
                  <div className="grid min-w-0 grid-cols-1 gap-2 @min-[540px]:grid-cols-2">
                    <AlternativeCard
                      title="Chỉ dùng tiền trong ví"
                      option={alternatives.keepReserve}
                      active={!terms.allowReserve}
                      disabled={busy}
                      onSelect={() => void applyReserveChoice(false)}
                    />
                    <AlternativeCard
                      title="Dùng thêm quỹ dự phòng"
                      option={alternatives.useReserve}
                      active={terms.allowReserve}
                      disabled={busy}
                      onSelect={() => void applyReserveChoice(true)}
                    />
                  </div>
                </section>
              )}

              {r.funding.status !== "NEEDS_INPUT" && <Card className="space-y-2 border border-line text-xs">
                <h3 className="text-sm font-semibold text-ink">
                  {r.funding.status === "FEASIBLE" ? "Đủ tiền · Chưa chi"
                    : r.funding.missingVnd > 0 ? `Còn thiếu ${vnd(r.funding.missingVnd)}` : "Chưa đủ tiền để chi"}
                </h3>
                <div className="space-y-1 tnum text-muted">
                  {r.today === terms.dueDate && (
                    <p>Chừa trong ví theo lịch <strong>{vnd(Math.max(0, r.walletVnd - r.funding.walletCapacityVnd))}</strong></p>
                  )}
                  <p>Tiền dùng được từ ví <strong>{vnd(r.funding.walletCapacityVnd)}</strong></p>
                </div>
                {!compareSources && (
                  <p className="tnum text-muted">
                    Từ ví {vnd(r.funding.fromWalletVnd)}
                    {r.funding.fromReserveVnd > 0 && ` · Từ quỹ ${vnd(r.funding.fromReserveVnd)}`}
                  </p>
                )}
                {r.funding.baselineShortfallVnd > 0 && (
                  <Notice tone="warn">Lịch đã thiếu {vnd(r.funding.baselineShortfallVnd)} trước khoản chi này.</Notice>
                )}
                {r.funding.availableAfterPaymentVnd != null && (
                  <p className="tnum text-ink">
                    Số tiền có thể dùng sau chi <strong>{vnd(r.funding.availableAfterPaymentVnd)}</strong>
                  </p>
                )}
                {!!r.currentCommittedVnd && (
                  <div className="space-y-1 border-t border-line pt-2">
                    <p className="tnum text-muted">{r.currentCommitmentGapVnd > 0
                      ? `Nếu chi, có thể góp ${vnd(r.currentCapacityAfterVnd)} trong kỳ này. Mức góp theo kế hoạch là ${vnd(r.currentCommittedVnd)}.`
                      : "Khoản chi này vẫn cho phép giữ mức góp kỳ này."}</p>
                    <PlannerDetails title="Mức góp từng mục tiêu">
                      {r.currentGoals.map((g) => (
                        <p key={g.goalId} className="tnum text-muted">
                          <strong className="text-ink">{g.title}</strong> · {vnd(g.plannedVnd)} →{" "}
                          {g.afterVnd === null ? "cần tính lại" : vnd(g.afterVnd)}
                        </p>
                      ))}
                    </PlannerDetails>
                  </div>
                )}
              </Card>}
            </>
          )}

          {recovery && (
            <PlannerDetails title="Xem lịch bù quỹ và mức góp">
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
            </PlannerDetails>
          )}

          {!receipt && view && !view.terms.deferred && <>
            {r.planPreview && <ExpensePlanPreviewCard preview={r.planPreview} />}
            {r.planId && <Button variant="secondary" disabled={busy || r.funding.status !== "FEASIBLE"}
              onClick={() => void run(async () => accept(await api.planPreview(view)))}>Tính lại kế hoạch theo phương án này</Button>}
            <Button variant="secondary" disabled={busy}
              onClick={() => void run(async () => accept(await api.preview({ ...view.terms, deferred: true, planAdjustmentRequested: false }, view)))}>Hoãn khoản chi, giữ kế hoạch</Button>
          </>}
          {!receipt && view && !view.terms.deferred && r.funding.status === "FEASIBLE" && (
            r.today === terms.dueDate ? (
              <Button disabled={busy} onClick={() => void run(async () => {
                const confirmed = await api.confirm(view);
                accept(confirmed);
                if (confirmed.requiresRefresh) setCtx(await api.context());
              })}>
                Xác nhận chi {vnd(terms.amountVnd)} trên ví mô phỏng
              </Button>
            ) : (
              <Notice tone="info">
                Đến ngày {displayDate(terms.dueDate)}, mở lại phiếu để tính và xác nhận.
              </Notice>
            )
          )}
        </section>
      )}
    </PlannerScreen>
  );
}
