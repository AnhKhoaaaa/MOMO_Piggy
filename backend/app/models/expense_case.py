from sqlalchemy import JSON, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.planner import PlannerRecord


class ExpenseCase(PlannerRecord, Base):
    __tablename__ = "expense_cases"
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    terms: Mapped[dict] = mapped_column(JSON, nullable=False)
    review: Mapped[dict] = mapped_column(JSON, nullable=False)
    refills: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    receipt: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
