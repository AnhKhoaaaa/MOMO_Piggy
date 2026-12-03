"""A release evaluation must fail on semantic errors, outages or empty evidence."""

def require_passed(rows):
    rows = list(rows)
    failed = [row for row in rows if row.get("outcome") != "PASS"]
    if not rows or failed:
        raise SystemExit(f"Release gate failed: {len(failed)}/{len(rows)} non-passing turns; empty runs cannot pass")
