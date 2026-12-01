# Independent architecture review — 2026-12-01

Scope: semantic routing, Core execution boundaries, narration, pending state, and stored-plan context on `feat/ui-core-integration`. Reviewed the working tree and the actual-provider traces in `semantic_v4/conversations.json`; these traces include an earlier source snapshot and must not be treated as proof of the latest working tree. No commit or push performed.

## Confirmed findings

### P1 — A recurring contribution is acknowledged but discarded before solving

Evidence: `semantic_v4` case `weekly`. User says “Mỗi tuần mình để dành 500k … sau 6 tháng”; the assistant explicitly acknowledges 500,000 VND/week. After the user supplies a 20,000,000 VND target, the solver receives `budget_override_vnd=None`. The result uses 10,000,000 VND/month household surplus and proposes 3,400,000 VND/month, then declares the plan feasible. The user's weekly constraint corresponds to 2,166,666.66… VND/month before the policy's conservative rounding, so this materially reverses feasibility.

Cause: the former `goal_nlp_service.py:460–464` represented recurring contribution only as question wording; `GoalExtractionResult` had no contribution slot. `agent_orchestrator.py:537–540` consumes only `effective_request.monthly_budget_override_vnd`. The semantic `delegate_planner` contract does not carry planner parameters. This affects monthly contribution limits as well as weekly ones, and adding wording to a router prompt cannot repair the missing state contract.

Remediation now implemented in this review's delegated scope: `RecurringContribution` on `GoalExtractionResult`, including period, original evidence quote, and backend-bound source text; persisted automatically inside pending extraction; `recurring_contribution.py` validates numeric period relationships and converts with exact fractions, using 52/12 for weekly and flooring to policy. `test_recurring_semantics.py` covers multiple clarification turns, zero, wrong amount/period evidence, and immutable inherited provenance. Root must connect this typed result to the effective solver request before calculating. A typed `recurring_contribution_status` separates NOT_STATED/STATED/AMBIGUOUS: a stated contribution with a missing slot gets one bounded repair, then clarification while preserving unresolved state; income/expense recurrence alone does not trigger this guard. The backend no longer acknowledges a recurring contribution from a regex-only display string. The model still has responsibility for semantic role extraction; do not claim deterministic proof of financial role just from a matching amount and period.

### P1 — Generic clarification replaces the task state instead of preserving it

Evidence in reviewed source: `semantic_router.py:143–169` can turn a valid intended tool into a generic `clarify` after evidence repair or money-role rejection. `agent_orchestrator.py:351–357` saves a `pending_response`, whose `core_chat_service.py:124–129` extraction is `ASK_PRODUCT_QA`, without the intended action/arguments. Existing `core_chat_pending` may retain a different question ID. On the next answer the semantic router cannot reliably recover the pending tool or merge the already established parameters; a financial input clarification becomes a fresh intent decision.

Architecture fix: a single pending-operation envelope containing intent, partial typed arguments, unresolved slots, provenance, and operation/question IDs. Parameter validation failures should produce a clarification *of that operation*. Commit updates to the pending envelope and public question together. An explicit task switch should create a new operation; a slot answer should update the existing one. This does not require matching additional user phrases.

### P1 — Persisting a contextual clarification loses stable goal identity and patch semantics

Confirmed with an isolated model roundtrip: `ContextualGoalExtraction` contains `goal_id="car"` and `changed_fields=["horizon_months"]`; wrapping it in the former `PendingClarification.extraction: GoalExtractionResult` and calling `model_dump()` drops both fields. This happens before `PlannerMemoryStore.save_turn` writes the JSON. A later clarification cannot reliably recover the intended goal/patch, especially for renamed or multiple similar goals. Merely adding `SerializeAsAny` would preserve the JSON but fail hydration because the base goal schema rejects the contextual fields.

Remediation implemented: centralize `ReferencedGoal` and `ContextualGoalExtraction` in the schema module, retain service imports for compatibility, and use `SerializeAsAny[GoalExtractionResult | ContextualGoalExtraction]` for pending extraction. Both serialization and validation now preserve stable goal ID and changed fields. Tests cover a real JSON roundtrip and a contextual adjustment continuing with a persisted recurring contribution.

### P1 — Stored-plan optimization can silently adopt request defaults instead of stored constraints

Evidence in the source originally reviewed: `core_chat_service.py:230–258` loaded saved goals but resolved budget from `values.monthly_budget_vnd` or the request, and risk from `values.risk_level or request.risk_level`. `PlanGenerateRequest` defaults risk to 2 and budget to null. The semantic context included active goals, but no saved risk or contribution budget. Thus “optimize my current plan” could rerun at the default risk or a larger household budget, rather than improve the saved plan under its accepted constraints. The `semantic_v4` `novel-roadmap-a` result demonstrates the default full-surplus roadmap: 10,000,000 VND/month for a 45,000,000 VND target whose saved required contribution was about 3,700,000 VND/month.

Architecture fix: resolve a versioned baseline first (saved goals, saved contribution budget, user risk input/effective cap, EF settings, calculation context). Overlay only explicitly evidenced scenario changes. Label whether the answer describes a saved plan or a newly computed scenario. Single-goal analysis must disclose if it reuses money committed to other goals. Root has started changing this code during the review; re-run against nondefault saved budgets and risk levels, not only fixture defaults.

### P2 — The prose critic accepts a false relationship despite correct money tokens

Evidence: `semantic_v4` case `roadmap-scenario-repeat-3`. The user explicitly requests a 2,000,000 VND/month scenario and says not to use the entire surplus. Core correctly computes that scenario. The generated narrative then says “nếu bạn muốn không dùng toàn bộ khoản dư thì cần chỉnh lại kế hoạch rồi tính lại”. The critic returns every flag true and `issues=[]`. This is an actual false implication, not a numerical hallucination: the requested budget has already been honored.

Cause: `evidence_narrator.py:65` passes a prose reference, `:76` checks only money-token subset, and `:79–84` uses a correlated same-model critic as the remaining semantic gate. The money set cannot distinguish a user-selected budget from household surplus. The file honestly documents correlated verification, but that caveat does not prevent the observed output.

Architecture fix: send typed facts with IDs, roles, goal/version, units, and scenario scope to the writer. Render consequential predicates deterministically (e.g. requested budget applied, shortfall, whether already saved) and allow prose only around those facts. Validate references to fact IDs and preserve the resulting bindings; use the critic for additional review, not as the sole guard against role inversions. Maintain a semantic regression for this observed error.

### P2 — Money-role diagnostics are interpreted as machine verdicts

Evidence: `semantic_router.py:162` rejects whenever `verdict.issues` is nonempty even when `roles_supported=true`, `explicit_money_parameters_captured=true`, and `ambiguity_requires_clarification=false`. Positive commentary in that free-text list can therefore force a repair or generic clarification. This combines with the pending-state loss above.

Architecture fix: use an explicit machine-readable outcome and issue codes/severity. Validate consistency of verdict flags versus blocking issue codes. Diagnostic text should not independently change dispatch. Preserve the intended operation when asking for clarification.

### P2 — Assessment confirmation recalculates instead of binding an immutable preview

The comment at `core_chat_service.py:189` promises the exact stored preview. The actual `core_chat_pending` stores inputs only (`:203–210`), and the confirmation path re-reads cashflow and computes the emergency assessment again (`:225–228`, `:285–291` in the reviewed snapshot). If liquid EF or policy changes between display and confirmation, the result saved is not necessarily the one the user reviewed.

Architecture fix: persist the assessment result plus a calculation-context/version digest in the pending operation. On confirmation either save that exact compatible result, or reject stale context and show a new preview requiring confirmation. Avoid silently changing the approval target.

## Checks and boundaries

- Core actions are allowlisted; models cannot directly execute ledger transfers. Risk/EF saves require the exact confirmation operation plus explicit UI save permission, and plan changes remain governed by preview/apply flags. These are useful controls to retain.
- Missing or unsupported product sources remain a separate concern from semantic understanding. Broad routing does not make the current regex-based prospectus retrieval understand arbitrary product questions or resolve stale-source conflicts.
- The `long-memory` trace preserves the active 12-month goal despite model output copying a prior 28-month preview with `changed_fields=[]`. The answer is unnecessarily long but the stable-ID/changed-fields merge prevented a numerical state corruption in this observed case.
- The combined recurring/NLP suite passed 75/75, including typed contribution capture, bounded missing-slot repair, income/expense non-interference, invalid evidence, cross-turn inheritance, and contextual goal patch roundtrips. The existing exact-packet assertion now includes `raw_user_message` while retaining its normalized-input check.

## Acceptance conditions for the final architecture

Use traces that record the semantic decision, validated typed parameters, calculation context, tool result, persisted plan/pending state, and rendered answer. At minimum rerun: weekly or monthly limits across two clarification turns; two saved goals sharing one household budget; nondefault saved risk/budget followed by “same plan”; validation failure followed by a short slot answer; preview interrupted by a topic change; EF liquidity changed before confirmation; and narrator role inversions where the same money tokens are all present. Real-provider semantic diversity and deterministic contract tests address different failure modes and both are needed.
