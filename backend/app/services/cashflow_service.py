"""Deterministic cashflow profiling, with one optional batch categorizer call."""

import logging
import math
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from fractions import Fraction
from hashlib import sha256

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    CashflowTransactionMeta,
    ConsentRecord,
    DemoSession,
    Transaction,
    UserCategoryRule,
)
from app.schemas.planner import (
    CashflowAnalyzeRequest,
    CashflowAnalyzeResponse,
    CashflowBasis,
    CashflowCategory,
    CashflowCategoryBreakdown,
    CashflowCategoryPage,
    CashflowCategoryReviewUpdate,
    CashflowCategoryTotal,
    CashflowCategoryTransaction,
    CashflowLeak,
    CashflowMonthCategory,
    CashflowMonthTotals,
    CashflowReportCategory,
    CashflowSchedule,
    CashflowSchedulePosting,
    CashflowScheduleUpdate,
    Direction,
    EmergencyFundStatus,
    ManualCashflowInput,
    ManualCashflowRequired,
    OneOffExpenseItem,
    OneOffExpenseUpdate,
    ProductId,
    SimulateTransactionRequest,
    UncategorizedReviewItem,
)
from app.services.cashflow_schedule import build_schedule, normalize
from app.services.cashflow_taxonomy import compiled_taxonomy, recurring_signature
from app.services.cashflow_compat import one_off_flags
from app.services.emergency_reserve import earmarked_liquid_vnd
from app.services.errors import DomainValidationError
from app.services.ledger_service import lock_session, require_vnd
from app.services.one_off_expense import chat_expense_adjustment, is_one_off_memo
from app.services.persona_seed import PERSONAS, seed_persona
from app.services.planner_contracts import (
    CashflowNotConfiguredError,
    PlanVersionConflictError,
)
from app.services.policy_loader import PlannerPolicy, load_policy
from app.services.sandbox_adapter import (
    ObservedTransaction,
    SandboxAdapter,
    cashflow_calendar_date,
    month_start,
    planning_date,
)

BatchCategorizer = Callable[
    [list[ObservedTransaction]], dict[str, tuple[str, float] | tuple[str, float, str]]
]
EXPENSES = {
    CashflowCategory.EXPENSE_FIXED,
    CashflowCategory.EXPENSE_DINING,
    CashflowCategory.EXPENSE_SHOPPING,
    CashflowCategory.EXPENSE_OTHER,
    CashflowCategory.UNCATEGORIZED,
}


def _rounding_unit(amount_vnd: int, default_unit: int) -> int:
    """Use 50k steps for plans/surpluses under 3M VND and 100k steps above (BR-04)."""
    return 50_000 if 0 < amount_vnd < 3_000_000 else default_unit


def _period_budget(raw_surplus: int, expense: int, default_unit: int) -> int:
    remaining = max(0, raw_surplus - expense)
    unit = _rounding_unit(remaining, default_unit)
    return remaining // unit * unit


def _report_category(
    row: ObservedTransaction,
    category: CashflowCategory,
    flags: dict[str, bool],
) -> CashflowReportCategory:
    if (
        row.direction == "OUTFLOW" and not row.internal
        and flags.get(row.tx_id, is_one_off_memo(row.memo))
    ):
        return "ONE_OFF"
    return category


def _emergency_target_vnd(config: dict, fixed_expenses: int, default_months: int) -> int:
    target = config.get("ef_assessed_target_vnd")
    if target is not None:
        return target
    months = config.get("ef_target_months") or default_months
    return round(fixed_expenses * Fraction(str(months)))


def require_reviewed_cashflow(cashflow: CashflowAnalyzeResponse) -> None:
    if cashflow.uncategorized_review_items:
        raise PlanVersionConflictError("Hãy phân loại hết các giao dịch chưa rõ ở bước Dòng tiền trước khi lập kế hoạch hoặc góp tiền.")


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

    def _statement_rows(self, session_id: str, config: dict) -> list[ObservedTransaction]:
        return self.adapter.history(
            session_id, month_start(self.today, 1 - self.policy.cashflow.window_months),
            self.today, config.get("import_batch"),
        )

    @staticmethod
    def _with_reviewed_amounts(rows: list[ObservedTransaction], config: dict) -> list[ObservedTransaction]:
        amounts = config.get("cashflow_reviewed_amounts", {})
        return [replace(row, amount_vnd=amounts[row.tx_id]) if row.tx_id in amounts else row for row in rows]

    def category_transactions(
        self, session_id: str, direction: Direction, category: CashflowReportCategory,
        *, offset: int, limit: int,
    ) -> CashflowCategoryPage:
        lock_session(self.db, session_id)
        consent = self.db.scalar(select(ConsentRecord).where(
            ConsentRecord.demo_session_id == session_id,
            ConsentRecord.purpose == "PLANNING",
        ))
        if consent is None or not consent.granted or consent.configuration_json.get("manual") is not None:
            raise CashflowNotConfiguredError("Cần quyền đọc giao dịch để xem chi tiết thu chi.")
        config = consent.configuration_json
        rows = self._statement_rows(session_id, config)
        categories = self._classify(session_id, rows, {}, persist=False)
        rows = self._with_reviewed_amounts(rows, config)
        flags = one_off_flags(config)
        matching = [
            row for row in reversed(rows)
            if row.direction == direction and _report_category(row, categories[row.tx_id], flags) == category
        ]
        return CashflowCategoryPage(
            transactions=[
                CashflowCategoryTransaction(tx_id=row.tx_id, date=row.date, amount_vnd=row.amount_vnd, memo=row.memo)
                for row in matching[offset:offset + limit]
            ],
            total_count=len(matching),
        )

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
        config = dict(consent.configuration_json or {})
        if config.get("manual") is None:
            config.pop("cashflow_schedule", None)
        config.pop("cashflow_ai_consent", None)
        consent.configuration_json = config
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
        previous_source = (configuration.get("manual") is not None, configuration.get("import_batch"))
        configuration["manual"] = (
            request.manual_cashflow.model_dump() if request.manual_cashflow else None
        )
        if request.ai_categorization_granted:
            configuration["cashflow_ai_consent"] = {
                "scope": "statement_category_hints", "version": 1, "date": self.today.isoformat(),
            }
        else:
            configuration.pop("cashflow_ai_consent", None)
        if request.manual_cashflow is None and request.consent_granted:
            if request.override_transactions:
                configuration["import_batch"] = self.adapter.import_history(
                    session_id, request.override_transactions
                )
            elif "persona_id" in request.model_fields_set:
                seed_persona(self.adapter, session_id, request.persona_id, self.today)
                configuration.pop("import_batch", None)
            elif not configuration.get("import_batch"):
                seed_persona(self.adapter, session_id, request.persona_id, self.today, explicit=False)
        new_source = (request.manual_cashflow is not None, configuration.get("import_batch"))
        if previous_source != new_source or (not consent.granted and request.manual_cashflow is None):
            configuration.pop("cashflow_schedule", None)
        consent.configuration_json = configuration
        self.db.flush()
        if not request.consent_granted and request.manual_cashflow is None:
            return ManualCashflowRequired(
                status="MANUAL_CASHFLOW_REQUIRED", session_id=session_id
            )
        return self.analyze(session_id)

    def revoke_ai_categorization(self, session_id: str) -> None:
        consent = self._lock_planning_consent(session_id)
        config = dict(consent.configuration_json or {})
        config.pop("cashflow_ai_consent", None)
        consent.configuration_json = config

    def update_schedule(self, session_id: str, request: CashflowScheduleUpdate):
        lock_session(self.db, session_id)
        consent = self._lock_planning_consent(session_id)
        result = self.analyze(session_id)
        current = result.schedule
        if request.month != current.month:
            raise PlanVersionConflictError("Tháng đã thay đổi. Hãy tải lại lịch thu chi.")
        if request.item_id:
            existing = next((item for item in current.items if item.id == request.item_id), None)
            if existing is None or existing.settled is True:
                raise PlanVersionConflictError("Khoản thu chi đã đổi hoặc có giao dịch ghi nhận. Hãy tải lại danh sách.")
        entry = request.entry
        if entry is not None:
            require_vnd(entry.amount_vnd, positive=True)
            if month_start(entry.due_date) != current.month:
                raise DomainValidationError("Ngày thu chi phải nằm trong tháng đang xác nhận.")
        config = dict(consent.configuration_json)
        month = current.month.isoformat()
        saved = config.get("cashflow_schedule", {})
        items = dict(saved["items"]) if saved.get("month") == month else {}
        item_id = request.item_id or request.new_item_id
        value = entry.model_dump(mode="json", exclude={"settled"}) if entry is not None else None
        if request.new_item_id in items:
            previous = {key: value for key, value in (items[item_id] or {}).items() if key != "settled"}
            if previous != value:
                raise PlanVersionConflictError("Khoản thu chi đã được lưu. Hãy tải lại danh sách.")
            return result
        if len(items) >= 100 and item_id not in items:
            raise DomainValidationError("Lịch thu chi đã đạt giới hạn 100 mục trong tháng.")
        items[item_id] = value
        consent.configuration_json = {**config, "cashflow_schedule": {"month": month, "items": items}}
        self.db.flush()
        return self.analyze(session_id)

    def post_schedule_item(self, session_id: str, request: CashflowSchedulePosting) -> CashflowAnalyzeResponse:
        lock_session(self.db, session_id)
        consent = self._lock_planning_consent(session_id)
        current = self.analyze(session_id, persist=False)
        schedule = current.schedule
        if schedule is None or schedule.month != request.month:
            raise PlanVersionConflictError("Tháng đã thay đổi. Hãy tải lại lịch thu chi.")
        item = next((entry for entry in schedule.items if entry.id == request.item_id), None)
        if item is None or item.due_date is None or item.settled is None:
            raise PlanVersionConflictError("Hãy bổ sung thông tin khoản này trước khi ghi giao dịch.")
        if item.settled:
            return current

        config = dict(consent.configuration_json)
        posted_on = cashflow_calendar_date(self.today, config)
        if config.get("cashflow_simulated_day") is not None:
            posted_on = max(posted_on, item.due_date)
            config["cashflow_simulated_day"] = posted_on.day
        direction = "INFLOW" if item.kind == "PAYDAY" else "OUTFLOW"
        key = sha256(f"{schedule.month}:{item.id}".encode()).hexdigest()
        transfer = self.adapter.record_transaction(session_id, SimulateTransactionRequest(
            direction=direction, amount_vnd=item.amount_vnd, memo=item.name,
        ), key=f"schedule:{key}")
        transfer.cashflow_source = "SCHEDULE_POSTING"
        calendar = config.get("cashflow_schedule_postings", {})
        postings = dict(calendar["items"]) if calendar.get("month") == schedule.month.isoformat() else {}
        postings[item.id] = {"tx_id": transfer.id, "date": posted_on.isoformat(), "direction": direction}
        config["cashflow_schedule_postings"] = {"month": schedule.month.isoformat(), "items": postings}
        consent.configuration_json = config
        self.db.flush()
        return self.analyze(session_id, persist=False)

    def _build_schedule(
        self, session_id: str, config: dict, observed_rows: list[ObservedTransaction],
        rows: list[ObservedTransaction] | None = None, categories: dict[str, CashflowCategory] | None = None,
    ) -> CashflowSchedule:
        today = cashflow_calendar_date(self.today, config)
        calendar = config.get("cashflow_schedule_postings", {})
        postings = calendar.get("items", {}) if calendar.get("month") == month_start(today).isoformat() else {}
        linked: dict[str, ObservedTransaction] = {}
        if postings:
            entries = {entry["tx_id"]: (item_id, entry) for item_id, entry in postings.items()}
            transactions = self.db.scalars(select(Transaction).where(
                Transaction.demo_session_id == session_id, Transaction.id.in_(entries),
                Transaction.status == "SUCCESS", Transaction.cashflow_source == "SCHEDULE_POSTING",
            ))
            for tx in transactions:
                item_id, entry = entries[tx.id]
                linked[item_id] = ObservedTransaction(
                    tx.id, date.fromisoformat(entry["date"]), entry["direction"], tx.amount_vnd, tx.memo,
                )
        return build_schedule(today, config, rows, categories, observed_rows=observed_rows, linked_postings=linked)

    def update_one_off(self, session_id: str, request: OneOffExpenseUpdate) -> CashflowAnalyzeResponse:
        lock_session(self.db, session_id)
        consent = self._lock_planning_consent(session_id)
        config = dict(consent.configuration_json or {})
        if not consent.granted or config.get("manual") is not None:
            raise CashflowNotConfiguredError("Hãy chọn nguồn sao kê để cập nhật giao dịch.")
        rows = self.adapter.history(
            session_id, month_start(self.today, 1 - self.policy.cashflow.window_months),
            self.today, config.get("import_batch"),
        )
        if not any(
            row.tx_id == request.transaction_id and row.direction == "OUTFLOW" and not row.internal
            for row in rows
        ):
            raise PlanVersionConflictError("Giao dịch này không còn trong sao kê đang phân tích.")
        flags = dict(one_off_flags(config))
        flags[request.transaction_id] = request.one_off
        consent.configuration_json = {**config, "cashflow_one_off": flags}
        self.db.flush()
        return self.analyze(session_id)

    def resolve_review_item(
        self, session_id: str, request: CashflowCategoryReviewUpdate
    ) -> CashflowAnalyzeResponse:
        lock_session(self.db, session_id)
        consent = self._lock_planning_consent(session_id)
        config = dict(consent.configuration_json or {})
        if not consent.granted or config.get("manual") is not None:
            raise CashflowNotConfiguredError("Hãy chọn nguồn sao kê để xác nhận giao dịch.")
        row = next((row for row in self._statement_rows(session_id, config) if row.tx_id == request.transaction_id), None)
        if row is None or row.direction != "OUTFLOW" or row.internal:
            raise PlanVersionConflictError("Giao dịch này không còn trong sao kê đang phân tích.")

        if request.category is not None:
            self._set_reviewed_category(session_id, request.transaction_id, request.category, config)
        if request.amount_vnd is not None:
            require_vnd(request.amount_vnd, positive=True)
            amounts = dict(config.get("cashflow_reviewed_amounts", {}))
            if request.amount_vnd == row.amount_vnd:
                amounts.pop(row.tx_id, None)
            else:
                amounts[row.tx_id] = request.amount_vnd
            config["cashflow_reviewed_amounts"] = amounts
        consent.configuration_json = config
        self.db.flush()
        return self.analyze(session_id)

    def _set_reviewed_category(
        self, session_id: str, transaction_id: str, category: CashflowReportCategory, config: dict,
    ) -> None:
        flags = dict(one_off_flags(config))
        if category == "ONE_OFF":
            resolved_category = CashflowCategory.EXPENSE_OTHER
        elif category in EXPENSES and category != CashflowCategory.UNCATEGORIZED:
            resolved_category = category
        else:
            raise DomainValidationError("Chỉ hỗ trợ xác nhận khoản chi vào nhóm chi tiêu hoặc chi một lần.")
        flags[transaction_id] = category == "ONE_OFF"
        config["cashflow_one_off"] = flags
        meta = self.db.scalar(
            select(CashflowTransactionMeta).where(
                CashflowTransactionMeta.demo_session_id == session_id,
                CashflowTransactionMeta.transaction_id == transaction_id,
            )
        )
        if meta is None:
            meta = CashflowTransactionMeta(
                demo_session_id=session_id, transaction_id=transaction_id
            )
            self.db.add(meta)
        meta.category = resolved_category.value
        meta.confidence = 1.0
        meta.is_fixed = resolved_category == CashflowCategory.EXPENSE_FIXED
        meta.user_overridden = True
        meta.needs_review = False

    def analyze(
        self,
        session_id: str,
        shock_amount_vnd: int = 0,
        *,
        shock_text: str = "",
        persist: bool = True,
        read_only: bool = False,
    ) -> CashflowAnalyzeResponse:
        from app.services.turn_transaction import active_transaction
        tx = active_transaction(self.db, session_id)
        persist = persist and not read_only and not (tx is not None and not tx.writing)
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
        config = dict(consent.configuration_json)
        month_offset = int(config.get("simulated_month_offset", 0))
        active_period_month = month_start(self.today, month_offset)
        active_period_key = active_period_month.isoformat()
        if manual is not None:
            values = ManualCashflowInput.model_validate(manual)
            schedule_month = month_start(self.today)
            saved_schedule = config.get("cashflow_schedule", {})
            wallet_postings = (
                self.adapter.history(session_id, schedule_month, self.today, include_statement=False)
                if saved_schedule.get("month") == schedule_month.isoformat() and any(saved_schedule["items"].values())
                else []
            )
            if month_offset > 0:
                period_items = list(config.get("period_one_offs", {}).get(active_period_key, []))
                period_other = list(config.get("period_other_spending", {}).get(active_period_key, []))
                persisted_shock = sum(int(item["amount_vnd"]) for item in period_items)
                other_spending = sum(int(item["amount_vnd"]) for item in period_other)
                manual_rows = [
                    ObservedTransaction(item["tx_id"], date.fromisoformat(item["date"]), "OUTFLOW", item["amount_vnd"], item["memo"])
                    for item in (period_items + period_other)
                ] if shock_text and shock_amount_vnd else []
                extra, shock_note = chat_expense_adjustment(shock_amount_vnd, shock_text, active_period_month, manual_rows)
                one_off_items = [
                    OneOffExpenseItem(
                        tx_id=item["tx_id"], amount_vnd=item["amount_vnd"],
                        date=date.fromisoformat(item["date"]), memo=item["memo"], one_off=True,
                    )
                    for item in reversed(period_items[-20:])
                ]
            else:
                current_adjustment = config.get("manual_adjustment_month") == month_start(self.today).isoformat()
                persisted_shock = (
                    config.get("manual_shock_vnd", 0) if current_adjustment else 0
                )
                manual_rows = [
                    ObservedTransaction(tx_id, date.fromisoformat(item["date"]), "OUTFLOW", item["amount_vnd"], item["memo"])
                    for tx_id, item in (config.get("manual_shock_items", {}) if current_adjustment else {}).items()
                ] if shock_text and shock_amount_vnd else []
                extra, shock_note = chat_expense_adjustment(shock_amount_vnd, shock_text, self.today, manual_rows)
                other_spending = config.get("manual_period_spending_vnd", 0) if current_adjustment else 0
                one_off_items = []
            one_off = persisted_shock + extra
            safe = max(
                0,
                values.income_stable_vnd
                - values.expense_fixed_vnd
                - values.expense_var_avg_vnd,
            )
            unit = _rounding_unit(safe, cfg.rounding_unit_vnd)
            target = _emergency_target_vnd(
                consent.configuration_json, values.expense_fixed_vnd, cfg.emergency_fund_months
            )
            result = CashflowAnalyzeResponse(
                session_id=session_id,
                **values.model_dump(),
                safe_surplus_vnd=safe // unit * unit,
                period_budget_vnd=_period_budget(safe, one_off + other_spending, cfg.rounding_unit_vnd),
                one_off_expense_vnd=one_off,
                manual_period_spending_vnd=other_spending,
                one_off_items=one_off_items,
                volatility_flag=False,
                emergency_fund=self._emergency_fund_status(session_id, config, target),
                leaks=self._leaks(
                    values.income_stable_vnd,
                    {CashflowCategory.EXPENSE_OTHER: values.expense_var_avg_vnd},
                    aggregate_only=True,
                ),
                schedule=self._build_schedule(session_id, config, wallet_postings),
            )
            result._basis = CashflowBasis(
                source="số thu chi bạn nhập",
                variable_expenses_vnd=values.expense_var_avg_vnd,
                additional_expenses_vnd=one_off,
                rounding_unit_vnd=unit,
                shock_note=shock_note,
                hypothetical_expenses_vnd=extra,
            )
            return result
        if not consent.granted:
            raise CashflowNotConfiguredError("Read consent has been revoked")
        rows = self._statement_rows(session_id, config)
        model_names = dict(config.get("cashflow_model_names", {}))
        categories = self._classify(
            session_id,
            rows,
            model_names,
            allow_ai=bool(config.get("cashflow_ai_consent")) and not read_only,
            persist=persist,
        )
        if persist and self.categorizer is not None:
            model_names = {row.tx_id: model_names[row.tx_id] for row in rows if row.tx_id in model_names}
            if persist and model_names != config.get("cashflow_model_names", {}):
                config["cashflow_model_names"] = model_names
                consent.configuration_json = config
        observed_rows = rows
        rows = self._with_reviewed_amounts(rows, config)
        income, fixed, variable = defaultdict(int), defaultdict(int), defaultdict(int)
        category_totals, review = defaultdict(int), []
        current_month = month_start(self.today)
        period_items = list(config.get("period_one_offs", {}).get(active_period_key, [])) if month_offset > 0 else []
        period_other = list(config.get("period_other_spending", {}).get(active_period_key, [])) if month_offset > 0 else []
        if month_offset > 0:
            period_rows = [
                ObservedTransaction(item["tx_id"], date.fromisoformat(item["date"]), "OUTFLOW", item["amount_vnd"], item["memo"])
                for item in (period_items + period_other)
            ]
            extra, shock_note = chat_expense_adjustment(shock_amount_vnd, shock_text, active_period_month, period_rows)
            one_off = extra + sum(int(item["amount_vnd"]) for item in period_items)
            manual_period_spending = sum(int(item["amount_vnd"]) for item in period_other)
        else:
            extra, shock_note = chat_expense_adjustment(shock_amount_vnd, shock_text, self.today, rows)
            one_off = extra
            manual_period_spending = 0
        flags = one_off_flags(config)
        recurring_rows = []
        expense_items = []
        report_groups = defaultdict(list)
        month_totals = defaultdict(lambda: [0, 0, 0])
        month_categories = defaultdict(int)
        observed_months = set()
        for row in rows:
            category = categories[row.tx_id]
            month = month_start(row.date)
            reported = _report_category(row, category, flags)
            report_groups[(row.direction, reported)].append(row)
            observed_months.add(month)
            if reported != CashflowCategory.INTERNAL_TRANSFER:
                slot = 0 if row.direction == "INFLOW" else 2 if reported == "ONE_OFF" else 1
                month_totals[month][slot] += row.amount_vnd
                month_categories[month, row.direction, reported] += row.amount_vnd
            if row.direction == "OUTFLOW" and not row.internal:
                one_time = reported == "ONE_OFF"
                expense_items.append(OneOffExpenseItem(
                    tx_id=row.tx_id, amount_vnd=row.amount_vnd, date=row.date, memo=row.memo, one_off=one_time,
                ))
                if one_time:
                    if month_offset == 0 and month == current_month:
                        one_off += row.amount_vnd
                    continue
            recurring_rows.append(row)
            if category == CashflowCategory.INCOME_STABLE:
                income[month] += row.amount_vnd
            elif (
                row.direction == "OUTFLOW"
                and category != CashflowCategory.INTERNAL_TRANSFER
            ):
                if category == CashflowCategory.EXPENSE_FIXED:
                    fixed[month] += row.amount_vnd
                else:
                    variable[month] += row.amount_vnd
                    category_totals[category] += row.amount_vnd
            if self._needs_review(row, category):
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
        active_months = sorted({month_start(row.date) for row in recurring_rows}) or [current_month]
        # A month still in progress can have expenses before the first paycheck.
        income_months = active_months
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
        # BR-01: use median as baseline income across observed window; fallback to min if < 3 months.
        if len(sorted_income) >= 3:
            mid = len(sorted_income) // 2
            stable = (
                sorted_income[mid]
                if len(sorted_income) % 2 == 1
                else (sorted_income[mid - 1] + sorted_income[mid]) // 2
            )
        else:
            stable = min(sorted_income)
        fixed_avg = math.ceil(Fraction(sum(fixed.values()), len(active_months)))
        variable_avg = math.ceil(Fraction(sum(variable.values()), len(active_months)))
        safe = max(0, stable - fixed_avg - variable_avg)
        unit = _rounding_unit(safe, cfg.rounding_unit_vnd)
        target = _emergency_target_vnd(
            consent.configuration_json, fixed_avg, cfg.emergency_fund_months
        )
        averages = {
            category: math.ceil(Fraction(amount, len(active_months)))
            for category, amount in category_totals.items()
        }
        leaks = self._leaks(stable, averages)
        leaking = {leak.category for leak in leaks}
        if persist:
            for meta in self.db.scalars(
                select(CashflowTransactionMeta).where(
                    CashflowTransactionMeta.demo_session_id == session_id,
                    CashflowTransactionMeta.transaction_id.in_([row.tx_id for row in rows]),
                )
            ):
                meta.is_overspending = CashflowCategory(meta.category) in leaking
            self.db.flush()
        if month_offset > 0:
            for item in period_items:
                expense_items.append(OneOffExpenseItem(
                    tx_id=item["tx_id"], amount_vnd=item["amount_vnd"],
                    date=date.fromisoformat(item["date"]), memo=item["memo"], one_off=True,
                ))
        result = CashflowAnalyzeResponse(
            session_id=session_id,
            income_stable_vnd=stable,
            expense_fixed_vnd=fixed_avg,
            expense_var_avg_vnd=variable_avg,
            safe_surplus_vnd=safe // unit * unit,
            period_budget_vnd=_period_budget(safe, one_off + manual_period_spending, cfg.rounding_unit_vnd),
            one_off_expense_vnd=one_off,
            manual_period_spending_vnd=manual_period_spending,
            one_off_items=list(reversed(expense_items[-20:])),
            category_breakdown=CashflowCategoryBreakdown(
                month=current_month, observed_month_count=len(observed_months),
                monthly_totals=[
                    CashflowMonthTotals(
                        month=month, inflow_vnd=totals[0], recurring_outflow_vnd=totals[1], one_off_outflow_vnd=totals[2],
                    )
                    for month, totals in sorted(month_totals.items())
                ],
                monthly_categories=[
                    CashflowMonthCategory(month=month, direction=direction, category=category, amount_vnd=amount)
                    for (month, direction, category), amount in sorted(month_categories.items())
                ],
                groups=[
                    CashflowCategoryTotal(
                        direction=direction, category=category,
                        current_month_vnd=sum(row.amount_vnd for row in group if row.date >= current_month),
                        monthly_average_vnd=round(Fraction(sum(row.amount_vnd for row in group), len(observed_months))),
                        transaction_count=len(group),
                    )
                    for (direction, category), group in sorted(report_groups.items())
                ],
            ),
            volatility_flag=volatile,
            emergency_fund=self._emergency_fund_status(session_id, config, target),
            leaks=leaks,
            uncategorized_review_items=sorted(
                review, key=lambda item: (-item.amount_vnd, item.tx_id)
            )[:3],
            schedule=self._build_schedule(session_id, config, observed_rows, recurring_rows, categories),
        )

        session = self.db.get(DemoSession, session_id)
        source = "lịch sử giao dịch ví mô phỏng"
        if consent.configuration_json.get("import_batch"):
            source = "lịch sử thu chi đã nhập và giao dịch phát sinh trên ví mô phỏng"
        elif session and session.seed_scenario in PERSONAS:
            source = f"lịch sử giao dịch mô phỏng của hồ sơ mẫu {session.display_name}"
        result._basis = CashflowBasis(
            source=source, variable_expenses_vnd=variable_avg,
            additional_expenses_vnd=one_off, rounding_unit_vnd=unit,
            history_months=len(observed_months) or cfg.window_months,
            shock_note=shock_note,
            hypothetical_expenses_vnd=extra,
        )
        return result

    def _emergency_fund_status(self, session_id: str, config: dict, target: int) -> EmergencyFundStatus:
        liquid = self.adapter.bucket_balances(session_id).get(ProductId.TUI_THAN_TAI, 0)
        earmarked = earmarked_liquid_vnd(self.db, session_id, liquid, int(config.get("non_ef_ttt_vnd", 0)))
        available = liquid - earmarked
        return EmergencyFundStatus(
            target_vnd=target, current_vnd=available, is_sufficient=available >= target, earmarked_vnd=earmarked,
        )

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
        self, session_id: str, rows: list[ObservedTransaction], model_names: dict[str, str],
        *, persist: bool = True, allow_ai: bool = False,
    ) -> dict[str, CashflowCategory]:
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
                and not observed.internal
            ):
                sig = recurring_signature(observed.memo)
                if sig:
                    groups[(observed.counterparty_number, sig)].append(observed)

        total_observed_months = max(1, len({month_start(r.date) for r in rows if not r.internal}))
        min_recurring_months = 2 if total_observed_months <= 3 else 3
        month_counts_by_group = {
            key: Counter(month_start(item.date) for item in items)
            for key, items in groups.items()
        }

        def _recurring_day_matches(a: date, b: date) -> bool:
            if abs(a.day - b.day) <= 4:
                return True
            return month_start(a) != month_start(b) and 26 <= abs((a - b).days) <= 35

        def _recurring_component_months(
            row: ObservedTransaction, matches: list[ObservedTransaction], tol_pct: int,
        ) -> set[date]:
            visited = {row.tx_id}
            queue = [row]
            months = {month_start(row.date)}
            while queue:
                curr = queue.pop()
                for item in matches:
                    if item.tx_id in visited:
                        continue
                    if (
                        _recurring_day_matches(item.date, curr.date)
                        and abs(item.amount_vnd - curr.amount_vnd) * 100
                        <= max(item.amount_vnd, curr.amount_vnd) * tol_pct
                    ):
                        visited.add(item.tx_id)
                        months.add(month_start(item.date))
                        queue.append(item)
            return months

        def recurring(row: ObservedTransaction) -> bool:
            if row.direction != "OUTFLOW" or not row.memo.strip() or row.internal:
                return False
            sig = recurring_signature(row.memo)
            if not sig:
                return False
            group_key = (row.counterparty_number, sig)
            matches = groups[group_key]
            # Fixed monthly commitments normally settle once per calendar month (reject multi-visit retail noise).
            if len(matches) > len(month_counts_by_group[group_key]):
                return False
            if len(_recurring_component_months(row, matches, 10)) >= min_recurring_months:
                return True
            return len(_recurring_component_months(row, matches, 25)) >= 3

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
                    taxonomy = compiled_taxonomy()
                    rules_list = (
                        taxonomy["inflow_res"]
                        if row.direction == "INFLOW"
                        else taxonomy["outflow_res"]
                    )
                    for assigned, pattern in rules_list:
                        if pattern.search(memo):
                            category, confidence = assigned, 1.0
                            break
                if confidence == 0 and recurring(row):
                    category, confidence = CashflowCategory.EXPENSE_FIXED, 1.0
            if not self._compatible(row, category):
                category, confidence = CashflowCategory.UNCATEGORIZED, 0.0
            if (
                allow_ai and self.categorizer is not None
                and category == CashflowCategory.UNCATEGORIZED
                and row.tx_id not in model_names
                and row.memo.strip()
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
                        category, confidence, *name = predictions[row.tx_id]
                        category = CashflowCategory(category)
                        if (
                            type(confidence) in (int, float)
                            and math.isfinite(confidence)
                            and 0.7 <= confidence <= 1
                            and self._compatible(row, category)
                        ):
                            labels[row.tx_id] = (category, float(confidence))
                            if name and isinstance(name[0], str) and name[0].strip():
                                model_names[row.tx_id] = name[0].strip()[:100]
                    except (KeyError, TypeError, ValueError):
                        continue
            except Exception:  # noqa: BLE001 -- provider failures must keep safe labels
                logging.getLogger(__name__).warning(
                    "Batch categorization failed; retaining safe uncategorized labels"
                )
        if not persist:
            return {key: value[0] for key, value in labels.items()}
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
            meta.needs_review = self._needs_review(row, category)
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
