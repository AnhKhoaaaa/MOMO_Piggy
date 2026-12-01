import json,tempfile,sys
from pathlib import Path
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from app.main import app
from app.database.base import Base
from app.database.session import create_db_engine,get_db
from app.api.routes.planner import get_agent
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.execution_service import ExecutionService
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver
from app.services.llm_gateway import LLMSettings
from app.services.sandbox_adapter import planning_date
sys.path.insert(0,str(Path.cwd()/'scripts'))
from audit_trace import AuditGateway
history_mode = '--history' in sys.argv
classify_mode = '--classify-existing' in sys.argv
out=Path(sys.argv[1])
if out.exists(): raise RuntimeError('Use a new report file')
settings=LLMSettings();events=[];report={'model':settings.model_name,'date':str(planning_date()),'steps':[]}
import hashlib
report['source_sha256']={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path('app').rglob('*.py'))}
def record(name,response):
 body=response.json();report['traces']=events;report['steps'].append({'step':name,'http':response.status_code,'body':body});out.write_text(json.dumps(report,ensure_ascii=False,indent=2));response.raise_for_status();return body
with tempfile.TemporaryDirectory() as folder:
 engine=create_db_engine('sqlite:///'+folder+'/demo.db');Base.metadata.create_all(engine)
 def database():
  with Session(engine) as db:
   try:yield db
   except BaseException:db.rollback();raise
 def agent(db=Depends(get_db)):
  return AgentOrchestrator(cashflow=CashflowService(db),solver=PortfolioSolver(),memory=PlannerMemoryStore(db),execution=ExecutionService(db),gateway=AuditGateway(settings,events),semantic_routing=True,semantic_narration=True)
 app.dependency_overrides[get_db]=database;app.dependency_overrides[get_agent]=agent
 with TestClient(app) as client:
  base='/api/v1/planner/sessions/live-demo'
  record('seed',client.post(base+'/cashflow/analyze',json={'persona_id':'tuan_kiet','consent_granted':True}))
  cash = record('cashflow',client.post(base+'/cashflow/refresh') if history_mode else client.post(base+'/cashflow/analyze',json={'consent_granted':True,'manual_cashflow':{'income_stable_vnd':26_000_000,'expense_fixed_vnd':9_000_000,'expense_var_avg_vnd':7_000_000}}))
  assert cash['source_kind'] == ('HISTORY' if history_mode else 'MANUAL')
  first=record('natural_language_two_goals',client.post(base+'/plan/generate',json={'raw_text':'Mình muốn có 50 triệu đi Nhật vào cuối năm sau và tích lũy 400 triệu trong 5 năm để mua nhà.','preview':False,'monthly_budget_override_vnd':8_000_000}))
  state=record('saved_goal_state',client.get(base+'/state'))
  assert first['status']=='READY',first
  goals=state['active_plan']['goals'];assert sorted(g['target_amount_vnd'] for g in goals)==[50_000_000,400_000_000]
  japan=next(g for g in goals if 'nhật' in g['title'].lower())
  house=next(g for g in goals if 'nhà' in g['title'].lower())
  assert (japan['target_amount_vnd'],house['target_amount_vnd'],house['horizon_months'])==(50_000_000,400_000_000,60)
  initial_review=record('initial_three_tradeoffs',client.post(base+'/plan/review',json={'protected_goal_ids':[japan['goal_id']]}))
  assert len(initial_review['options'])==3
  assert next(o for o in initial_review['options'] if o['option_id']=='RESTORE_BUDGET')['available']
  initial_saved=record('confirm_initial_feasible_plan',client.post(base+'/plan/review/'+initial_review['review_id']+'/confirm',json={'option_id':'RESTORE_BUDGET','confirm':True}))
  plan_id=initial_saved['plan_id']
  draft=record('prepare_sandbox_draft',client.post(base+'/plan/'+plan_id+'/execution-draft',json={}))
  receipt=record('execute_sandbox_after_confirmation',client.post(base+'/plan/'+plan_id+'/execute',json={'draft_id':draft['draft_id'],'confirm':True}))
  replay=record('execution_retry_no_double_debit',client.post(base+'/plan/'+plan_id+'/execute',json={'draft_id':draft['draft_id'],'confirm':True}))
  assert replay==receipt
  shock=record('natural_language_shock_protect_japan',client.post(base+'/plan/generate',json={'raw_text':('Tháng này mình phát sinh thêm 3 triệu tiền chi tiêu. Đừng làm ảnh hưởng mục tiêu đi Nhật nhé.' if 'variant' not in sys.argv else 'Giờ phát sinh khoản sửa xe 3 triệu trong tháng này. Giữ nguyên mục tiêu đi Nhật, đừng giảm số tiền hay lùi ngày đi.'),'preview':True}))
  assert shock.get('plan_review'),shock
  assert shock['plan_review']['protected_goal_ids']==[japan['goal_id']]
  assert not shock['plan_review']['can_confirm']
  expense_payload={'direction':'OUTFLOW','amount_vnd':3_000_000,'memo':'Chi phát sinh tháng này','protected_goal_ids':[japan['goal_id']],'one_off':not classify_mode,'request_id':'live-expense'}
  tx=record('record_sandbox_spending',client.post(base+'/sandbox/transactions/simulate',json=expense_payload))
  booked_wallet=tx['new_wallet_balance_vnd']
  if classify_mode:
   assert history_mode and tx['updated_cashflow']['safe_surplus_vnd']==9_000_000
   tx=record('classify_existing_expense',client.post(base+'/cashflow/transactions/'+tx['transaction_id']+'/treatment',json={'one_off':True,'confirm':True,'protected_goal_ids':[japan['goal_id']]}))
   assert tx['new_wallet_balance_vnd']==booked_wallet
  retry=record('retry_spending_no_double_debit',client.post(base+'/sandbox/transactions/simulate',json=expense_payload))
  assert retry['transaction_id']==tx['transaction_id'] and retry['new_wallet_balance_vnd']==booked_wallet
  assert retry['updated_cashflow']==tx['updated_cashflow']
  if history_mode:
   assert tx['updated_cashflow']['one_off_expense_vnd']==3_000_000
   assert tx['updated_cashflow']['regular_safe_surplus_vnd']==10_000_000
   assert tx['updated_cashflow']['expense_var_avg_vnd']==7_000_000
   assert tx['updated_cashflow']['safe_surplus_vnd']==7_000_000
  # Retry generates a fresh pending review, so use its current approval token.
  tx=retry
  review=tx['plan_review'];choice=next(o for o in review['options'] if o['available'])
  profile = choice['simulation']['funding_schedule']
  assert profile and choice['simulation']['planned_monthly_vnd'] == 0
  assert profile['subsequent_planned_vnd'] <= profile['subsequent_budget_vnd'] <= 10_000_000
  assert all(g['expected_at_deadline_vnd'] >= g['target_vnd'] for g in profile['goals'])
  saved=record('confirm_adjustment',client.post(base+'/plan/review/'+review['review_id']+'/confirm',json={'option_id':choice['option_id'],'confirm':True}))
  final=record('final_state',client.get(base+'/state'))
  assert tx['new_wallet_balance_vnd']==receipt['new_wallet_balance_vnd']-3_000_000
  assert final['wallet_balance_vnd']==tx['new_wallet_balance_vnd']
  assert final['active_plan']['simulation']['funding_schedule'] == profile
  current_japan=next(g for g in final['active_plan']['goals'] if g['goal_id']==japan['goal_id'])
  assert (current_japan['target_amount_vnd'],current_japan['horizon_months'])==(japan['target_amount_vnd'],japan['horizon_months'])
 report['traces']=events;report['result']='PASS';out.write_text(json.dumps(report,ensure_ascii=False,indent=2));print('PASS',settings.model_name,[(g['title'],g['horizon_months']) for g in goals])
