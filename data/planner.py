"""시나리오 입력부터 안전 판정과 빠른 경로 추천까지 조정한다."""

from typing import Any

from data.route_selection import select_fastest_route
from data.safety_rules import check_scenario


def plan_scenario(scenario: dict[str, Any]) -> dict[str, Any]:
    """경로별 안전 결과, 비교 정보, 추천 경로를 하나의 구조로 반환한다."""
    safety = check_scenario(scenario)
    selection = select_fastest_route(scenario, safety_result=safety)
    route_lookup = {
        route["route_id"]: route
        for route in scenario.get("route_data", {}).get("routes", [])
    }

    route_assessments = []
    for route_id, result in safety["route_results"].items():
        route = route_lookup[route_id]
        route_assessments.append(
            {
                "route_id": route_id,
                "candidate_source": route["candidate_source"],
                "distance_m": route["distance_m"],
                "duration_s": route["duration_s"],
                "safety_decision": result["safety_decision"],
                "safety_reasons": result["reasons"],
                "eligible_for_selection": result["safety_decision"] == "allow",
                "steps": route["steps"],
            }
        )

    selected_id = selection["recommended_route_id"]
    recommendation = None
    if selected_id is not None:
        recommendation = {
            "route_id": selected_id,
            "distance_m": selection["distance_m"],
            "duration_s": selection["duration_s"],
        }

    return {
        "scenario_id": scenario.get("scenario_id"),
        "safety_decision": safety["safety_decision"],
        "safety_reasons": safety["reasons"],
        "route_assessments": route_assessments,
        "selection_status": selection["selection_status"],
        "recommendation": recommendation,
        "ranked_safe_routes": selection["ranked_safe_routes"],
        "route_search": selection["route_search"],
        "selection_reason": selection["reason"],
    }
