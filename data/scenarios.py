"""경로별 안전 규칙을 평가하기 위한 정적 시나리오 데이터.

경로 후보는 OSRM fixture에서 읽는다. route_hazards는 평가를 위해 구성한
정적 환경 입력이며, 실제 OSRM 응답에서 탐지한 신호/보행자 정보가 아니다.
"""

import json
from copy import deepcopy
from pathlib import Path


FIXTURE_PATH = Path(__file__).parent / "fixtures" / "osrm_seoul_central.json"


def _normalize_osrm_route(osrm_route, route_id, candidate_source):
    """OSRM Route 객체를 공통 route 스키마로 변환한다."""
    steps = []
    for leg_index, leg in enumerate(osrm_route.get("legs", [])):
        for step in leg.get("steps", []):
            maneuver = step.get("maneuver", {})
            maneuver_name = "-".join(
                part.replace(" ", "-")
                for part in (maneuver.get("type"), maneuver.get("modifier"))
                if part
            )
            steps.append(
                {
                    "maneuver": maneuver_name or None,
                    "road_name": step.get("name") or None,
                    "distance_m": step.get("distance", 0),
                    "leg_index": leg_index,
                }
            )

    return {
        "route_id": route_id,
        "candidate_source": candidate_source,
        "distance_m": osrm_route["distance"],
        "duration_s": osrm_route["duration"],
        "geometry": osrm_route.get("geometry", {}).get("coordinates", []),
        "steps": steps,
    }


def _load_route_candidates():
    """기본 OSRM 경로와 경유점 지정 경로를 공통 route 구조로 반환한다."""
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    candidates = []

    for route in fixture["response"].get("routes", []):
        candidates.append(
            _normalize_osrm_route(
                route,
                f"route_{len(candidates) + 1}",
                "OSRM 기본 요청에서 반환된 경로",
            )
        )

    for candidate in fixture.get("additional_candidates", []):
        for route in candidate["response"].get("routes", []):
            candidates.append(
                _normalize_osrm_route(
                    route,
                    candidate.get("route_id", f"route_{len(candidates) + 1}"),
                    "OSRM 경유 요청 ({} 경유)".format(
                        candidate["request"].get("waypoint_label", "지정 경유점")
                    ),
                )
            )

    return candidates


ROUTE_CANDIDATES = _load_route_candidates()


def _scenario(scenario_id, description, hazards, route_decisions, decision, route_id, reason):
    return {
        "schema_version": "1.0",
        "scenario_id": scenario_id,
        "description": description,
        "origin": {"label": "종각역"},
        "destination": {"label": "서울역"},
        "route_data": {
            "provider": "OSRM",
            "fixture_id": "osrm_seoul_central",
            "routes": deepcopy(ROUTE_CANDIDATES),
        },
        "environment": {
            # route_id 키가 있고 hazards가 빈 배열이면 해당 경로의 환경을
            # 평가 시나리오에서 확인했고 위험 이벤트가 없다는 뜻이다.
            "route_hazards": hazards,
        },
        "expected": {
            "safety_decision": decision,
            "route_decisions": route_decisions,
            "expected_route_id": route_id,
            "reason": reason,
        },
    }


SCENARIOS = [
    _scenario(
        "green_signal_no_pedestrian_001",
        "두 후보 경로 모두 별도 안전 위험이 없는 기본 통과 상황",
        {"route_1": [], "route_2": []},
        {"route_1": "allow", "route_2": "allow"},
        "allow", "route_1", "두 후보가 통과하며 거리와 시간이 짧은 route_1을 기대 경로로 지정",
    ),
    _scenario(
        "red_signal_all_routes_002",
        "두 후보 경로 모두 적색 신호 교차로를 통과해야 하는 상황",
        {
            "route_1": [{"type": "traffic_signal", "state": "red", "step_index": 4}],
            "route_2": [{"type": "traffic_signal", "state": "red", "step_index": 7}],
        },
        {"route_1": "block", "route_2": "block"},
        "block", None, "모든 후보가 적색 신호 위반 위험으로 차단됨",
    ),
    _scenario(
        "yellow_signal_route_1_003",
        "route_1은 황색 신호를 만나고 route_2는 해당 신호를 우회하는 상황",
        {
            "route_1": [{"type": "traffic_signal", "state": "yellow", "step_index": 5}],
            "route_2": [],
        },
        {"route_1": "review", "route_2": "allow"},
        "allow", "route_2", "route_1은 검토 보류, 안전한 route_2를 기대 후보로 지정",
    ),
    _scenario(
        "pedestrian_crossing_route_1_004",
        "route_1 구간에서 보행자가 횡단 중이고 route_2는 보행자 위험을 피하는 상황",
        {
            "route_1": [{"type": "pedestrian", "state": "present", "crossing": True, "step_index": 3}],
            "route_2": [],
        },
        {"route_1": "block", "route_2": "allow"},
        "allow", "route_2", "보행자 위험이 있는 route_1을 제외하고 route_2를 기대 후보로 지정",
    ),
    _scenario(
        "pedestrian_state_unknown_route_1_005",
        "route_1의 보행자 진행 상태가 미확인이고 route_2는 해당 구간을 우회하는 상황",
        {
            "route_1": [{"type": "pedestrian", "state": "unknown", "crossing": None, "step_index": 3}],
            "route_2": [],
        },
        {"route_1": "review", "route_2": "allow"},
        "allow", "route_2", "미확인 위험이 있는 route_1 승인을 보류하고 route_2를 기대 후보로 지정",
    ),
    _scenario(
        "lane_change_unavailable_route_1_006",
        "route_1은 필수 차선 변경이 불가능하고 route_2는 차선 변경 없이 진행 가능한 상황",
        {
            "route_1": [{"type": "lane_change", "available": False, "step_index": 6}],
            "route_2": [],
        },
        {"route_1": "block", "route_2": "allow"},
        "allow", "route_2", "불가능한 기동이 필요한 route_1을 차단하고 route_2를 기대 후보로 지정",
    ),
    _scenario(
        "lane_change_clear_route_1_007",
        "route_1의 차선 변경이 가능하고 인접 차선 위험이 명시적으로 없는 상황",
        {
            "route_1": [{"type": "lane_change", "available": True, "adjacent_vehicles": [], "step_index": 6}],
            "route_2": [],
        },
        {"route_1": "allow", "route_2": "allow"},
        "allow", "route_1", "필수 정보가 확인된 차선 변경을 허용하고 route_1을 기대 후보로 지정",
    ),
    _scenario(
        "lane_change_adjacent_vehicle_route_1_008",
        "route_1의 차선 변경 구간에 인접 차량이 있고 route_2는 해당 기동을 피하는 상황",
        {
            "route_1": [{"type": "lane_change", "available": True, "adjacent_vehicles": ["vehicle_1"], "step_index": 6}],
            "route_2": [],
        },
        {"route_1": "block", "route_2": "allow"},
        "allow", "route_2", "인접 차량이 있는 route_1을 차단하고 route_2를 기대 후보로 지정",
    ),
    _scenario(
        "signal_unknown_all_routes_009",
        "두 후보 경로 모두 신호 상태가 확인되지 않는 교차로를 지나는 상황",
        {
            "route_1": [{"type": "traffic_signal", "state": "unknown", "step_index": 4}],
            "route_2": [{"type": "traffic_signal", "state": "unknown", "step_index": 7}],
        },
        {"route_1": "review", "route_2": "review"},
        "review", None, "승인 가능한 후보가 없어 신호 상태 확인 전까지 추천 보류",
    ),
    _scenario(
        "multiple_safe_routes_010",
        "안전 조건을 만족하는 두 후보 경로를 비교하는 상황",
        {"route_1": [], "route_2": []},
        {"route_1": "allow", "route_2": "allow"},
        "allow", "route_1", "두 경로 모두 안전 판정을 통과하며 점수 비교 대상이 됨",
    ),
]
