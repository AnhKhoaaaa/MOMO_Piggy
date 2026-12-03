from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

from app.api.routes.expense_cases import router as expense_router
from app.api.routes.planner import router as planner_router
from app.services.public_security import (
    PublicSecurityMiddleware, access_router, allowed_origins,
    require_session_access, serialize_ai_turn,
)
from app.services.errors import DomainValidationError
from app.services.execution_service import WithdrawalScheduleConflict
from app.services.ledger_service import InsufficientFundsError, ServiceNotFoundError
from app.services.planner_contracts import (
    CashflowNotConfiguredError,
    PlanVersionConflictError,
)

app = FastAPI(
    title="Piggy AI Wealth Copilot API",
    version="0.1.0",
    description="Backend API for Piggy financial planning and sandbox execution.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Piggy-Session-Reset", "Retry-After"],
)

app.add_middleware(PublicSecurityMiddleware)
app.include_router(access_router, prefix="/api/v1/planner", tags=["sessions"])
app.include_router(expense_router, prefix="/api/v1/planner", tags=["planner"], dependencies=[Depends(require_session_access), Depends(serialize_ai_turn)])
app.include_router(planner_router, prefix="/api/v1/planner", tags=["planner"], dependencies=[Depends(require_session_access), Depends(serialize_ai_turn)])


@app.exception_handler(DomainValidationError)
def domain_validation_handler(
    _request: Request, exc: DomainValidationError
) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(PlanVersionConflictError)
@app.exception_handler(CashflowNotConfiguredError)
async def conflict_error(_request, exc):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(WithdrawalScheduleConflict)
async def withdrawal_schedule_error(_request, exc):
    return JSONResponse(
        status_code=409, content={"detail": str(exc), "code": "WITHDRAWAL_SCHEDULE"}
    )


@app.exception_handler(ServiceNotFoundError)
async def missing_error(_request, exc):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(InsufficientFundsError)
async def funds_error(_request, exc):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.get("/test-ui", response_class=HTMLResponse, include_in_schema=False)
def core_test_ui():
    return HTMLResponse(
        (Path(__file__).parent / "static" / "test-ui.html").read_text(encoding="utf-8")
    )


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "piggy-backend"}
