"""Run from backend: python -m scripts.seed_planner_personas."""

from datetime import date

from sqlalchemy.orm import Session

from app.database.session import get_engine
from app.schemas.planner import CashflowAnalyzeRequest
from app.services.cashflow_service import CashflowService
from app.services.persona_seed import PERSONAS


def main():
    with Session(get_engine()) as db:
        for persona in PERSONAS:
            result = CashflowService(db, today=date.today()).configure(
                persona,
                CashflowAnalyzeRequest(persona_id=persona, consent_granted=True),
            )
            print(persona, result.model_dump_json())
        db.commit()


if __name__ == "__main__":
    main()
