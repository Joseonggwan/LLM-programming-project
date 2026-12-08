"""A*로 안전 승인을 받은 경로 후보를 탐색하고 가장 빠른 경로를 선택한다."""

from typing import Any

from data.astar_routing import search_routes_a_star
from data.safety_rules import check_scenario


def select_fastest_route(
    scenario: dict[str, Any], safety_result: dict[str, Any] | None = None
) -> dict[str, Any]:
    """A* 탐색으로 allow 경로 후보를 예상 시간순으로 반환한다."""
    safety = safety_result or check_scenario(scenario)
    routes = scenario.get("route_data", {}).get("routes", [])
    route_lookup = {route["route_id"]: route for route in routes}
    eligible_routes = []
    excluded_candidates = []
    for route_id, result in safety["route_results"].items():
        if result["safety_decision"] != "allow":
            excluded_candidates.append(
                {
                    "route_id": route_id,
                    "safety_decision": result["safety_decision"],
                    "reason": "; ".join(result["reasons"]),
                }
            )
            continue
        eligible_routes.append(route_lookup[route_id])

    search = search_routes_a_star(eligible_routes)
    route_search = {**search, "excluded_candidates": excluded_candidates}
    ranked_safe_routes = [
        {
            "route_id": candidate["route_id"],
            "duration_s": candidate["candidate_duration_s"],
            "distance_m": candidate["distance_m"],
            "safety_decision": "allow",
        }
        for candidate in search["ranked_candidates"]
    ]

    if ranked_safe_routes:
        selected = ranked_safe_routes[0]
        return {
            "selection_status": "selected",
            "recommended_route_id": selected["route_id"],
            "duration_s": selected["duration_s"],
            "distance_m": selected["distance_m"],
            "ranked_safe_routes": ranked_safe_routes,
            "route_search": route_search,
            "reason": (
                "안전 검사를 통과한 geometry 후보 그래프를 A*로 탐색해 "
                "예상 주행 시간이 가장 짧은 경로를 선택함"
            ),
        }

    if safety["safety_decision"] == "review":
        return {
            "selection_status": "review",
            "recommended_route_id": None,
            "duration_s": None,
            "distance_m": None,
            "ranked_safe_routes": [],
            "route_search": route_search,
            "reason": "승인 가능한 경로가 없어 추가 확인 전 추천을 보류함",
        }

    return {
        "selection_status": "no_safe_route",
        "recommended_route_id": None,
        "duration_s": None,
        "distance_m": None,
        "ranked_safe_routes": [],
        "route_search": route_search,
        "reason": "모든 후보가 안전 규칙에 의해 차단되어 경로를 추천하지 않음",
    }
