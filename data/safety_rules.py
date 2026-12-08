"""구조화/센서 입력을 이용한 경로별 안전 판정 규칙."""

from typing import Any


DECISIONS = {"allow", "block", "review"}


def check_route(scenario: dict[str, Any], route: dict[str, Any]) -> dict[str, Any]:
    """단일 후보 경로에 연결된 위험 정보만 검사한다."""
    route_id = route["route_id"]
    route_hazards = scenario.get("environment", {}).get("route_hazards")
    reasons: list[str] = []

    # 범위가 빠진 위험 데이터를 안전하다고 간주하지 않는다.
    if not isinstance(route_hazards, dict) or route_id not in route_hazards:
        return {
            "route_id": route_id,
            "safety_decision": "review",
            "reasons": ["이 경로의 위험 정보 범위가 입력되지 않아 검토가 필요함"],
        }

    hazards = route_hazards[route_id]
    if not isinstance(hazards, list):
        return {
            "route_id": route_id,
            "safety_decision": "review",
            "reasons": ["이 경로의 위험 정보 형식이 올바르지 않아 검토가 필요함"],
        }

    has_block = False
    has_review = False

    for hazard in hazards:
        if not isinstance(hazard, dict):
            has_review = True
            reasons.append("위험 정보 항목 형식이 올바르지 않아 검토가 필요함")
            continue
        hazard_type = hazard.get("type")

        if hazard_type == "traffic_signal":
            state = hazard.get("state")
            if state == "red":
                has_block = True
                reasons.append("적색 신호가 있는 구간을 통과하므로 경로 차단")
            elif state in {"yellow", "unknown", None}:
                has_review = True
                reasons.append("신호 상태 또는 정지 가능 조건을 확인해야 함")
            elif state != "green":
                has_review = True
                reasons.append("지원하지 않는 신호 상태라 검토가 필요함")

        elif hazard_type == "pedestrian":
            state = hazard.get("state")
            crossing = hazard.get("crossing")
            if state == "present" and crossing is True:
                has_block = True
                reasons.append("보행자가 횡단 중인 구간이 있어 경로 차단")
            elif state == "unknown" or (state == "present" and crossing is not False):
                has_review = True
                reasons.append("보행자 존재/진행 상태를 확인해야 함")
            elif state not in {"present", "absent"}:
                has_review = True
                reasons.append("지원하지 않는 보행자 상태라 검토가 필요함")

        elif hazard_type == "lane_change":
            available = hazard.get("available")
            if available is False:
                has_block = True
                reasons.append("필수 차선 변경이 불가능해 경로 차단")
            elif available is not True:
                has_review = True
                reasons.append("차선 변경 가능 여부가 확인되지 않아 검토가 필요함")
            elif "adjacent_vehicles" not in hazard:
                has_review = True
                reasons.append("인접 차선 차량 정보가 없어 차선 변경 검토 필요")
            elif hazard["adjacent_vehicles"]:
                has_block = True
                reasons.append("인접 차선에 차량이 있어 차선 변경 경로 차단")

        elif hazard_type == "vehicle":
            has_review = True
            reasons.append(
                "웹캠에서 차량을 감지했지만 주행 경로와의 충돌 관계를 확인할 수 없음"
            )

        elif hazard_type == "sensor_coverage":
            has_review = True
            reasons.append(
                "단일 웹캠 시야로 경로 전체의 위험 부재를 확인할 수 없음"
            )

        else:
            has_review = True
            reasons.append("알 수 없는 위험 항목이 있어 검토가 필요함")

    if has_block:
        decision = "block"
    elif has_review:
        decision = "review"
    else:
        decision = "allow"
        reasons.append("이 경로에 연결된 차단 또는 검토 위험이 없음")

    return {"route_id": route_id, "safety_decision": decision, "reasons": reasons}


def check_scenario(scenario: dict[str, Any]) -> dict[str, Any]:
    """모든 경로를 개별 판정한 뒤 시나리오 전체 상태를 요약한다.

    안전한 후보가 하나라도 있으면 전체 상태는 allow다. 안전 후보는 없지만
    검토 후보가 남아 있으면 review, 모든 후보가 차단되면 block이다.
    """
    routes = scenario.get("route_data", {}).get("routes", [])
    route_results = [check_route(scenario, route) for route in routes]

    if not route_results:
        decision = "block"
        reasons = ["검사할 경로 후보가 없음"]
    elif any(result["safety_decision"] == "allow" for result in route_results):
        decision = "allow"
        reasons = ["안전 검사를 통과한 경로 후보가 있음"]
    elif any(result["safety_decision"] == "review" for result in route_results):
        decision = "review"
        reasons = ["승인 가능한 경로가 없고 추가 확인이 필요한 후보가 있음"]
    else:
        decision = "block"
        reasons = ["모든 경로 후보가 안전 규칙에 의해 차단됨"]

    return {
        "scenario_id": scenario.get("scenario_id"),
        "safety_decision": decision,
        "route_results": {result["route_id"]: result for result in route_results},
        "reasons": reasons,
    }


def compare_expected(scenarios: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """시나리오 전체 및 경로별 실제 판정을 기대값과 대조한다."""
    comparisons = []
    for scenario in scenarios:
        actual = check_scenario(scenario)
        expected = scenario["expected"]
        expected_routes = expected.get("route_decisions", {})
        actual_routes = {
            route_id: result["safety_decision"]
            for route_id, result in actual["route_results"].items()
        }
        route_matches = expected_routes == actual_routes
        scenario_matches = expected["safety_decision"] == actual["safety_decision"]
        expected_route_id = expected.get("expected_route_id")
        route_id_is_valid = (
            expected_route_id is None
            or expected_route_id in actual["route_results"]
            and actual["route_results"][expected_route_id]["safety_decision"] == "allow"
        )

        comparisons.append(
            {
                "scenario_id": scenario["scenario_id"],
                "expected": expected["safety_decision"],
                "actual": actual["safety_decision"],
                "expected_route_decisions": expected_routes,
                "actual_route_decisions": actual_routes,
                "route_decisions_match": route_matches,
                "expected_route_id": expected_route_id,
                "expected_route_id_is_approved": route_id_is_valid,
                "passed": scenario_matches and route_matches and route_id_is_valid,
                "reasons": actual["reasons"],
            }
        )
    return comparisons
