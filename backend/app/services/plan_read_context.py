"""Bind read-only questions to one persisted plan or one reviewed preview.

Both deterministic shortcuts and semantic routing use this boundary. Model IDs
are suggestions; missing/stale/ambiguous references never fall back silently.
"""
from dataclasses import dataclass
import re
from app.schemas.planner import SimulationResult
from app.services.turn_trace import record_turn_reference


class ReadReferenceUnclear(ValueError):
    pass


@dataclass(frozen=True)
class PlanReadContext:
    simulation: SimulationResult
    source: str
    plan_id: str | None
    plan_version: int | None
    preview_id: str | None
    goal_id: str | None
    month: int | None


def resolve_plan_read(*, request, action, saved, review, source='current', goal_id=None, month=None):
    text = request.raw_text.casefold()
    explicit_saved = bool(re.search(r'(?:kế hoạch|bản) (?:đã|đang) lưu', text))
    explicit_preview = bool(re.search(r'bản (?:xem thử|xem trước|vừa xem|chưa lưu)', text))
    if explicit_saved and explicit_preview:
        raise ReadReferenceUnclear('Bạn muốn xem kế hoạch đã lưu hay bản xem thử? Hãy chọn một bản để tính đúng số liệu.')
    if explicit_saved:
        source = 'saved'
    elif explicit_preview:
        source = 'preview'
    elif action == 'assess_installment_impact' and source == 'current':
        # Period contributions belong to a saved plan, not an independent draft.
        source = 'saved'
    if source == 'current':
        source = 'preview' if review else 'saved'
    if source == 'preview':
        if review is None:
            raise ReadReferenceUnclear('Chưa xác định được bản xem thử. Bạn muốn mở lại bản nào?')
        if review.active_plan_id != (saved.id if saved else None):
            raise ReadReferenceUnclear('Kế hoạch đã thay đổi sau bản xem thử này. Hãy tính lại bản xem thử trước khi đánh giá.')
        if action == 'assess_installment_impact':
            raise ReadReferenceUnclear('Bạn muốn đánh giá đề xuất giảm góp kỳ này của kế hoạch đã lưu, hay thay đổi bản xem thử?')
        simulation = review.simulation
    else:
        if saved is None:
            raise ReadReferenceUnclear('Chưa có kế hoạch đã lưu để đánh giá. Bạn muốn xem bản xem thử nào?')
        simulation = SimulationResult.model_validate(saved.simulation_json)
    goals = simulation.goal_projections
    named = [g for g in goals if g.title.casefold() in text]
    if len(named) > 1 and action == 'read_projection':
        raise ReadReferenceUnclear('Bạn muốn xem dự phóng của mục tiêu nào trong bản này?')
    if len(named) == 1:
        goal_id = named[0].goal_id
    elif goal_id is not None and goal_id not in {g.goal_id for g in goals}:
        raise ReadReferenceUnclear('Mục tiêu được hỏi không thuộc bản đang chọn. Bạn muốn xem mục tiêu nào?')
    elif goal_id is None and len(goals) == 1:
        goal_id = goals[0].goal_id
    point = re.search(r'tháng (?:thứ )?(\d+)', text)
    year = re.search(r'(?:cuối )?năm thứ (\d+)', text)
    if point or year:
        month = int(point[1]) if point else int(year[1]) * 12
    result = PlanReadContext(simulation, source, saved.id if source == 'saved' else review.active_plan_id,
                            saved.version if saved else None, review.preview_id if source == 'preview' else None,
                            goal_id, month)
    record_turn_reference(action=action, source=source, plan_id=result.plan_id,
                          plan_version=result.plan_version, preview_id=result.preview_id,
                          goal_id=goal_id, projection_month=month,
                          policy_version=simulation.trace.policy_version if simulation.trace else None)
    return result
