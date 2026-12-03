"""Small, single-worker protections for the public anonymous MVP."""
import asyncio
import base64
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import wraps
import hashlib
import hmac
import os
import re
import secrets
import threading
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from app.database.session import get_db
from app.models import DemoSession

COOKIE = "piggy_owner"
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}\Z")
SID = re.compile(r"[A-Za-z0-9_-]{1,36}\Z")


def enabled():
    return os.getenv('PIGGY_SECURITY_ENABLED', 'true').lower() == 'true'


def setting(name, default):
    return max(1, int(os.getenv(name, str(default))))


def allowed_origins():
    return [v.strip() for v in os.getenv('PIGGY_ALLOWED_ORIGINS', 'http://localhost:3000,http://127.0.0.1:3000').split(',') if v.strip()]


def denied():
    return HTTPException(403, 'Phiên dùng thử không còn quyền truy cập. Hãy bắt đầu phiên mới.',
                         headers={'X-Piggy-Session-Reset': '1'})


def limited(message, retry=5):
    return HTTPException(429, message, headers={'Retry-After': str(retry)})


def owner_hash(token):
    return base64.urlsafe_b64encode(hashlib.sha256(token.encode()).digest()).decode().rstrip('=')


@dataclass
class RequestContext:
    ip: str
    owner: str | None = None


CURRENT_REQUEST: ContextVar[RequestContext | None] = ContextVar('public_request', default=None)


class GuardState:
    def __init__(self):
        self.lock = threading.Lock()
        self.windows = {}
        self.owners_busy = set()
        self.owner_waiters = {}
        self.model_active = 0
        self.model_waiters = 0

    def _check(self, key, limit, seconds, now):
        count, start = self.windows.get(key, (0, now))
        if now - start >= seconds:
            count, start = 0, now
        if count >= limit:
            raise limited('Tạm đạt giới hạn bảo vệ tài nguyên. Bạn vui lòng thử lại sau.', max(1, int(seconds - (now-start))))
        return count, start

    def charge(self, rules):
        now = monotonic()
        with self.lock:
            # Bounded cardinality: rotating cookies/IPs cannot grow memory forever.
            if len(self.windows) >= 10000:
                self.windows = {k:v for k,v in self.windows.items() if now-v[1] < 86400}
                if len(self.windows) >= 10000:
                    raise limited('Hệ thống đang bận, vui lòng thử lại sau.', 30)
            values = [(key, self._check(key, cap, seconds, now)) for key,cap,seconds in rules]
            for key,(count,start) in values:
                self.windows[key] = (count+1,start)


STATE = GuardState()


class PublicSecurityMiddleware:
    """Bound the raw body before JSON/CSV parsing, including chunked requests."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or not scope['path'].startswith('/api/') or not enabled():
            return await self.app(scope, receive, send)
        request = Request(scope)
        ip = request.client.host if request.client else 'unknown'
        if os.getenv('PIGGY_TRUST_CADDY', 'false').lower() == 'true':
            ip = request.headers.get('x-piggy-client-ip', ip)
        try:
            if request.method not in ('GET','HEAD','OPTIONS'):
                origin = request.headers.get('origin')
                if origin and origin not in allowed_origins():
                    raise HTTPException(403, 'Nguồn yêu cầu không được phép.')
            STATE.charge([('requests:'+ip,setting('PIGGY_REQUESTS_PER_MINUTE',600),60)])
            limit = setting('PIGGY_MAX_BODY_BYTES',1048576)
            length = request.headers.get('content-length')
            if length and (not length.isdecimal() or int(length) > limit):
                raise HTTPException(413, 'Dữ liệu gửi lên quá lớn; tối đa 1 MB.')
            chunks, size = [], 0
            while True:
                message = await receive()
                if message['type'] == 'http.disconnect':
                    return
                chunk = message.get('body',b'')
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, 'Dữ liệu gửi lên quá lớn; tối đa 1 MB.')
                chunks.append(chunk)
                if not message.get('more_body',False):
                    break
        except HTTPException as e:
            return await JSONResponse({'detail':e.detail},status_code=e.status_code,headers=e.headers)(scope,receive,send)
        body, delivered = b''.join(chunks), False
        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {'type':'http.request','body':body,'more_body':False}
            return await receive()
        async def protected_send(message):
            if message['type']=='http.response.start':
                message['headers'] = list(message.get('headers',[])) + [(b'cache-control',b'no-store')]
            await send(message)
        context = RequestContext(ip)
        token = CURRENT_REQUEST.set(context)
        try:
            await self.app(scope,replay,protected_send)
        finally:
            CURRENT_REQUEST.reset(token)


async def require_session_access(request: Request, db: Annotated[Session,Depends(get_db)]):
    if not enabled():
        return
    sid = request.path_params.get('session_id')
    if sid is None and request.method == 'POST' and request.url.path.endswith(('/suitability/assess','/emergency-fund/assess','/auth-policy/evaluate')):
        body = await request.json()
        sid = body.get('session_id') if isinstance(body,dict) else None
    token = request.cookies.get(COOKIE,'')
    if sid is None:
        return
    if not isinstance(sid,str) or not SID.fullmatch(sid) or not TOKEN.fullmatch(token):
        raise denied()
    row = db.get(DemoSession,sid)
    expiry = row.expires_at.replace(tzinfo=UTC) if row and row.expires_at.tzinfo is None else row.expires_at if row else None
    owner = owner_hash(token)
    if row is None or not hmac.compare_digest(row.owner_id,owner) or expiry <= datetime.now(UTC):
        raise denied()
    context = CURRENT_REQUEST.get()
    if context:
        context.owner = owner


async def serialize_ai_turn(request: Request):
    context = CURRENT_REQUEST.get()
    is_ai = request.method in ('POST','PUT') and request.url.path.endswith(('/plan/generate','/interpret','/cashflow/analyze','/cashflow/refresh','/cashflow/import-csv','/plan-preview'))
    if not enabled() or not context or not is_ai:
        yield
        return
    owner = context.owner or 'ip:'+context.ip
    with STATE.lock:
        pending = STATE.owner_waiters.get(owner,0)
        if pending >= 4:
            raise limited('Phiên đang có nhiều yêu cầu chờ. Vui lòng đợi kết quả hiện tại.',2)
        STATE.owner_waiters[owner] = pending+1
    acquired = False
    try:
        deadline = monotonic()+setting('PIGGY_QUEUE_WAIT_SECONDS',30)
        while not acquired:
            with STATE.lock:
                if owner not in STATE.owners_busy:
                    STATE.owners_busy.add(owner)
                    acquired=True
            if not acquired:
                if monotonic() >= deadline:
                    raise limited('Lượt trước vẫn đang xử lý. Vui lòng đợi kết quả rồi thử lại.',2)
                await asyncio.sleep(0.05)
        yield
    finally:
        with STATE.lock:
            if acquired:
                STATE.owners_busy.discard(owner)
            STATE.owner_waiters[owner]-=1
            if not STATE.owner_waiters[owner]:
                del STATE.owner_waiters[owner]


def model_call(fn):
    """Charge each actual provider attempt, including retry, fallback and search."""
    @wraps(fn)
    async def guarded(*args,**kwargs):
        context=CURRENT_REQUEST.get()
        if not enabled() or context is None:
            return await fn(*args,**kwargs)
        acquired=False
        with STATE.lock:
            if STATE.model_waiters>=24:
                raise limited('Hệ thống AI đang bận, vui lòng thử lại sau.',5)
            STATE.model_waiters+=1
        try:
            deadline=monotonic()+setting('PIGGY_QUEUE_WAIT_SECONDS',30)
            while not acquired:
                with STATE.lock:
                    if STATE.model_active<setting('PIGGY_MODEL_CONCURRENCY',6):
                        STATE.model_active+=1
                        acquired=True
                if not acquired:
                    if monotonic()>=deadline:
                        raise limited('Hệ thống AI đang bận, vui lòng thử lại sau.',5)
                    await asyncio.sleep(0.05)
            owner=context.owner or 'ip:'+context.ip
            STATE.charge([
                ('model-owner:'+owner,setting('PIGGY_MODEL_OWNER_10MIN',600),600),
                ('model-ip:'+context.ip,setting('PIGGY_MODEL_IP_10MIN',1200),600),
                ('model-global-hour',setting('PIGGY_MODEL_GLOBAL_HOUR',2400),3600),
                ('model-global-day',setting('PIGGY_MODEL_GLOBAL_DAY',6000),86400),
            ])
            return await fn(*args,**kwargs)
        finally:
            with STATE.lock:
                if acquired:
                    STATE.model_active-=1
                STATE.model_waiters-=1
    return guarded


access_router=APIRouter()


@access_router.post('/sessions/{session_id}/access')
async def session_access(session_id:str, request:Request, response:Response, db:Annotated[Session,Depends(get_db)]):
    if not SID.fullmatch(session_id):
        raise HTTPException(422,'Mã phiên không hợp lệ.')
    token=request.cookies.get(COOKIE,'')
    if not TOKEN.fullmatch(token):
        token=secrets.token_urlsafe(32)
    owner=owner_hash(token)
    row=db.get(DemoSession,session_id)
    if row is None:
        context=CURRENT_REQUEST.get()
        ip=context.ip if context else request.client.host if request.client else 'unknown'
        STATE.charge([('new-session:'+ip,setting('PIGGY_NEW_SESSIONS_10MIN',60),600),
                      ('new-session-global',setting('PIGGY_NEW_SESSIONS_DAY',2000),86400)])
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert
        insert=pg_insert if db.get_bind().dialect.name=='postgresql' else sqlite_insert
        db.execute(insert(DemoSession).values(id=session_id,owner_id=owner,display_name='Piggy Sandbox',
            seed_scenario='custom',expires_at=datetime.now(UTC)+timedelta(days=30)).on_conflict_do_nothing(index_elements=[DemoSession.id]))
        db.commit()
        row=db.get(DemoSession,session_id,populate_existing=True)
    expiry=row.expires_at.replace(tzinfo=UTC) if row.expires_at.tzinfo is None else row.expires_at
    if not hmac.compare_digest(row.owner_id,owner) or expiry<=datetime.now(UTC):
        raise denied()
    response.set_cookie(COOKIE,token,max_age=30*86400,httponly=True,
        secure=os.getenv('PIGGY_COOKIE_SECURE','false').lower()=='true',samesite='lax',path='/api/v1/planner')
    response.headers['Cache-Control']='no-store'
    return {'session_id':session_id}
