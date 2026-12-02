from datetime import date
from unittest.mock import AsyncMock,Mock
import pytest
from app.schemas.planner import GoalExtractionResult,PlanGenerateRequest,PendingClarification
from app.services.goal_input_evidence import bind_goal_inputs,months_until,duration_values
from app.services.goal_nlp_service import GoalNLPService


@pytest.mark.parametrize('today,deadline,expected',[
    (date(2026,12,1),date(2027,12,31),13),
    (date(2026,12,1),date(2027,12,1),12),
    (date(2026,7,15),date(2026,8,20),1),
    (date(2026,7,15),date(2026,8,31),2),
    (date(2026,7,31),date(2026,8,20),None),
    (date(2026,12,31),date(2027,12,31),12),
    (date(2028,1,31),date(2028,2,29),1),
    (date(2026,12,1),date(2026,11,30),None),
])
def test_only_installments_before_deadline_count(today,deadline,expected):
    assert months_until(today,deadline)==expected


@pytest.mark.parametrize('text,expected',[('mười một tháng',{11}),('một năm rưỡi',{18}),('nửa năm',{6}),('5 năm',{60}),('1,3 triệu mỗi tháng',set()),('chuyến đi 7 ngày',set())])
def test_duration_binding_not_contribution_or_trip(text,expected):
    assert duration_values(text)==expected


def test_year_end_and_target_do_not_depend_on_ai_month_math_or_estimate_flag():
    raw='50 triệu đi Nhật vào cuối năm sau; 400 triệu mua nhà trong 5 năm'
    extraction=GoalExtractionResult(intent='CREATE_PLAN',goals=[{'title':'Nhật','target_amount_vnd':50_000_000,'horizon_months':12,'is_estimated_by_ai':True},{'title':'Nhà','target_amount_vnd':400_000_000,'horizon_months':5}],goal_input_evidence=[
        {'goal_index':0,'target_quote':'50 triệu đi Nhật','horizon_kind':'END_OF_NEXT_YEAR','horizon_quote':'cuối năm sau'},
        {'goal_index':1,'target_quote':'400 triệu mua nhà','horizon_kind':'DURATION','horizon_quote':'5 năm'}])
    trusted=bind_goal_inputs(extraction,raw,{},date(2026,12,1))
    assert trusted=={0,1}
    assert [g.horizon_months for g in extraction.goals]==[13,60]
    assert not extraction.goals[0].is_estimated_by_ai


@pytest.mark.asyncio
async def test_missing_deadline_does_not_derive_21_months_or_lose_stated_target():
    gateway=Mock(generate_structured=AsyncMock(return_value=GoalExtractionResult(intent='CREATE_PLAN',goals=[{
        'title':'Máy ảnh','target_amount_vnd':27_000_000,'horizon_months':21,'is_estimated_by_ai':True}],goal_input_evidence=[{
            'goal_index':0,'target_quote':'Máy ảnh 27 triệu','horizon_kind':'UNSPECIFIED'}])))
    response=await GoalNLPService(gateway).analyze(PlanGenerateRequest(raw_text='Máy ảnh 27 triệu, tôi góp 1,3 triệu mỗi tháng'),context={'semantic_scope_verified':True})
    assert isinstance(response,PendingClarification)
    assert response.extraction.goals[0].target_amount_vnd==27_000_000
    assert response.extraction.goals[0].horizon_months is None
    assert 'bao nhiêu tháng' in response.clarification_question


@pytest.mark.asyncio
async def test_explicitly_chosen_duration_is_not_overwritten_by_other_calendar_mention():
    gateway=Mock(generate_structured=AsyncMock(return_value=GoalExtractionResult(intent='CREATE_PLAN',goals=[{
        'title':'Đám cưới','target_amount_vnd':180_000_000,'horizon_months':24}],goal_input_evidence=[{
            'goal_index':0,'target_quote':'180 triệu','horizon_kind':'DURATION','horizon_quote':'24 tháng'}])))
    result=await GoalNLPService(gateway).analyze(PlanGenerateRequest(raw_text=
        'Cuối năm sau tớ còn cần khoản 180 triệu làm đám cưới, cứ tính mốc 24 tháng từ bây giờ nhé.'),
        context={'semantic_scope_verified':True},reference_date=date(2026,12,2))
    gateway.generate_structured.assert_awaited_once()
    assert result.goals[0].horizon_months==24


@pytest.mark.parametrize('quote,expected',[('12 tháng',12),('một năm rưỡi',18),('12/3/2027',None),('mỗi 12 tháng',None),('12 tháng hoặc 18 tháng',None)])
def test_mislabeled_calendar_kind_only_recovers_exact_quoted_duration(quote,expected):
    extraction=GoalExtractionResult(intent='CREATE_PLAN',goals=[{'title':'Laptop','target_amount_vnd':25_000_000,'horizon_months':99}],
        goal_input_evidence=[{'goal_index':0,'horizon_kind':'EXPLICIT_DATE','horizon_quote':quote}])
    bind_goal_inputs(extraction,'Đổi hạn laptop thành '+quote,{},date(2026,12,2))
    assert extraction.goals[0].horizon_months==expected


def test_evidence_goal_identity_survives_changed_output_order():
    from app.schemas.planner import ContextualGoalExtraction
    context={'active_goals':[{'goal_id':'car','title':'Xe','target_amount_vnd':45_000_000,'horizon_months':12},
        {'goal_id':'laptop','title':'Laptop','target_amount_vnd':25_000_000,'horizon_months':6}]}
    extraction=ContextualGoalExtraction(intent='ADJUST_PLAN',goals=[
        {'goal_id':'laptop','title':'Laptop','horizon_months':12,'changed_fields':['horizon_months']},
        {'goal_id':'car','title':'Xe','changed_fields':[]}],goal_input_evidence=[
        {'goal_index':1,'goal_id':'laptop','target_kind':'INHERITED','horizon_kind':'DURATION','horizon_quote':'12 tháng'},
        {'goal_index':0,'goal_id':'car','target_kind':'INHERITED','horizon_kind':'INHERITED'}])
    bind_goal_inputs(extraction,'Đổi hạn laptop thành 12 tháng, giữ xe',context,date(2026,12,2))
    assert [g.horizon_months for g in extraction.goals]==[12,12]
    assert [g.target_amount_vnd for g in extraction.goals]==[25_000_000,45_000_000]


def test_explicit_horizon_edit_cannot_silently_inherit_old_deadline():
    from app.schemas.planner import ContextualGoalExtraction
    extraction=ContextualGoalExtraction(intent='ADJUST_PLAN',goals=[
        {'goal_id':'laptop','title':'Laptop','horizon_months':12,'changed_fields':['horizon_months']}],
        goal_input_evidence=[{'goal_index':0,'horizon_kind':'INHERITED'}])
    bind_goal_inputs(extraction,'Đổi hạn laptop thành 12 tháng',{'active_goals':[
        {'goal_id':'laptop','title':'Laptop','target_amount_vnd':25_000_000,'horizon_months':6}]},date(2026,12,2))
    assert extraction.goals[0].horizon_months is None


def test_explicit_target_edit_cannot_silently_restore_old_amount():
    from app.schemas.planner import ContextualGoalExtraction
    extraction=ContextualGoalExtraction(intent='ADJUST_PLAN',goals=[
        {'goal_id':'laptop','title':'Laptop','target_amount_vnd':25_000_000,'changed_fields':['target_amount_vnd']}],
        goal_input_evidence=[{'goal_index':0,'target_kind':'INHERITED','horizon_kind':'INHERITED'}])
    bind_goal_inputs(extraction,'Đổi giá laptop thành 30 triệu',{'active_goals':[
        {'goal_id':'laptop','title':'Laptop','target_amount_vnd':25_000_000,'horizon_months':6}]},date(2026,12,2))
    assert extraction.goals[0].target_amount_vnd is None


def test_fabricated_duration_quote_cannot_override_user_source():
    extraction=GoalExtractionResult(intent='CREATE_PLAN',goals=[{'title':'Máy ảnh','target_amount_vnd':27_000_000,'horizon_months':21}],goal_input_evidence=[{'goal_index':0,'horizon_kind':'DURATION','horizon_quote':'21 tháng'}])
    bind_goal_inputs(extraction,'Máy ảnh 27 triệu, góp 1,3 triệu/tháng',{},date(2026,12,1))
    assert extraction.goals[0].horizon_months is None


def test_pending_year_end_does_not_roll_a_second_year_on_followup():
    previous={'goals':[{'title':'Nhật','target_amount_vnd':50_000_000,'horizon_months':13}],
        'input_reference_date':'2026-12-01','goal_input_evidence':[{'goal_index':0,'deadline_date':'2027-12-31'}]}
    context={'pending_clarification':{'extraction':previous,'original_request':{'raw_text':'50 triệu đi Nhật cuối năm sau'}}}
    extraction=GoalExtractionResult(intent='CREATE_PLAN',goals=[{'title':'Nhật','target_amount_vnd':None,'horizon_months':13}],goal_input_evidence=[{'goal_index':0,'target_kind':'INHERITED','horizon_kind':'INHERITED'}])
    trusted=bind_goal_inputs(extraction,'Giữ mục tiêu đã nói',context,date(2027,1,1))
    assert extraction.goals[0].horizon_months==12
    assert extraction.goals[0].target_amount_vnd==50_000_000
    assert trusted=={0}


def test_active_goal_deadline_does_not_restart_when_only_target_changes():
    from app.schemas.planner import ContextualGoalExtraction
    context={'active_plan_reference_date':'2026-12-01','active_goals':[{'goal_id':'jp','title':'Nhật','target_amount_vnd':50_000_000,'horizon_months':13}]}
    extraction=ContextualGoalExtraction(intent='ADJUST_PLAN',goals=[{'goal_id':'jp','title':'Nhật','target_amount_vnd':60_000_000,'horizon_months':13,'changed_fields':['target_amount_vnd']}])
    bind_goal_inputs(extraction,'Tăng lên 60 triệu',context,date(2027,1,1))
    assert extraction.goals[0].horizon_months==12


@pytest.mark.parametrize('raw,quote,expected',[
    ('Tôi góp 24 triệu mỗi năm, không phải 24 triệu mỗi tháng','tôi góp 24000000 VND mỗi năm, không phải 24000000 VND mỗi tháng','Tôi góp 24 triệu mỗi năm, không phải 24 triệu mỗi tháng'),
    ('Đi sau một năm rưỡi','sau 18 tháng','sau một năm rưỡi'),
    ('Chỉ có 12 triệu','2 triệu',None),
    ('Chỉ có 6,5 triệu','5 triệu',None),
    ('Chi -2000000 VND','2000000 VND',None),
    ('24 triệu mỗi năm','24 triệu mỗi tháng',None),
    ('50 triệu đi Nhật','“50 triệu đi Nhật”','50 triệu đi Nhật'),
])
def test_source_mapping_preserves_units_numeric_boundaries_and_original_span(raw,quote,expected):
    from app.services.vi_financial_itn import bind_normalized_quote
    assert bind_normalized_quote(quote,raw)==expected
