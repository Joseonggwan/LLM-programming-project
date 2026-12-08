"""Render the project's UML-style sequence architecture as SVG and PNG."""

from __future__ import annotations

import html
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results"
SVG_PATH = OUT / "system-sequence-architecture.svg"
PNG_PATH = OUT / "system-sequence-architecture.png"

WIDTH, HEIGHT = 2300, 2050
NAVY = "#16354D"
INK = "#21384A"
MUTED = "#63798A"
LINE = "#AFBFCA"
ORANGE = "#E98525"
ORANGE_PALE = "#FFF2E2"
TEAL = "#148F82"
TEAL_PALE = "#E7F5F2"
PURPLE = "#7655A6"
PURPLE_PALE = "#F2ECFA"
PANEL = "#F8FAFC"
WHITE = "#FFFFFF"

PARTICIPANTS = [
    (130, ["사용자"]),
    (355, ["Streamlit", "시연 UI"]),
    (580, ["Nominatim", "장소 좌표 검색"]),
    (805, ["OSRM Fixture", "저장 경로 후보"]),
    (1030, ["서울 OSM", "방향 그래프"]),
    (1255, ["A* 탐색", "경로 엔진"]),
    (1480, ["YOLO", "선택형 감지"]),
    (1705, ["안전 규칙", "allow / block / review"]),
    (1930, ["Planner", "선택·결과 통합"]),
    (2155, ["OpenAI Responses", "선택형 설명"]),
]
X = {label: x for x, labels in PARTICIPANTS for label in labels}

parts: list[str] = []


def add(body: str) -> None:
    parts.append(body)


def text(x: float, y: float, value: str, *, size: int = 20, fill: str = INK,
         weight: int = 400, anchor: str = "middle", cls: str = "") -> None:
    safe = html.escape(value)
    add(
        f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
        f'font-weight="{weight}" fill="{fill}" class="{cls}">{safe}</text>'
    )


def rect(x: float, y: float, w: float, h: float, *, fill: str = WHITE,
         stroke: str = LINE, radius: int = 12, sw: int = 2,
         dash: str = "") -> None:
    dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
    add(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" '
        f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{dash_attr}/>'
    )


def line(x1: float, y1: float, x2: float, y2: float, *, stroke: str = LINE,
         sw: float = 2, dash: str = "", marker: str = "") -> None:
    dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
    marker_attr = f' marker-end="url(#{marker})"' if marker else ""
    add(
        f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
        f'stroke="{stroke}" stroke-width="{sw}"{dash_attr}{marker_attr}/>'
    )


def message(y: float, source: str, target: str, label: str, *, kind: str = "call",
            number: str = "", color: str | None = None, label_size: int = 18) -> None:
    sx, tx = X[source], X[target]
    forward = tx >= sx
    start = sx + (15 if forward else -15)
    end = tx - (15 if forward else -15)
    chosen = color or (ORANGE if kind == "call" else TEAL)
    dashed = "7 6" if kind == "return" else ""
    line(start, y, end, y, stroke=chosen, sw=2.5, dash=dashed, marker="arrow")
    if number:
        cx = min(start, end) + 20
        add(f'<circle cx="{cx}" cy="{y}" r="13" fill="{chosen}"/>')
        text(cx, y + 5, number, size=13, fill=WHITE, weight=700)
    midpoint = (start + end) / 2
    box_w = min(max(170, len(label) * label_size * 0.94), abs(end - start) - 22)
    box_w = max(110, box_w)
    # Message labels sit on a small opaque backing so lifelines remain legible.
    rect(midpoint - box_w / 2, y - 29, box_w, 25, fill=WHITE,
         stroke=WHITE, radius=2, sw=0)
    text(midpoint, y - 10, label, size=label_size, fill=chosen, weight=600)


def frame(y: int, h: int, title: str, *, label: str = "alt",
          accent: str = ORANGE, fill: str = "none") -> None:
    rect(55, y, WIDTH - 110, h, fill=fill, stroke=NAVY, radius=8, sw=2)
    rect(55, y, 110, 38, fill=accent, stroke=NAVY, radius=5, sw=2)
    text(110, y + 26, label, size=18, fill=WHITE, weight=700)
    text(180, y + 26, title, size=19, fill=NAVY, weight=700, anchor="start")


add(
    f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
    f'viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-labelledby="title desc">'
    '<title id="title">AI 기반 경로 계획 및 설명 Agent 시퀀스 아키텍처</title>'
    '<desc id="desc">서울 OSM 실경로 조회와 정적 평가 시나리오의 분기, 안전 규칙 판정, '
    '선택형 YOLO 입력 및 선택형 OpenAI 설명 호출의 흐름을 보여주는 UML 시퀀스 다이어그램.</desc>'
    '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" '
    'markerWidth="8" markerHeight="8" orient="auto-start-reverse">'
    '<path d="M 0 0 L 10 5 L 0 10 z" fill="context-stroke"/></marker>'
    '<style>text{font-family:"Noto Sans CJK KR","Apple SD Gothic Neo",sans-serif}</style>'
    '</defs>'
)
rect(0, 0, WIDTH, HEIGHT, fill="#F1F5F8", stroke="#F1F5F8", radius=0, sw=0)

# Title band
rect(55, 38, WIDTH - 110, 126, fill=NAVY, stroke=NAVY, radius=22, sw=1)
text(95, 83, "SYSTEM SEQUENCE · AI ROUTE PLANNING AGENT", size=19,
     fill="#8CE0D1", weight=700, anchor="start")
text(95, 130, "AI 기반 경로 계획 및 설명 Agent", size=37,
     fill=WHITE, weight=700, anchor="start")
text(WIDTH - 95, 98, "경로 계산 → 안전 판정 → 근거 설명", size=20,
     fill="#D3E1E9", weight=500, anchor="end")

# Participant heads
for idx, (x, labels) in enumerate(PARTICIPANTS):
    is_user = idx == 0
    is_external = idx in {2, 3, 9}
    fill = PURPLE_PALE if idx == 9 else (TEAL_PALE if idx in {1, 4, 5, 7, 8} else WHITE)
    stroke = PURPLE if idx == 9 else (TEAL if idx in {1, 4, 5, 7, 8} else NAVY)
    rect(x - 96, 186, 192, 76, fill=fill, stroke=stroke, radius=16, sw=2)
    if is_user:
        add(f'<circle cx="{x}" cy="203" r="7" fill="{ORANGE}"/>')
        line(x, 211, x, 227, stroke=NAVY, sw=2)
        line(x - 10, 217, x + 10, 217, stroke=NAVY, sw=2)
        line(x, 227, x - 9, 239, stroke=NAVY, sw=2)
        line(x, 227, x + 9, 239, stroke=NAVY, sw=2)
        text(x + 23, 224, labels[0], size=18, fill=NAVY, weight=700, anchor="start")
    else:
        text(x, 215, labels[0], size=18, fill=PURPLE if idx == 9 else NAVY,
             weight=700)
        text(x, 243, labels[1], size=15, fill=MUTED, weight=500)
    line(x, 262, x, 1910, stroke="#9AAEBB", sw=2, dash="6 8")
    if is_external:
        text(x, 178, "외부", size=12, fill=MUTED, weight=600)

# Main alternate flows
frame(292, 1150, "사용자가 선택한 경로 입력 방식", label="alt", accent=ORANGE)
text(84, 366, "[A] 장소 기반 서울 OSM 경로 탐색", size=18,
     fill=TEAL, weight=700, anchor="start")

place_rows = [
    (400, "사용자", "Streamlit", "출발·도착 장소명과 최적화 목적"),
    (447, "Streamlit", "Nominatim", "장소 검색 버튼을 누를 때 좌표 조회"),
    (494, "Nominatim", "Streamlit", "검색된 좌표 후보", "return"),
    (541, "사용자", "Streamlit", "좌표 후보 확인·선택"),
    (588, "Streamlit", "A* 탐색", "좌표와 거리/시간 목적 전달"),
    (635, "A* 탐색", "서울 OSM", "차량 방향 간선·비용 조회"),
    (682, "서울 OSM", "A* 탐색", "정적 도로 그래프 반환", "return"),
    (729, "A* 탐색", "Streamlit", "경로·거리·추정시간·스냅 거리", "return"),
    (776, "Streamlit", "안전 규칙", "센서 위험 입력 검사 (미연결)"),
    (823, "안전 규칙", "Planner", "review · 추천 보류", "return"),
    (870, "Planner", "Streamlit", "화면용 경로와 판정 통합", "return"),
    (917, "Streamlit", "사용자", "경로 지도·수치·검토 안내", "return"),
]
for i, row in enumerate(place_rows, start=1):
    y, src, dst, label, *rest = row
    message(y, src, dst, label, kind=rest[0] if rest else "call", number=str(i))

line(72, 951, WIDTH - 72, 951, stroke="#C9D5DD", sw=1.5, dash="5 6")
rect(55, 934, 95, 34, fill=ORANGE, stroke=NAVY, radius=5, sw=1)
text(102, 957, "else", size=16, fill=WHITE, weight=700)
text(170, 987, "[B] 정적 평가 시나리오 (저장된 OSRM fixture)", size=18,
     fill=TEAL, weight=700, anchor="start")
static_rows = [
    (1020, "사용자", "Streamlit", "시나리오 선택·분석 요청"),
    (1067, "Streamlit", "OSRM Fixture", "저장된 후보 경로 불러오기"),
    (1114, "OSRM Fixture", "Streamlit", "경로·거리·시간·기동 정보", "return"),
    (1161, "Streamlit", "안전 규칙", "경로별 신호·보행자·차선 위험"),
    (1208, "안전 규칙", "Planner", "경로별 allow / block / review", "return"),
    (1255, "Planner", "A* 탐색", "allow 경로 geometry만 전달"),
    (1302, "A* 탐색", "Planner", "허용 후보 탐색·예상시간 순위", "return"),
    (1349, "Planner", "Streamlit", "가장 빠른 허용 경로 또는 보류", "return"),
    (1396, "Streamlit", "사용자", "후보 비교·선택 근거 표시", "return"),
]
for i, row in enumerate(static_rows, start=1):
    y, src, dst, label, *rest = row
    message(y, src, dst, label, kind=rest[0] if rest else "call", number=str(i))

# Optional webcam pathway, kept separate from the main route calculation.
frame(1465, 230, "웹캠 객체 탐지 실험 · 경로 정합 전에는 승인 근거로 사용하지 않음",
      label="opt", accent=TEAL)
webcam_rows = [
    (1520, "사용자", "Streamlit", "웹캠 모드와 카메라 시작"),
    (1561, "Streamlit", "YOLO", "프레임을 앱 서버에서 로컬 처리"),
    (1602, "YOLO", "Streamlit", "객체 종류·신뢰도 반환", "return"),
    (1643, "Streamlit", "안전 규칙", "위험 관측을 review 사유에 추가"),
    (1684, "안전 규칙", "Planner", "위치 미정합 → 검토 유지", "return"),
]
for i, row in enumerate(webcam_rows, start=1):
    y, src, dst, label, *rest = row
    message(y, src, dst, label, kind=rest[0] if rest else "call",
            number=str(i), color=TEAL if not rest else None, label_size=16)

# Optional explanation call after a deterministic plan has been produced.
frame(1710, 200, "계획을 바꾸지 않고 입력 근거를 한국어로 설명", label="opt",
      accent=PURPLE)
llm_rows = [
    (1762, "사용자", "Streamlit", "설명 생성 요청"),
    (1806, "Streamlit", "OpenAI Responses", "확정 계획·근거와 JSON Schema"),
    (1850, "OpenAI Responses", "Streamlit", "요약·비교·구간 설명 반환", "return"),
    (1894, "Streamlit", "사용자", "설명 표시 (경로 결정은 불변)", "return"),
]
for i, row in enumerate(llm_rows, start=1):
    y, src, dst, label, *rest = row
    message(y, src, dst, label, kind=rest[0] if rest else "call",
            number=str(i), color=PURPLE, label_size=16)

# Footer and legend
line(65, 1933, WIDTH - 65, 1933, stroke="#CBD6DE", sw=1.5)
line(105, 1973, 190, 1973, stroke=ORANGE, sw=2.5, marker="arrow")
text(205, 1980, "호출", size=15, fill=INK, anchor="start")
line(330, 1973, 415, 1973, stroke=TEAL, sw=2.5, dash="7 6", marker="arrow")
text(430, 1980, "응답", size=15, fill=INK, anchor="start")
rect(560, 1957, 75, 30, fill=ORANGE, stroke=NAVY, radius=5, sw=1)
text(598, 1978, "opt", size=14, fill=WHITE, weight=700)
text(650, 1980, "선택 실행 구간", size=15, fill=INK, anchor="start")
text(2250, 1980, "센서 미연결 시 안전 판정은 review · 실시간 교통 미반영",
     size=15, fill=MUTED, anchor="end")

add("</svg>")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    svg = "\n".join(parts)
    SVG_PATH.write_text(svg, encoding="utf-8")
    subprocess.run(
        ["rsvg-convert", "-w", "2300", "-h", "2050", "-o", str(PNG_PATH), str(SVG_PATH)],
        check=True,
    )
    print(f"Wrote {SVG_PATH.relative_to(ROOT)} and {PNG_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
