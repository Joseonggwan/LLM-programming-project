"""고정 시나리오를 계획하고 OpenAI 설명을 실행하는 CLI."""

import argparse
import json

from data.llm_explanation import explain_plan_with_openai
from data.planner import plan_scenario
from data.scenarios import SCENARIOS


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--scenario-id",
        default="multiple_safe_routes_010",
        help="실행할 scenario_id (기본값: multiple_safe_routes_010)",
    )
    parser.add_argument("--model", default=None, help="기본값은 OPENAI_MODEL 또는 gpt-6.1-terra")
    args = parser.parse_args()

    scenario = next(
        (item for item in SCENARIOS if item["scenario_id"] == args.scenario_id),
        None,
    )
    if scenario is None:
        known_ids = ", ".join(item["scenario_id"] for item in SCENARIOS)
        parser.error("알 수 없는 scenario_id입니다. 사용 가능: " + known_ids)

    plan = plan_scenario(scenario)
    explanation = explain_plan_with_openai(plan, scenario, model=args.model)
    print(
        json.dumps(
            {"plan": plan, "explanation": explanation},
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
