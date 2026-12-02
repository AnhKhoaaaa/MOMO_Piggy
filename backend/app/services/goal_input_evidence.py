"""Bind each goal to user input; calendar arithmetic belongs to the backend."""
import calendar
import re
from datetime import date

from app.services.vi_financial_itn import normalize_vi_financial_text, bind_normalized_quote, _NUMBER, _parse_number


def duration_values(text):
    normalized = normalize_vi_financial_text(text)
    values = set()
    for match in re.finditer(r"(?<![\w.,-])(" + _NUMBER + r")\s+tháng\b", normalized, re.IGNORECASE):
        value = _parse_number(match[1].casefold())
        if value == int(value) and 0 < value <= 1200:
            values.add(int(value))
    return values


def months_until(today, deadline):
    if deadline <= today:
        return None
    months = (deadline.year-today.year)*12+deadline.month-today.month
    # Count future month-end installments that land on/before the deadline.
    # Do not add an installment after a mid-month deadline. Today's month-end
    # is treated as elapsed if today itself is already the last day.
    months += deadline.day == calendar.monthrange(deadline.year, deadline.month)[1]
    months -= today.day == calendar.monthrange(today.year, today.month)[1]
    return months if months > 0 else None


def installment_deadline(origin, months):
    index = origin.year*12 + origin.month-1 + (origin.day == calendar.monthrange(origin.year,origin.month)[1]) + months-1
    year, month = divmod(index, 12)
    return date(year,month+1,calendar.monthrange(year,month+1)[1])


def bind_goal_inputs(extraction, raw_text, context, today):
    """Return trusted target indexes; clear only horizons without usable provenance.

    This is input binding, not a keyword router. AI selects semantic temporal IDs;
    numeric duration/calendar conversion and inherited state checks run here.
    """
    pending = (context or {}).get("pending_clarification") or {}
    previous = pending.get("extraction", {}).get("goals", [])
    active = (context or {}).get("active_goals", [])
    sources = [raw_text]
    original = pending.get("original_request", {}).get("raw_text")
    if original:
        sources.append(original)
    reference = date.fromisoformat(pending["extraction"]["input_reference_date"]) if pending.get("extraction",{}).get("input_reference_date") else today
    extraction.input_reference_date = reference  # Never trust a model-supplied clock.
    trusted_targets = set()
    evidence = {item.goal_index: item for item in extraction.goal_input_evidence}
    if len(evidence) != len(extraction.goal_input_evidence):
        evidence = {}  # Duplicate bindings are ambiguous, never pick whichever came last.
    identified = {}
    for item in extraction.goal_input_evidence:
        if item.goal_id:
            identified.setdefault(item.goal_id, []).append(item)
    for index, goal in enumerate(extraction.goals):
        changed = set(getattr(goal, "changed_fields", []))
        goal_id = getattr(goal, "goal_id", None)
        if goal_id and identified:
            candidates = identified.get(goal_id, [])
            proof = candidates[0] if len(candidates) == 1 else None
        else:
            proof = evidence.get(index)
            if proof and proof.goal_id and proof.goal_id != goal_id:
                proof = None
        inherited_from_active = False
        inherited = next((g for g in active if g.get("goal_id") == getattr(goal,"goal_id",None)), None)
        inherited_from_active = inherited is not None
        if inherited is None:
            candidates = [g for g in previous + active if g.get("title") == goal.title]
            if len(candidates) == 1:
                inherited = candidates[0]
        if proof and proof.target_kind == "INHERITED" and inherited:
            if extraction.intent == "ADJUST_PLAN" and "target_amount_vnd" in changed:
                goal.target_amount_vnd = None  # Explicit edits cannot inherit the value they replace.
            else:
                goal.target_amount_vnd = inherited.get("target_amount_vnd")
                goal.is_estimated_by_ai = inherited.get("is_estimated_by_ai", False)
                if goal.target_amount_vnd is not None and not goal.is_estimated_by_ai:
                    trusted_targets.add(index)
        quote = next((bound for source in sources if (bound := bind_normalized_quote(proof.target_quote, source)) is not None), None) if proof and proof.target_quote else None
        if quote and proof:
            proof.target_quote=quote
        if quote and any(quote in source for source in sources) and goal.target_amount_vnd is not None:
            if re.search(r"(?<!\d)"+str(goal.target_amount_vnd)+r" VND\b", normalize_vi_financial_text(quote)):
                trusted_targets.add(index)
                goal.is_estimated_by_ai = False
        # Unchanged stored deadlines are already trusted, but explicit edits need new proof.
        if extraction.intent == "ADJUST_PLAN" and inherited and "target_amount_vnd" not in changed and goal.target_amount_vnd is None:
            goal.target_amount_vnd = inherited.get("target_amount_vnd")
        if inherited and ((extraction.intent == "ADJUST_PLAN" and "horizon_months" not in changed) or
                (extraction.intent != "ADJUST_PLAN" and proof and proof.horizon_kind == "INHERITED")):
            old_proof = next((p for p in pending.get("extraction",{}).get("goal_input_evidence",[]) if p.get("goal_index") < len(previous) and previous[p["goal_index"]].get("title")==goal.title),None)
            deadline = date.fromisoformat(old_proof["deadline_date"]) if old_proof and old_proof.get("deadline_date") else None
            if not deadline and inherited.get("horizon_months"):
                origin = date.fromisoformat(context["active_plan_reference_date"]) if inherited_from_active and context.get("active_plan_reference_date") else reference
                deadline = installment_deadline(origin,inherited["horizon_months"])
            goal.horizon_months = months_until(today,deadline) if deadline else None
            if proof:
                proof.deadline_date=deadline
            continue
        quote = next((bound for source in sources if (bound := bind_normalized_quote(proof.horizon_quote, source)) is not None), None) if proof and proof.horizon_quote else None
        if quote and proof:
            proof.horizon_quote=quote
        if not proof or not quote or not any(quote in source for source in sources):
            goal.horizon_months = None
            continue
        # A quoted numeric duration is verifiable even if the model labels it
        # as a calendar date. Only the entire unit-bearing span qualifies;
        # calendar dates, mixed spans and contribution cycles never do.
        if (proof.horizon_kind == "EXPLICIT_DATE" and proof.deadline_date is None
                and re.fullmatch(r"\d+ tháng", normalize_vi_financial_text(quote))):
            proof.horizon_kind = "DURATION"
        if proof.horizon_kind == "DURATION":
            values = duration_values(quote)
            duration = next(iter(values)) if len(values)==1 else None
            origin = today if quote in raw_text else reference
            proof.deadline_date = installment_deadline(origin,duration) if duration else None
            goal.horizon_months = months_until(today,proof.deadline_date) if proof.deadline_date else None
        elif proof.horizon_kind in ("END_OF_CURRENT_YEAR", "END_OF_NEXT_YEAR"):
            deadline = date(reference.year+(proof.horizon_kind=="END_OF_NEXT_YEAR"),12,31)
            proof.deadline_date=deadline
            goal.horizon_months = months_until(today, deadline)
        elif proof.horizon_kind == "EXPLICIT_DATE" and proof.deadline_date:
            deadline = proof.deadline_date
            # Literal calendar dates are verifiable. Other calendar expressions
            # need a clarification rather than trusting a fabricated ISO date.
            forms = [deadline.isoformat(),f"{deadline.day}/{deadline.month}/{deadline.year}",f"{deadline.day:02}/{deadline.month:02}/{deadline.year}"]
            goal.horizon_months = months_until(today, deadline) if any(form in quote for form in forms) else None
        else:
            goal.horizon_months = None
    return trusted_targets
