"""Deterministic cashflow profiling, with one optional batch categorizer call."""

import logging
import math
import re
import unicodedata
from collections import defaultdict
from collections.abc import Callable
from datetime import date
from fractions import Fraction

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DemoSession, CashflowTransactionMeta, ConsentRecord, UserCategoryRule
from app.schemas.planner import (
    ExpenseHistoryItem,
    CashflowAnalyzeRequest,
    CashflowAnalyzeResponse,
    CashflowBasis,
    CashflowCategory,
    CashflowLeak,
    EmergencyFundStatus,
    ManualCashflowInput,
    ManualCashflowRequired,
    ProductId,
    UncategorizedReviewItem,
)
from app.services.errors import DomainValidationError
from app.services.ledger_service import lock_session, require_vnd
from app.services.persona_seed import PERSONAS, seed_persona
from app.services.planner_contracts import CashflowNotConfiguredError
from app.services.policy_loader import PlannerPolicy, load_policy
from app.services.sandbox_adapter import (
    ObservedTransaction,
    SandboxAdapter,
    month_start,
    planning_date,
)

BatchCategorizer = Callable[[list[ObservedTransaction]], dict[str, tuple[str, float]]]
EXPENSES = {
    CashflowCategory.EXPENSE_FIXED,
    CashflowCategory.EXPENSE_DINING,
    CashflowCategory.EXPENSE_SHOPPING,
    CashflowCategory.EXPENSE_OTHER,
    CashflowCategory.UNCATEGORIZED,
}


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower().replace("đ", "d"))
    return " ".join(
        re.sub(
            r"[^a-z0-9]+", " ", "".join(c for c in text if not unicodedata.combining(c))
        ).split()
    )


def _rounding_unit(amount_vnd: int, default_unit: int) -> int:
    """Use 50k steps for plans/surpluses under 3M VND and 100k steps above (BR-04)."""
    return 50_000 if 0 < amount_vnd < 3_000_000 else default_unit


def _emergency_target_vnd(config: dict, fixed_expenses: int, default_months: int) -> int:
    target = config.get("ef_assessed_target_vnd")
    if target is not None:
        return target
    months = config.get("ef_target_months") or default_months
    return round(fixed_expenses * Fraction(str(months)))


class CashflowService:
    def __init__(
        self,
        db: Session,
        policy: PlannerPolicy | None = None,
        *,
        today: date | None = None,
        categorizer: BatchCategorizer | None = None,
    ):
        self.db, self.policy = db, policy or load_policy()
        self.today, self.categorizer = today or planning_date(), categorizer
        self.adapter = SandboxAdapter(db)

    def _lock_planning_consent(self, session_id: str) -> ConsentRecord:
        self.adapter.ensure_session(session_id)
        lock_session(self.db, session_id)
        consent = self.db.scalar(
            select(ConsentRecord)
            .where(
                ConsentRecord.demo_session_id == session_id,
                ConsentRecord.purpose == "PLANNING",
            )
            .execution_options(populate_existing=True)
        )
        if consent is None:
            consent = ConsentRecord(demo_session_id=session_id, purpose="PLANNING")
            self.db.add(consent)
        return consent

    def revoke_read_consent(self, session_id: str):
        consent = self._lock_planning_consent(session_id)
        consent.granted = False
        self.db.flush()
        if (consent.configuration_json or {}).get("manual") is not None:
            return self.analyze(session_id)
        return ManualCashflowRequired(
            status="MANUAL_CASHFLOW_REQUIRED", session_id=session_id
        )

    def configure(self, session_id: str, request: CashflowAnalyzeRequest):
        if any(row.date > self.today for row in request.override_transactions):
            raise DomainValidationError("Cashflow history cannot contain future dates")
        consent = self._lock_planning_consent(session_id)
        consent.granted = request.consent_granted
        configuration = dict(consent.configuration_json or {})
        configuration["manual"] = (
            request.manual_cashflow.model_dump() if request.manual_cashflow else None
        )
        if request.manual_cashflow is None and request.consent_granted:
            if request.override_transactions:
                configuration["import_batch"] = self.adapter.import_history(
                    session_id, request.override_transactions
                )
                configuration["one_off_transaction_ids"] = list((consent.configuration_json or {}).get("one_off_transaction_ids", []))
            elif not configuration.get("import_batch"):
                seed_persona(self.adapter, session_id, request.persona_id, self.today)
        consent.configuration_json = configuration
        self.db.flush()
        if not request.consent_granted and request.manual_cashflow is None:
            return ManualCashflowRequired(
                status="MANUAL_CASHFLOW_REQUIRED", session_id=session_id
            )
        return self.analyze(session_id)

    def analyze(
        self, session_id: str, shock_amount_vnd: int = 0
    ) -> CashflowAnalyzeResponse:
        require_vnd(shock_amount_vnd)
        consent = self.db.scalar(
            select(ConsentRecord).where(
                ConsentRecord.demo_session_id == session_id,
                ConsentRecord.purpose == "PLANNING",
            )
        )
        if consent is None:
            raise CashflowNotConfiguredError(
                "Configure consent or manual cashflow first"
            )
        manual = consent.configuration_json.get("manual")
        cfg = self.policy.cashflow
        unit = cfg.rounding_unit_vnd
        if manual is not None:
            values = ManualCashflowInput.model_validate(manual)
            persisted_shock = (
                consent.configuration_json.get("manual_shock_vnd", 0)
                if consent.configuration_json.get("manual_adjustment_month")
                == month_start(self.today).isoformat()
                else 0
            )
            regular_safe = max(0, values.income_stable_vnd - values.expense_fixed_vnd - values.expense_var_avg_vnd)
            regular_unit = _rounding_unit(regular_safe, cfg.rounding_unit_vnd)
            safe = max(0, regular_safe - persisted_shock - shock_amount_vnd)
            unit = _rounding_unit(safe, cfg.rounding_unit_vnd)
            target = _emergency_target_vnd(
                consent.configuration_json, values.expense_fixed_vnd, cfg.emergency_fund_months
            )
            non_ef_ttt = int((consent.configuration_json or {}).get("non_ef_ttt_vnd", 0))
            current = (
                max(
                    0,
                    self.adapter.bucket_balances(session_id).get(
                        ProductId.TUI_THAN_TAI, 0
                    )
                    - non_ef_ttt,
                )
                if consent.granted
                else 0
            )
            result = CashflowAnalyzeResponse(
                session_id=session_id,
                **values.model_dump(),
                safe_surplus_vnd=safe // unit * unit,
                one_off_expense_vnd=persisted_shock,
                regular_safe_surplus_vnd=regular_safe // regular_unit * regular_unit,
                volatility_flag=False,
                emergency_fund=EmergencyFundStatus(
                    target_vnd=target,
                    current_vnd=current,
                    is_sufficient=current >= target,
                ),
                leaks=self._leaks(
                    values.income_stable_vnd,
                    {CashflowCategory.EXPENSE_OTHER: values.expense_var_avg_vnd},
                    aggregate_only=True,
                ),
            )
            result._basis = CashflowBasis(
                source="số thu chi bạn nhập",
                variable_expenses_vnd=values.expense_var_avg_vnd,
                additional_expenses_vnd=persisted_shock + shock_amount_vnd,
                rounding_unit_vnd=unit,
            )
            return result
        if not consent.granted:
            raise CashflowNotConfiguredError("Read consent has been revoked")
        months = [
            month_start(self.today, offset)
            for offset in range(1 - cfg.window_months, 1)
        ]
        rows = self.adapter.history(
            session_id,
            months[0],
            self.today,
            consent.configuration_json.get("import_batch"),
        )
        one_off_ids = set(consent.configuration_json.get("one_off_transaction_ids", []))
        categories = self._classify(session_id, rows, one_off_ids=one_off_ids)
        one_off_expense = sum(row.amount_vnd for row in rows if row.tx_id in one_off_ids
            and row.direction == "OUTFLOW" and not row.internal and month_start(row.date) == month_start(self.today))
        income, fixed, variable = defaultdict(int), defaultdict(int), defaultdict(int)
        category_totals, review = defaultdict(int), []
        for row in rows:
            category = categories[row.tx_id]
            month = month_start(row.date)
            if category == CashflowCategory.INCOME_STABLE:
                income[month] += row.amount_vnd
            elif (
                row.direction == "OUTFLOW"
                and category != CashflowCategory.INTERNAL_TRANSFER
                and row.tx_id not in one_off_ids
            ):
                if category == CashflowCategory.EXPENSE_FIXED:
                    fixed[month] += row.amount_vnd
                else:
                    variable[month] += row.amount_vnd
                    category_totals[category] += row.amount_vnd
            if self._needs_review(row, category) and row.tx_id not in one_off_ids:
                review.append(
                    UncategorizedReviewItem(
                        tx_id=row.tx_id,
                        amount_vnd=row.amount_vnd,
                        date=row.date,
                        memo=row.memo,
                        suggested_options=[
                            CashflowCategory.EXPENSE_FIXED,
                            CashflowCategory.EXPENSE_OTHER,
                            "ONE_OFF",
                        ],
                    )
                )
        # A one-off (or a plan's internal transfer) must not add a zero-income
        # month to the averaging denominator and dilute regular expenses.
        active_months = sorted({month_start(row.date) for row in rows if not row.internal and row.tx_id not in one_off_ids}) or [months[-1]]
        # A month still in progress can have expenses before the first paycheck.
        income_months = active_months
        current_month = months[-1]
        if len(active_months) > 1 and active_months[-1] == current_month and not income[current_month]:
            income_months = active_months[:-1]
        monthly_income = [income[m] for m in income_months]
        mean = Fraction(sum(monthly_income), len(income_months))
        volatility = (
            Fraction(max(monthly_income) - min(monthly_income), 1) / mean
            if mean
            else Fraction(0)
        )
        volatile = volatility >= Fraction(str(cfg.volatility_threshold))
        sorted_income = sorted(monthly_income)
        # BR-01: use 3-month median as baseline income; fallback to min if < 3 months.
        stable = (
            sorted_income[len(sorted_income) // 2]
            if len(sorted_income) >= 3
            else min(sorted_income)
        )
        fixed_avg = math.ceil(Fraction(sum(fixed.values()), len(active_months)))
        variable_avg = math.ceil(Fraction(sum(variable.values()), len(active_months)))
        regular_safe = max(0, stable - fixed_avg - variable_avg)
        safe = max(0, regular_safe - one_off_expense - shock_amount_vnd)
        unit = _rounding_unit(safe, cfg.rounding_unit_vnd)
        target = _emergency_target_vnd(
            consent.configuration_json, fixed_avg, cfg.emergency_fund_months
        )
        non_ef_ttt = int((consent.configuration_json or {}).get("non_ef_ttt_vnd", 0))
        current = max(
            0,
            self.adapter.bucket_balances(session_id).get(ProductId.TUI_THAN_TAI, 0)
            - non_ef_ttt,
        )
        averages = {
            category: math.ceil(Fraction(amount, len(active_months)))
            for category, amount in category_totals.items()
        }
        leaks = self._leaks(stable, averages)
        leaking = {leak.category for leak in leaks}
        for meta in self.db.scalars(
            select(CashflowTransactionMeta).where(
                CashflowTransactionMeta.demo_session_id == session_id,
                CashflowTransactionMeta.transaction_id.in_([row.tx_id for row in rows]),
            )
        ):
            meta.is_overspending = CashflowCategory(meta.category) in leaking and meta.transaction_id not in one_off_ids
        self.db.flush()
        result = CashflowAnalyzeResponse(
            session_id=session_id,
            income_stable_vnd=stable,
            expense_fixed_vnd=fixed_avg,
            expense_var_avg_vnd=variable_avg,
            safe_surplus_vnd=safe // unit * unit,
            source_kind="HISTORY", one_off_expense_vnd=one_off_expense,
            regular_safe_surplus_vnd=regular_safe // _rounding_unit(regular_safe, cfg.rounding_unit_vnd) * _rounding_unit(regular_safe, cfg.rounding_unit_vnd),
            expense_transactions=[ExpenseHistoryItem(tx_id=row.tx_id, date=row.date, amount_vnd=row.amount_vnd,
                memo=row.memo, category=categories[row.tx_id], one_off=row.tx_id in one_off_ids)
                for row in sorted(rows, key=lambda row: (row.date, row.tx_id), reverse=True)
                if row.direction == "OUTFLOW" and not row.internal],
            volatility_flag=volatile,
            emergency_fund=EmergencyFundStatus(
                target_vnd=target, current_vnd=current, is_sufficient=current >= target
            ),
            leaks=leaks,
            uncategorized_review_items=sorted(
                review, key=lambda item: (-item.amount_vnd, item.tx_id)
            )[:3],
        )

        session = self.db.get(DemoSession, session_id)
        source = "lịch sử giao dịch ví mô phỏng"
        if consent.configuration_json.get("import_batch"):
            source = "lịch sử thu chi đã nhập và giao dịch phát sinh trên ví mô phỏng"
        elif session and session.seed_scenario in PERSONAS:
            source = f"lịch sử giao dịch mô phỏng của hồ sơ mẫu {session.display_name}"
        result._basis = CashflowBasis(
            source=source, variable_expenses_vnd=variable_avg,
            additional_expenses_vnd=one_off_expense + shock_amount_vnd, rounding_unit_vnd=unit,
            history_months=cfg.window_months,
        )
        return result

    def set_expense_treatment(self, session_id: str, tx_id: str, *, one_off: bool, confirm: bool):
        if confirm is not True:
            raise DomainValidationError("Explicit confirmation is required")
        consent = self._lock_planning_consent(session_id)
        config = dict(consent.configuration_json or {})
        if not consent.granted or config.get("manual") is not None:
            raise DomainValidationError("Historical expense classification requires history read consent")
        rows = self.adapter.history(session_id, month_start(self.today, 1-self.policy.cashflow.window_months),
            self.today, config.get("import_batch"))
        row = next((row for row in rows if row.tx_id == tx_id and row.direction == "OUTFLOW" and not row.internal), None)
        if row is None:
            raise DomainValidationError("Expense must belong to the current session and active history window")
        ids = set(config.get("one_off_transaction_ids", []))
        changed = (tx_id in ids) != one_off
        if one_off: ids.add(tx_id)
        else: ids.discard(tx_id)
        config["one_off_transaction_ids"] = sorted(ids)
        consent.configuration_json = config
        if changed:
            from app.models import AuditEvent
            self.db.add(AuditEvent(demo_session_id=session_id, actor_type="USER", actor_id=session_id,
                event_type="EXPENSE_TREATMENT_CONFIRMED", entity_type="TRANSACTION", entity_id=tx_id,
                metadata_json={"one_off": one_off, "amount_vnd": row.amount_vnd, "date": row.date.isoformat()}))
        self.db.flush()
        return self.analyze(session_id)

    def _leaks(
        self,
        income: int,
        averages: dict[CashflowCategory, int],
        *,
        aggregate_only: bool = False,
    ) -> list[CashflowLeak]:
        cfg = self.policy.cashflow
        single_cap = math.floor(Fraction(str(cfg.single_leak_warn_ratio)) * income)
        total_cap = math.floor(Fraction(str(cfg.var_expense_warn_ratio)) * income)
        cuts = {
            cat: 0 if aggregate_only else max(0, amount - single_cap)
            for cat, amount in averages.items()
        }
        extra = max(0, sum(averages.values()) - total_cap - sum(cuts.values()))
        for category in sorted(averages, key=lambda cat: (-averages[cat], cat.value)):
            added = min(extra, averages[category] - cuts[category])
            cuts[category] += added
            extra -= added
        return [
            CashflowLeak(
                category=cat,
                monthly_avg_vnd=averages[cat],
                ratio=averages[cat] / income if income else 0.0,
                suggested_cut_vnd=cut,
            )
            for cat, cut in sorted(cuts.items())
            if cut > 0
        ]

    def _classify(
        self, session_id: str, rows: list[ObservedTransaction], *, one_off_ids: set[str] | None = None
    ) -> dict[str, CashflowCategory]:
        one_off_ids = one_off_ids or set()
        existing = {
            m.transaction_id: m
            for m in self.db.scalars(
                select(CashflowTransactionMeta).where(
                    CashflowTransactionMeta.demo_session_id == session_id
                )
            ).all()
        }
        rules = self.db.scalars(
            select(UserCategoryRule)
            .where(UserCategoryRule.demo_session_id == session_id)
            .order_by(UserCategoryRule.created_at.desc(), UserCategoryRule.id)
        ).all()
        groups = defaultdict(list)
        for observed in rows:
            if (
                observed.direction == "OUTFLOW"
                and observed.memo.strip()
                and not observed.internal and observed.tx_id not in one_off_ids
            ):
                groups[(observed.counterparty_number, normalize(observed.memo))].append(
                    observed
                )

        def recurring(row):
            if row.direction != "OUTFLOW" or not row.memo.strip() or row.tx_id in one_off_ids:
                return False
            matches = groups[(row.counterparty_number, normalize(row.memo))]
            months = {
                month_start(item.date)
                for item in matches
                if abs(item.date.day - row.date.day) <= 3
                and abs(item.amount_vnd - row.amount_vnd) * 100 <= row.amount_vnd * 5
            }
            return len(months) >= 2

        labels, unknown = {}, []
        for row in rows:
            category, confidence = CashflowCategory.UNCATEGORIZED, 0.0
            if row.internal:
                category, confidence = CashflowCategory.INTERNAL_TRANSFER, 1.0
            elif (meta := existing.get(row.tx_id)) is not None:
                category, confidence = CashflowCategory(meta.category), meta.confidence
                if (
                    category == CashflowCategory.UNCATEGORIZED
                    and not meta.user_overridden
                    and recurring(row)
                ):
                    category, confidence = CashflowCategory.EXPENSE_FIXED, 1.0
            else:
                for rule in rules:
                    if (
                        rule.match_account_number == row.counterparty_number
                        and row.amount_vnd >= rule.amount_min_vnd
                        and (
                            rule.amount_max_vnd is None
                            or row.amount_vnd <= rule.amount_max_vnd
                        )
                        and (
                            rule.day_of_month_approx is None
                            or abs(row.date.day - rule.day_of_month_approx) <= 3
                        )
                    ):
                        category, confidence = (
                            CashflowCategory(rule.assigned_category),
                            1.0,
                        )
                        break
                if confidence == 0:
                    memo = normalize(row.memo)
                    if row.direction == "INFLOW":
                        if re.search(r"\b(luong|salary|payroll)\b", memo):
                            category, confidence = CashflowCategory.INCOME_STABLE, 1.0
                        elif re.search(r"\b(thuong|bonus)\b", memo):
                            category, confidence = CashflowCategory.INCOME_ONEOFF, 1.0
                    else:
                        for keywords, assigned in [
                            (
                                r"\b(tien nha|phong tro|thue nha|dien nuoc|tien dien|tien nuoc|internet|wifi|hoc phi|bao hiem|gui xe|rent)\b",
                                CashflowCategory.EXPENSE_FIXED,
                            ),
                            (
                                r"\b(shopee|tiktok|lazada|tiki|shopping|quan ao|mua sam)\b",
                                CashflowCategory.EXPENSE_SHOPPING,
                            ),
                            (
                                r"\b(grab food|grabfood|shopeefood|baemin|tra sua|ca phe|cafe|com trua|an uong|food|com|pho|bun)\b",
                                CashflowCategory.EXPENSE_DINING,
                            ),
                            (
                                r"\b(sieu thi|do dung|concert|winmart|bach hoa xanh|coopmart|grab|xanh sm|be)\b",
                                CashflowCategory.EXPENSE_OTHER,
                            ),
                        ]:
                            if re.search(keywords, memo):
                                category, confidence = assigned, 1.0
                                break
                if confidence == 0 and recurring(row):
                    category, confidence = CashflowCategory.EXPENSE_FIXED, 1.0
            if not self._compatible(row, category):
                category, confidence = CashflowCategory.UNCATEGORIZED, 0.0
            if (
                self.categorizer is not None
                and category == CashflowCategory.UNCATEGORIZED
                and row.memo.strip() and row.tx_id not in one_off_ids
                and (
                    row.tx_id not in existing or not existing[row.tx_id].user_overridden
                )
            ):
                unknown.append(row)
            labels[row.tx_id] = (category, confidence)
        if unknown and self.categorizer is not None:
            try:
                predictions = self.categorizer(unknown)
                for row in unknown:
                    try:
                        category, confidence = predictions[row.tx_id]
                        category = CashflowCategory(category)
                        if (
                            type(confidence) in (int, float)
                            and math.isfinite(confidence)
                            and 0.7 <= confidence <= 1
                            and self._compatible(row, category)
                        ):
                            labels[row.tx_id] = (category, float(confidence))
                    except (KeyError, TypeError, ValueError):
                        continue
            except Exception:  # noqa: BLE001 -- provider failures must keep safe labels
                logging.getLogger(__name__).warning(
                    "Batch categorization failed; retaining safe uncategorized labels"
                )
        for row in rows:
            category, confidence = labels[row.tx_id]
            meta = existing.get(row.tx_id)
            if meta is None:
                meta = CashflowTransactionMeta(
                    demo_session_id=session_id, transaction_id=row.tx_id
                )
                self.db.add(meta)
            meta.category, meta.confidence = category.value, confidence
            meta.is_fixed = category == CashflowCategory.EXPENSE_FIXED
            meta.needs_review = self._needs_review(row, category) and row.tx_id not in one_off_ids
        self.db.flush()
        return {key: value[0] for key, value in labels.items()}

    @staticmethod
    def _needs_review(row: ObservedTransaction, category: CashflowCategory) -> bool:
        return (
            row.direction == "OUTFLOW"
            and category == CashflowCategory.UNCATEGORIZED
            and row.amount_vnd > 500_000
        )

    @staticmethod
    def _compatible(row: ObservedTransaction, category: CashflowCategory) -> bool:
        if category == CashflowCategory.INTERNAL_TRANSFER:
            return row.internal
        if category == CashflowCategory.UNCATEGORIZED:
            return True
        return (
            category in EXPENSES
            if row.direction == "OUTFLOW"
            else category
            in {CashflowCategory.INCOME_STABLE, CashflowCategory.INCOME_ONEOFF}
        )
