"""10개 정적 시나리오의 계획 결과 및 LLM 설명을 평가·저장한다."""

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from data.llm_explanation import (
    build_explanation_input,
    explain_plan_with_openai,
)
from data.planner import plan_scenario
from data.scenarios import SCENARIOS


RESULT_PATH = Path(__file__).resolve().parent.parent / "results" / "llm_explanation_eval.json"


def _source_path_exists(root: dict[str, Any], path: str) -> bool:
    """plan.route_assessments[0].steps 형식의 근거 경로를 해석한다."""
    parts = re.findall(r"([^.[\]]+)|\[(\d+)\]", path)
    if not parts:
        return False

    current: Any = root
    for key, index in parts:
        try:
            if key:
                if not isinstance(current, dict) or key not in current:
                    return False
                current = current[key]
            else:
                if not isinstance(current, list):
                    return False
                current = current[int(index)]
        except (IndexError, KeyError, TypeError, ValueError):
            return False
    return True


def _evaluate_scenario(scenario: dict[str, Any]) -> dict[str, Any]:
    plan = plan_scenario(scenario)
    explanation = explain_plan_with_openai(plan, scenario)
    input_payload = build_explanation_input(plan, scenario)

    expected = scenario["expected"]
    actual_route_decisions = {
        route["route_id"]: route["safety_decision"]
        for route in plan["route_assessments"]
    }
    selected_route_id = (
        plan["recommendation"]["route_id"] if plan["recommendation"] else None
    )
    evidence_refs = explanation["evidence_refs"]
    evidence_paths_valid = all(
        _source_path_exists(input_payload, item["source_path"])
        for item in evidence_refs
    )

    plan_matches_expectation = (
        plan["safety_decision"] == expected["safety_decision"]
        and actual_route_decisions == expected["route_decisions"]
        and selected_route_id == expected["expected_route_id"]
    )
    output_complete = all(
        field in explanation and isinstance(explanation[field], list)
        for field in ("route_comparisons", "segments", "risks", "unknowns", "evidence_refs")
    ) and bool(explanation["summary"]) and bool(explanation["selection_explanation"])

    return {
        "scenario_id": scenario["scenario_id"],
        "evaluation": {
            "plan_matches_expected": plan_matches_expectation,
            "output_complete": output_complete,
            "route_comparisons_cover_candidates": {
                item["route_id"] for item in explanation["route_comparisons"]
            }
            == set(actual_route_decisions),
            "evidence_paths_valid": evidence_paths_valid,
            "segments_reference_selected_route": all(
                item["route_id"] == selected_route_id
                for item in explanation["segments"]
            )
            and (selected_route_id is not None or not explanation["segments"]),
            "passed": False,
        },
        "plan": plan,
        "explanation": explanation,
    }


def _save(payload: dict[str, Any]) -> None:
    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp_path = RESULT_PATH.with_suffix(".tmp")
    temp_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temp_path.replace(RESULT_PATH)


def main() -> None:
    result = {
        "model": "gpt-6.1-terra",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "scenario_results": [],
    }

    for scenario in SCENARIOS:
        try:
            entry = _evaluate_scenario(scenario)
        except Exception as exc:  # 기록은 오류 종류만 남기며 비밀값/응답 전문은 저장하지 않는다.
            result["scenario_results"].append(
                {
                    "scenario_id": scenario["scenario_id"],
                    "evaluation": {"passed": False},
                    "error_type": type(exc).__name__,
                }
            )
            _save(result)
            print("{}: ERROR ({})".format(scenario["scenario_id"], type(exc).__name__))
            break

        checks = entry["evaluation"]
        checks["passed"] = all(
            checks[key]
            for key in (
                "plan_matches_expected",
                "output_complete",
                "route_comparisons_cover_candidates",
                "evidence_paths_valid",
                "segments_reference_selected_route",
            )
        )
        result["scenario_results"].append(entry)
        _save(result)
        print(
            "{}: {} (plan={}, complete={}, evidence={}, route refs={})".format(
                scenario["scenario_id"],
                "PASS" if checks["passed"] else "FAIL",
                checks["plan_matches_expected"],
                checks["output_complete"],
                checks["evidence_paths_valid"],
                checks["segments_reference_selected_route"],
            )
        )

    completed = len(result["scenario_results"])
    passed = sum(
        bool(entry.get("evaluation", {}).get("passed"))
        for entry in result["scenario_results"]
    )
    result["summary"] = {
        "completed": completed,
        "total": len(SCENARIOS),
        "passed": passed,
        "failed": completed - passed,
        "semantic_grounding_review_required": True,
    }
    result["finished_at"] = datetime.now(timezone.utc).isoformat()
    _save(result)
    print("Summary: {}/{} passed; saved to {}".format(passed, len(SCENARIOS), RESULT_PATH))


if __name__ == "__main__":
    main()
