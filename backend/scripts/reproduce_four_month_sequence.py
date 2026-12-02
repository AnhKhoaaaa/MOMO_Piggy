import json,tempfile,sys,hashlib
from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from app.main import app
from app.database.base import Base
from app.database.session import create_db_engine,get_db
from app.services.llm_gateway import LLMSettings
from app.services.portfolio_solver import PortfolioSolver
from app.schemas.planner import CashflowAnalyzeResponse,SolverGoal
out=Path(sys.argv[1]); label=sys.argv[2]
report={'source':label,'model':LLMSettings().model_name,'scope':'Isolated real-model API reproduction; no native UI test','assumptions':{'safe_surplus_vnd':11_300_000,'selected_budget_vnd':9_650_000,'risk_level':4,'existing_goal_savings_vnd':0,'house_target_vnd':400_000_000,'initial_japan_horizon_months':6,'initial_house_horizon_months':147},'source_sha256':{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path('app').rglob('*.py'))},'cases':[]}

def write():out.write_text(json.dumps(report,ensure_ascii=False,indent=2))
with tempfile.TemporaryDirectory() as folder:
 engine=create_db_engine('sqlite:///'+folder+'/case.db');Base.metadata.create_all(engine)
 def database():
  with Session(engine) as db:
   try:yield db
   except BaseException:db.rollback();raise
 app.dependency_overrides[get_db]=database
 with TestClient(app,raise_server_exceptions=False) as client:
  for mode in ([sys.argv[3]] if len(sys.argv)>3 else ['preview_only','saved_plan']):
   case={'mode':mode,'steps':[]};report['cases'].append(case);sid='japan4-'+mode;base='/api/v1/planner/sessions/'+sid
   def call(name,path,body=None,global_path=False):
    response=client.post(path if global_path else base+path,json=body) if body is not None else client.get(base+path)
    try:data=response.json()
    except ValueError:data={'text':response.text[:2000]}
    case['steps'].append({'name':name,'request':body,'status_code':response.status_code,'response':data});write()
    print(mode,name,response.status_code,data.get('status',''),str(data.get('clarification_question',data.get('ai_explanation','')))[:260],flush=True)
    return data
   call('seed','/cashflow/analyze',{'persona_id':'tuan_kiet','consent_granted':True})
   cash=call('cashflow','/cashflow/analyze',{'consent_granted':True,'manual_cashflow':{'income_stable_vnd':27_300_000,'expense_fixed_vnd':9_000_000,'expense_var_avg_vnd':7_000_000}})
   call('risk','/api/v1/planner/suitability/assess',{'session_id':sid,'q1_loss_reaction':3,'q2_return_volatility':3,'q3_experience':4},True)
   goals=[{'goal_id':'japan','title':'Đi Nhật','target_amount_vnd':50_000_000,'horizon_months':6},{'goal_id':'house','title':'Mua nhà','target_amount_vnd':400_000_000,'horizon_months':147}]
   if mode=='saved_plan':
    initial=call('initial_saved_plan','/plan/solve',{'goals':goals,'risk_level':4,'monthly_budget_override_vnd':9_650_000})
   else:
    initial=call('initial_chat_preview','/plan/generate',{'raw_text':'Mình muốn có 50 triệu đi Nhật trong 6 tháng và 400 triệu mua nhà trong 147 tháng.','preview':True,'risk_level':4,'risk_level_explicit':True,'monthly_budget_override_vnd':9_650_000})
   previous=None
   for index,text in enumerate(['Tôi muốn đi nhật vào 4 tháng nữa sau đó mới tập trung mục tiêu mua nhà','50 triệu','Tính lại kế hoạch']):
    body={'raw_text':text,'preview':True,'risk_level':4}
    if previous and previous.get('status')=='NEEDS_CLARIFICATION':body['clarification_id']=previous['clarification_id']
    previous=call('turn_'+str(index+1),'/plan/generate',body)
   call('final_state','/state')
   if cash.get('safe_surplus_vnd'):
    sim=PortfolioSolver().solve(CashflowAnalyzeResponse.model_validate(cash),[SolverGoal(goal_id='japan',title='Đi Nhật',target_amount_vnd=50_000_000,horizon_months=4)],4,budget_override_vnd=11_300_000)
    case['japan_alone_core_check']=sim.model_dump(mode='json');write()
report['result']='RECORDED';write()
