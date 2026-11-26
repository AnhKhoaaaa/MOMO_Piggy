"""Run Goal NLP against the configured provider with a synthetic request."""

import argparse
import asyncio

from app.schemas.planner import PlanGenerateRequest
from app.services.goal_nlp_service import GoalNLPService
from app.services.llm_gateway import LLMGatewayError


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("text", nargs="?", default="Để dành 45 củ mua xe máy trong 1 năm")
    args = parser.parse_args()

    try:
        result = asyncio.run(GoalNLPService().analyze(
            PlanGenerateRequest(raw_text=args.text),
            allow_fallback=False,
        ))
    except LLMGatewayError as exc:
        parser.exit(1, f"{exc}\n")
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
