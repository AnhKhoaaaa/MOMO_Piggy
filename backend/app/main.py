from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.planner import router as planner_router

app = FastAPI(
    title="Hoa Tiêu AI Wealth Copilot API",
    version="0.1.0",
    description="Backend API for Hoa Tieu financial planning and sandbox execution.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(planner_router, prefix="/api/v1/planner", tags=["planner"])


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "hoa-tieu-backend"}
