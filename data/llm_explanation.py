"""LLM 설명의 입력 계약, 작성 지침, 후처리 검증."""

import json
import os
from pathlib import Path
from typing import Any


EXPLANATION_SCHEMA_PATH = Path(__file__).parent / "llm_explanation.schema.json"
EXPLANATION_SCHEMA = json.loads(EXPLANATION_SCHEMA_PATH.read_text(encoding="utf-8"))


SYSTEM_INSTRUCTIONS = """당신은 안전 규칙 모듈과 경로 계획 함수의 결과를 한국어로 설명한다.

규칙:
1. 입력의 plan을 권위 있는 결과로 취급한다. 안전 판정, 추천 경로 ID, 거리, 시간,
   순위를 변경하거나 다시 계산하지 않는다.
2. 입력에 없는 도로, 교통량, 신호, 보행자, 차량, 위험, 도착 시간 정보를 만들지 않는다.
3. route_comparisons에는 입력에 있는 각 route_id를 한 번씩만 포함한다.
4. segments는 추천 경로가 있을 때에만 그 경로의 제공된 steps를 설명한다.
   step_index는 입력 순서를 그대로 쓰고, 입력에 없는 기동이나 행동을 추가하지 않는다.
   단계에 maneuver 정보가 없으면 회전 방향이나 차선 지시를 추측하지 않는다.
5. 추천 경로가 없으면 selection_explanation에서 block 또는 review 상태와 그 이유를
   설명하고 segments는 빈 배열로 둔다. block과 review를 안전 승인처럼 표현하지 않는다.
6. 위험과 미확인 정보는 입력의 경로별 안전 사유에서만 추려 risks와 unknowns에 넣는다.
   정적 시나리오 정보는 실제 센서 감지 결과인 것처럼 말하지 않는다.
7. evidence_refs는 입력에서 직접 확인할 수 있는 필드 경로를 사용한다.
8. 설명은 짧고 구체적으로 작성한다. 저수준 차량 조작 명령은 만들지 않는다.

JSON Schema에 맞는 객체만 반환한다."""


def build_explanation_input(plan: dict[str, Any], scenario: dict[str, Any]) -> dict[str, Any]:
    """계획 결과와 경로별 환경 입력을 모델에 넘길 형식으로 묶는다."""
    return {
        "plan": plan,
        "route_hazards": scenario.get("environment", {}).get("route_hazards", {}),
        "input_data_kind": "static_evaluation_scenario",
    }


def validate_explanation(explanation: dict[str, Any], plan: dict[str, Any]) -> None:
    """LLM 응답의 경로/단계 참조가 계획 입력 안에 있는지 확인한다.

    Responses API Structured Outputs가 JSON 형태를 보장하더라도, 이 검사는
    모델이 존재하지 않는 경로 ID나 단계 번호를 참조하지 않았는지 별도로 확인한다.
    """
    required = set(EXPLANATION_SCHEMA["required"])
    if set(explanation) != required:
        raise ValueError("설명 응답의 필드가 JSON Schema와 일치하지 않습니다.")

    routes = {route["route_id"]: route for route in plan["route_assessments"]}
    comparisons = explanation["route_comparisons"]
    comparison_ids = [item["route_id"] for item in comparisons]
    if len(comparison_ids) != len(set(comparison_ids)) or set(comparison_ids) != set(routes):
        raise ValueError("route_comparisons는 모든 후보 경로 ID를 중복 없이 포함해야 합니다.")

    selected = plan["recommendation"]
    selected_id = selected["route_id"] if selected else None
    for segment in explanation["segments"]:
        route_id = segment["route_id"]
        if route_id != selected_id or route_id not in routes:
            raise ValueError("segments는 추천된 경로만 참조해야 합니다.")
        if segment["step_index"] >= len(routes[route_id]["steps"]):
            raise ValueError("segments가 존재하지 않는 경로 단계를 참조합니다.")

    if selected_id is None and explanation["segments"]:
        raise ValueError("추천 경로가 없을 때 segments는 비어 있어야 합니다.")

    for collection_name in ("risks", "unknowns"):
        for item in explanation[collection_name]:
            if item["route_id"] not in routes:
                raise ValueError(f"{collection_name}가 존재하지 않는 경로를 참조합니다.")


def explain_plan_with_openai(
    plan: dict[str, Any], scenario: dict[str, Any], model: str | None = None
) -> dict[str, Any]:
    """Responses API에 계획 사실을 전달하고 Structured Output 설명을 반환한다."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        load_dotenv = None

    project_root = Path(__file__).resolve().parent.parent
    if load_dotenv is not None:
        load_dotenv(project_root / ".env")

    from openai import OpenAI

    client = OpenAI(timeout=30, max_retries=2)
    response = client.responses.create(
        model=model or os.getenv("OPENAI_MODEL", "gpt-6.1-terra"),
        instructions=SYSTEM_INSTRUCTIONS,
        input=json.dumps(
            build_explanation_input(plan, scenario),
            ensure_ascii=False,
        ),
        text={
            "format": {
                "type": "json_schema",
                "name": "driving_plan_explanation",
                "strict": True,
                "schema": EXPLANATION_SCHEMA,
            }
        },
    )

    if getattr(response, "status", None) != "completed":
        raise RuntimeError(
            "OpenAI 응답이 완료되지 않았습니다. status={!r}".format(
                getattr(response, "status", None)
            )
        )

    output_text = getattr(response, "output_text", "")
    if not output_text:
        raise RuntimeError("OpenAI 응답에 설명 텍스트가 없습니다.")

    try:
        explanation = json.loads(output_text)
    except json.JSONDecodeError as exc:
        raise RuntimeError("OpenAI 응답을 JSON으로 읽을 수 없습니다.") from exc

    validate_explanation(explanation, plan)
    return explanation
