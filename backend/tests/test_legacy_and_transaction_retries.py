"""Financial retries and legacy reads through real HTTP, migrated SQL and Core."""
import copy
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditEvent, FinancialPlan, LedgerEntry, SandboxTransactionReceipt, Transaction
from app.schemas.planner import SimulationResult
from app.services.cashflow_service import CashflowService
from app.services.execution_service import ExecutionService
from app.services.sandbox_adapter import get_planning_config, month_start, update_planning_config

FIXTURE = Path(__file__).parent / "fixtures/legacy_a1a4202_plan.json"
PAYLOAD = {"direction":"OUTFLOW", "amount_vnd":100_000, "memo":"Sửa xe riêng", "one_off":True, "request_id":"expense-1"}


def setup(client, sid="compat", *, manual=False):
    base="/api/v1/planner/sessions/"+sid
    source={"manual_cashflow":{"income_stable_vnd":13_000_000,"expense_fixed_vnd":5_000_000,"expense_var_avg_vnd":3_000_000}} if manual else {"persona_id":"tuan_kiet","consent_granted":True}
    client.post(base+"/cashflow/analyze",json=source).raise_for_status()
    if manual:
        client.post(base+"/sandbox/transactions/simulate",json={"direction":"INFLOW","amount_vnd":10_000_000}).raise_for_status()
    return base


def send(client, base, payload=PAYLOAD):
    return client.post(base+"/sandbox/transactions/simulate",json=payload)


def snapshot(engine,sid="compat"):
    with Session(engine) as db:
        return {"state":ExecutionService(db).state(sid).model_dump(mode="json"),
            "config":get_planning_config(db,sid),
            "transactions":db.scalar(select(func.count()).select_from(Transaction).where(Transaction.demo_session_id==sid)),
            "ledger":db.scalar(select(func.count()).select_from(LedgerEntry)),
            "audit":db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.demo_session_id==sid)),
            "receipts":db.scalar(select(func.count()).select_from(SandboxTransactionReceipt).where(SandboxTransactionReceipt.demo_session_id==sid))}


@pytest.mark.parametrize("manual",[False,True])
def test_retry_replays_entire_response_without_debit_config_audit_or_ledger_changes(api_client,db_engine,manual):
    base=setup(api_client,manual=manual)
    first=send(api_client,base);assert first.status_code==200,first.text
    before=snapshot(db_engine)
    repeat=send(api_client,base)
    assert repeat.status_code==200 and repeat.json()==first.json()
    assert snapshot(db_engine)==before
    assert before["receipts"]==1


@pytest.mark.parametrize("change",[{"amount_vnd":200_000},{"memo":"Mục đích khác"},{"one_off":False},{"account_type":"SIMULATED_BANK"},{"direction":"INFLOW","one_off":None}])
def test_same_id_different_payload_is_conflict_and_does_not_change_any_state(api_client,db_engine,change):
    base=setup(api_client);send(api_client,base).raise_for_status();before=snapshot(db_engine)
    assert send(api_client,base,{**PAYLOAD,**change}).status_code==409
    assert snapshot(db_engine)==before


def test_ids_are_session_scoped_and_intentional_identical_expenses_can_be_new(api_client,db_engine):
    first=setup(api_client);other=setup(api_client,"other")
    a=send(api_client,first).json();b=send(api_client,other).json()
    assert a["transaction_id"]!=b["transaction_id"]
    c=send(api_client,first,{**PAYLOAD,"request_id":"expense-2"}).json()
    assert a["transaction_id"]!=c["transaction_id"]
    assert c["new_wallet_balance_vnd"]==a["new_wallet_balance_vnd"]-100_000
    legacy={k:v for k,v in PAYLOAD.items()if k!="request_id"}
    assert send(api_client,first,legacy).json()["transaction_id"]!=send(api_client,first,legacy).json()["transaction_id"]


def test_same_id_concurrent_http_requests_create_one_transaction(api_client,db_engine):
    base=setup(api_client);before=snapshot(db_engine);barrier=Barrier(2)
    def worker():
        barrier.wait(timeout=10)
        response=send(api_client,base);assert response.status_code==200,response.text
        return response.json()
    with ThreadPoolExecutor(max_workers=2)as pool:
        outputs=list(pool.map(lambda _:worker(),range(2)))
    assert outputs[0]==outputs[1]
    after=snapshot(db_engine)
    assert after["transactions"]==before["transactions"]+1
    assert after["ledger"]==before["ledger"]+2
    assert after["receipts"]==1


def test_inflow_retry_credits_wallet_only_once(api_client,db_engine):
    base=setup(api_client)
    payload={"direction":"INFLOW","amount_vnd":300_000,"memo":"Thu riêng","request_id":"income-1"}
    first=send(api_client,base,payload);assert first.status_code==200,first.text
    before=snapshot(db_engine)
    assert send(api_client,base,payload).json()==first.json()
    assert snapshot(db_engine)==before


@pytest.mark.parametrize("manual",[False,True])
def test_retry_in_later_period_does_not_append_expense_twice(api_client,db_engine,manual):
    base=setup(api_client,manual=manual)
    with Session(db_engine)as db:
        update_planning_config(db,"compat",simulated_month_offset=1,simulated_period=2);db.commit()
    first=send(api_client,base);assert first.status_code==200,first.text
    before=snapshot(db_engine)
    assert send(api_client,base).json()==first.json()
    assert snapshot(db_engine)==before
    entries=next(iter(before["config"]["period_one_offs"].values()))
    assert len(entries)==1 and entries[0]["amount_vnd"]==100_000


def test_retry_after_contribution_does_not_duplicate_post_contribution_spending(api_client,db_engine):
    base=setup(api_client,manual=True)
    plan=api_client.post(base+"/plan/solve",json={"goals":[{"goal_id":"car","title":"Mua xe","target_amount_vnd":45_000_000,"horizon_months":12}],"skip_emergency_fund":True})
    assert plan.status_code==200,plan.text
    pid=plan.json()["plan_id"]
    draft=api_client.post(base+f"/plan/{pid}/execution-draft")
    assert draft.status_code==200,draft.text
    executed=api_client.post(base+f"/plan/{pid}/execute",json={"draft_id":draft.json()["draft_id"],"confirm":True})
    assert executed.status_code==200,executed.text
    first=send(api_client,base);assert first.status_code==200,first.text
    before=snapshot(db_engine)
    assert before["config"]["post_contribution_spending"]["total_vnd"]==100_000
    assert send(api_client,base).json()==first.json()
    assert snapshot(db_engine)==before


def test_receipt_and_financial_writes_roll_back_if_response_proposal_fails(api_client,db_engine,monkeypatch):
    base=setup(api_client);before=snapshot(db_engine)
    with monkeypatch.context()as patch:
        def fail(*args,**kwargs):raise RuntimeError("failed after debit")
        patch.setattr(ExecutionService,"propose_installment",fail)
        with pytest.raises(RuntimeError,match="failed after debit"):send(api_client,base)
    assert snapshot(db_engine)==before
    send(api_client,base).raise_for_status()
    assert snapshot(db_engine)["transactions"]==before["transactions"]+1


def test_late_retry_returns_original_receipt_without_replacing_new_proposal(api_client,db_engine):
    base=setup(api_client)
    api_client.post(base+"/plan/solve",json={"goals":[{"goal_id":"car","title":"Mua xe","target_amount_vnd":45_000_000,"horizon_months":12}]}).raise_for_status()
    first=send(api_client,base,{**PAYLOAD,"amount_vnd":8_000_000}).json()
    assert first["installment_proposal"] is not None
    newer=send(api_client,base,{**PAYLOAD,"amount_vnd":500_000,"request_id":"expense-2"}).json()
    assert newer["installment_proposal"]["proposal_id"]!=first["installment_proposal"]["proposal_id"]
    before=snapshot(db_engine)
    assert send(api_client,base,{**PAYLOAD,"amount_vnd":8_000_000}).json()==first
    assert snapshot(db_engine)==before


@pytest.mark.parametrize("request_id",[""," ","x"*129,123,False])
def test_invalid_request_id_never_writes(api_client,db_engine,request_id):
    base=setup(api_client);before=snapshot(db_engine)
    assert send(api_client,base,{**PAYLOAD,"request_id":request_id}).status_code==422
    assert snapshot(db_engine)==before


def test_migration_upgrade_downgrade_preserves_money_and_missing_receipt_fails_closed(api_client,db_engine):
    base=setup(api_client);send(api_client,base).raise_for_status()
    before=snapshot(db_engine)
    config=Config(str(Path(__file__).resolve().parents[1]/"alembic.ini"))
    with db_engine.begin()as connection:
        config.attributes["connection"]=connection
        command.downgrade(config,"0004_execution_state")
        command.upgrade(config,"head")
    assert send(api_client,base).status_code==409
    after=snapshot(db_engine)
    assert after=={**before,"receipts":0}


def test_legacy_oneoff_new_false_wins_and_repeated_reads_do_not_restore_old_true(api_client,db_engine):
    base=setup(api_client)
    tx=send(api_client,base,{**PAYLOAD,"one_off":False}).json()["transaction_id"]
    with Session(db_engine)as db:
        update_planning_config(db,"compat",one_off_transaction_ids=[tx,tx,"foreign-id"],cashflow_one_off={tx:False});db.commit()
    for _ in range(2):
        cash=api_client.post(base+"/cashflow/refresh").json()
        assert next(x for x in cash["one_off_items"]if x["tx_id"]==tx)["one_off"] is False
    with Session(db_engine)as db:
        cfg=get_planning_config(db,"compat");cfg["cashflow_one_off"]={}
        update_planning_config(db,"compat",**cfg);db.commit()
        current=CashflowService(db).analyze("compat")
        assert current.one_off_expense_vnd==100_000
        later=CashflowService(db,today=month_start(CashflowService(db).today,1)).analyze("compat")
        assert later.one_off_expense_vnd==0
        assert all(x.tx_id!="foreign-id"for x in current.one_off_items)


def test_legacy_expense_labels_apply_to_category_detail_and_user_review(api_client,db_engine):
    from app.schemas.planner import OneOffExpenseUpdate
    base=setup(api_client)
    tx=send(api_client,base,{**PAYLOAD,"one_off":False}).json()["transaction_id"]
    with Session(db_engine)as db:
        update_planning_config(db,"compat",one_off_transaction_ids=[tx],cashflow_one_off={});db.commit()
        page=CashflowService(db).category_transactions("compat","OUTFLOW","ONE_OFF",offset=0,limit=100)
        assert tx in {x.tx_id for x in page.transactions}
        CashflowService(db).update_one_off("compat",OneOffExpenseUpdate(transaction_id=tx,one_off=False));db.commit()
        assert get_planning_config(db,"compat")["cashflow_one_off"][tx] is False
        assert tx not in {x.tx_id for x in CashflowService(db).category_transactions("compat","OUTFLOW","ONE_OFF",offset=0,limit=100).transactions}


def old_plan(client,engine):
    base=setup(client)
    raw=json.loads(FIXTURE.read_text())
    goals=[{"goal_id":g["goal_id"],"title":"Đi Nhật"if i==0 else"Mua nhà","target_amount_vnd":g["target_vnd"],"horizon_months":g["horizon_months"]}for i,g in enumerate(raw["funding_schedule"]["goals"])]
    plan=client.post(base+"/plan/solve",json={"goals":goals}).json()
    with Session(engine)as db:
        record=db.get(FinancialPlan,plan["plan_id"]);record.simulation_json=raw;db.commit()
    return base,plan["plan_id"],raw,goals


def test_legacy_plan_state_chat_roundtrip_preserves_evidence_without_moving_money(api_client,db_engine):
    base,pid,raw,_=old_plan(api_client,db_engine)
    before=snapshot(db_engine)
    for _ in range(2):
        state=api_client.get(base+"/state");assert state.status_code==200,state.text
        sim=state.json()["active_plan"]["simulation"]
        for key in ("funded_principal_by_goal", "funding_schedule"):
            assert sim[key] == raw[key]
        # The wire schema fills goal_values for projection points from older snapshots.
        expected_projection = [{"goal_values": [], **point} for point in raw["projection_series"]]
        assert sim["projection_series"] == expected_projection
        assert api_client.get(base+"/chat").status_code==200
    assert api_client.post(base+f"/plan/{pid}/execution-draft").status_code==409
    assert snapshot(db_engine)==before
    assert SimulationResult.model_validate(raw).requires_legacy_recalculation


def test_legacy_plan_requires_recalculation_before_period_credit_but_new_preview_is_allowed(api_client,db_engine):
    base,pid,raw,goals=old_plan(api_client,db_engine)
    with Session(db_engine)as db:
        db.get(FinancialPlan,pid).status="EXECUTED";db.commit()
    before=snapshot(db_engine)
    response=api_client.post(base+"/sandbox/advance-period")
    assert response.status_code==409,response.text
    assert snapshot(db_engine)==before
    fresh=api_client.post(base+"/plan/solve",json={"goals":goals,"preview":True,"monthly_budget_override_vnd":7_000_000})
    assert fresh.status_code==200,fresh.text
    assert fresh.json()["funding_schedule"] is None
    assert snapshot(db_engine)==before


@pytest.mark.parametrize("change",[{"unexpected_field":1},{"funded_principal_by_goal":{"g":-1}},{"funding_schedule":{"current_month":"invalid"}}])
def test_compatibility_does_not_disable_strict_validation(change):
    raw=json.loads(FIXTURE.read_text());raw.update(copy.deepcopy(change))
    with pytest.raises(ValidationError):SimulationResult.model_validate(raw)
