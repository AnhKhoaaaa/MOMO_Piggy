"""SQLAlchemy models scaffold for Hoa Tieu planner tables.

Tables to migrate alongside Fintech-Sandbox-API core tables:
- consent_records
- cashflow_transactions_meta
- user_category_rules
- financial_plans (versioned v1..vN, is_active, parent_plan_id, change_reason)
- chat_messages (short-term sliding window + conversation_summary)
- user_memory_facts (long-term preference memory with ACTIVE/SUPERSEDED status)
"""
