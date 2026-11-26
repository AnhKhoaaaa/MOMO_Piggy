from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes.planner import router as planner_router
from app.services.errors import DomainValidationError

app = FastAPI(
    title="Piggy AI Wealth Copilot API",
    version="0.1.0",
    description="Backend API for Piggy financial planning and sandbox execution.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(planner_router, prefix="/api/v1/planner", tags=["planner"])


@app.exception_handler(DomainValidationError)
def domain_validation_handler(
    request: Request, exc: DomainValidationError
) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "piggy-backend"}
