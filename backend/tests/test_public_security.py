"""Exercise public ownership and abuse guards separately from business fixtures."""
import asyncio
from datetime import UTC, datetime, timedelta
import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from starlette.requests import Request
from app.models import DemoSession
from app.services import public_security as guard
from app.services.errors import DomainValidationError
from app.services.sandbox_adapter import parse_cashflow_csv
from app.schemas.planner import PlanGenerateRequest, CashflowAnalyzeRequest
BASE='/api/v1/planner'

@pytest.fixture(autouse=True)
def security_on(monkeypatch):
    monkeypatch.setenv('PIGGY_SECURITY_ENABLED','true')
    monkeypatch.setenv('PIGGY_TRUST_CADDY','false')
    monkeypatch.setenv('PIGGY_COOKIE_SECURE','false')
    monkeypatch.setattr(guard,'STATE',guard.GuardState())

def test_owner_cookie_blocks_other_browser_and_legacy(api_client,db):
    sid='owner-test'; base=f'{BASE}/sessions/{sid}'
    r=api_client.post(base+'/access'); assert r.status_code==200
    assert 'HttpOnly' in r.headers['set-cookie']
    cookie=api_client.cookies.get(guard.COOKIE)
    r=api_client.post(base+'/cashflow/analyze',json={'consent_granted':True,'persona_id':'tuan_kiet'})
    assert r.status_code==200,r.text
    assert api_client.get(base+'/state').status_code==200
    api_client.cookies.clear()
    for method,path in [('GET','/state'),('GET','/chat'),('POST','/sandbox/advance-period'),('DELETE','/cashflow/consent')]:
        assert api_client.request(method,base+path).status_code==403
    assert api_client.post(base+'/access').status_code==403
    assert api_client.post(BASE+'/sessions/second-owner/access').status_code==200
    assert api_client.get(base+'/state').status_code==403
    for path in ['/suitability/assess','/emergency-fund/assess','/auth-policy/evaluate']:
        assert api_client.post(BASE+path,json={'session_id':sid}).status_code==403
    api_client.cookies.clear(); api_client.cookies.set(guard.COOKIE,cookie,path=BASE)
    assert api_client.get(base+'/state').status_code==200
    db.add(DemoSession(id='legacy',owner_id='admin',display_name='old',expires_at=datetime.now(UTC)+timedelta(days=1)));db.commit()
    assert api_client.post(BASE+'/sessions/legacy/access').status_code==403

def test_expiry_and_csrf_origin(api_client,db):
    base=BASE+'/sessions/expire'
    assert api_client.post(base+'/access',headers={'Origin':'https://evil.test'}).status_code==403
    assert api_client.post(base+'/access',headers={'Origin':'http://localhost:3000'}).status_code==200
    row=db.get(DemoSession,'expire');row.expires_at=datetime.now(UTC)-timedelta(seconds=1);db.commit()
    r=api_client.post(base+'/access');assert r.status_code==403 and r.headers['x-piggy-session-reset']=='1'
    assert api_client.get(base+'/state').status_code==403

def test_body_and_input_bounds(api_client,monkeypatch):
    monkeypatch.setenv('PIGGY_MAX_BODY_BYTES','100')
    assert api_client.post(BASE+'/sessions/a/access',content='x'*101).status_code==413
    assert api_client.post(BASE+'/sessions/a/access',content=iter([b'x'*60,b'x'*60])).status_code==413
    with pytest.raises(ValidationError):PlanGenerateRequest(raw_text='x'*8001)
    with pytest.raises(ValidationError):CashflowAnalyzeRequest(consent_granted=True,override_transactions=[{}]*2001)
    csv='date,direction,amount_vnd,memo\n'+'2026-12-01,OUTFLOW,1000,test\n'*2000
    assert len(parse_cashflow_csv(csv))==2000
    with pytest.raises(DomainValidationError):parse_cashflow_csv(csv+'2026-12-01,OUTFLOW,1000,test\n')

def test_new_session_limits_survive_cookie_rotation(api_client,monkeypatch):
    monkeypatch.setenv('PIGGY_NEW_SESSIONS_10MIN','2')
    for n in range(2):
        api_client.cookies.clear();assert api_client.post(f'{BASE}/sessions/new-{n}/access').status_code==200
    api_client.cookies.clear();r=api_client.post(BASE+'/sessions/new-third/access')
    assert r.status_code==429 and r.headers.get('retry-after')

def test_cannot_spoof_ip_without_private_proxy_flag(api_client,monkeypatch):
    monkeypatch.setenv('PIGGY_REQUESTS_PER_MINUTE','2')
    for n in range(2):assert api_client.get(BASE+'/personas',headers={'X-Piggy-Client-IP':str(n)}).status_code==200
    assert api_client.get(BASE+'/personas',headers={'X-Piggy-Client-IP':'other'}).status_code==429
    monkeypatch.setenv('PIGGY_TRUST_CADDY','true')
    assert api_client.get(BASE+'/personas',headers={'X-Piggy-Client-IP':'proxy-real-ip'}).status_code==200

def test_actual_attempts_charge_failure_and_fallback(monkeypatch,api_client):
    monkeypatch.setenv('PIGGY_MODEL_OWNER_10MIN','2');calls=[]
    @guard.model_call
    async def provider(fail=False):
        calls.append(fail)
        if fail:raise RuntimeError('provider failed')
        return 'ok'
    async def scenario():
        token=guard.CURRENT_REQUEST.set(guard.RequestContext('ip','owner'))
        try:
            with pytest.raises(RuntimeError):await provider(True)
            assert await provider()=='ok'
            with pytest.raises(HTTPException) as e:await provider()
            assert e.value.status_code==429
        finally:guard.CURRENT_REQUEST.reset(token)
    asyncio.run(scenario());assert calls==[True,False]
    assert guard.STATE.model_active==guard.STATE.model_waiters==0
    assert api_client.get(BASE+'/personas').status_code==200

def test_continuous_chat_and_owner_queue():
    async def scenario():
        token=guard.CURRENT_REQUEST.set(guard.RequestContext('ip','owner'))
        request=Request({'type':'http','method':'POST','path':BASE+'/sessions/a/plan/generate','headers':[]})
        running=0;peak=0
        async def turn():
            nonlocal running,peak
            async for _ in guard.serialize_ai_turn(request):
                running+=1;peak=max(peak,running);await asyncio.sleep(.001);running-=1
        try:
            for _ in range(80):await turn()
            await asyncio.gather(turn(),turn(),turn());assert peak==1
        finally:guard.CURRENT_REQUEST.reset(token)
    asyncio.run(scenario());assert not guard.STATE.owners_busy and not guard.STATE.owner_waiters

def test_model_concurrency_and_cancellation(monkeypatch):
    monkeypatch.setenv('PIGGY_MODEL_CONCURRENCY','2')
    async def scenario():
        token=guard.CURRENT_REQUEST.set(guard.RequestContext('ip','owner'));running=0;peak=0
        @guard.model_call
        async def provider():
            nonlocal running,peak
            running+=1;peak=max(peak,running)
            try:await asyncio.sleep(.03)
            finally:running-=1
        try:
            await asyncio.gather(*(provider() for _ in range(6)));assert peak==2
            task=asyncio.create_task(provider());await asyncio.sleep(.001);task.cancel()
            with pytest.raises(asyncio.CancelledError):await task
        finally:guard.CURRENT_REQUEST.reset(token)
    asyncio.run(scenario());assert guard.STATE.model_active==guard.STATE.model_waiters==0

def test_gateway_fallback_cannot_bypass_attempt_cap(monkeypatch):
    import httpx
    from unittest.mock import AsyncMock
    from app.services.llm_gateway import LLMGateway, LLMSettings
    from app.schemas.planner import GoalExtractionResult
    monkeypatch.setenv('PIGGY_MODEL_OWNER_10MIN','1')
    original=httpx.AsyncClient;requests=[]
    def handler(request):
        requests.append(request);return httpx.Response(401,json={'error':{'message':'test'}})
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:original(transport=httpx.MockTransport(handler),**kw))
    gateway=LLMGateway(LLMSettings(_env_file=None,llm_provider='openai',openai_api_key='test-only',gemini_api_key='test-only',llm_gemini_fallback_enabled=True))
    fallback=AsyncMock(return_value='{"intent":"CREATE_PLAN"}');gateway._gemini=guard.model_call(fallback)
    async def scenario():
        token=guard.CURRENT_REQUEST.set(guard.RequestContext('ip','owner'))
        try:
            with pytest.raises(HTTPException) as e:await gateway.generate_structured(system='test',prompt='test',response_model=GoalExtractionResult)
            assert e.value.status_code==429
        finally:guard.CURRENT_REQUEST.reset(token)
    asyncio.run(scenario());assert len(requests)==1;fallback.assert_not_awaited()

def test_ai_queue_flood_and_cancel():
    async def scenario():
        token=guard.CURRENT_REQUEST.set(guard.RequestContext('ip','owner'))
        request=Request({'type':'http','method':'POST','path':BASE+'/sessions/a/plan/generate','headers':[]})
        entered=asyncio.Event();hold=asyncio.Event()
        async def turn():
            async for _ in guard.serialize_ai_turn(request):entered.set();await hold.wait()
        try:
            first=asyncio.create_task(turn());await entered.wait()
            others=[asyncio.create_task(turn()) for _ in range(3)];await asyncio.sleep(.01)
            with pytest.raises(HTTPException) as e:await turn()
            assert e.value.status_code==429
            for task in [first,*others]:task.cancel()
            await asyncio.gather(first,*others,return_exceptions=True)
        finally:guard.CURRENT_REQUEST.reset(token)
    asyncio.run(scenario());assert not guard.STATE.owners_busy and not guard.STATE.owner_waiters

def test_global_budget_across_owners_and_bounded_memory(monkeypatch):
    monkeypatch.setenv('PIGGY_MODEL_GLOBAL_DAY','1')
    @guard.model_call
    async def provider():return 'ok'
    async def scenario():
        token=guard.CURRENT_REQUEST.set(guard.RequestContext('ip1','owner1'))
        try:assert await provider()=='ok'
        finally:guard.CURRENT_REQUEST.reset(token)
        token=guard.CURRENT_REQUEST.set(guard.RequestContext('ip2','owner2'))
        try:
            with pytest.raises(HTTPException) as e:await provider()
            assert e.value.status_code==429
        finally:guard.CURRENT_REQUEST.reset(token)
    asyncio.run(scenario())
    for n in range(10001):
        try:guard.STATE.charge([(str(n),100,60)])
        except HTTPException:pass
    assert len(guard.STATE.windows)<=10000
