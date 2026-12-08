"""정적 시나리오 평가 및 로컬 OSM A* 경로 조회 Streamlit 데모."""

import copy
import json
import os
import threading
from typing import Any

import streamlit as st
import streamlit.components.v1 as components

from data.astar_routing import search_osm_graph_a_star
from data.live_routing import GEOCODER_BASE_URL, RouteLookupError, geocode_place
from data.llm_explanation import explain_plan_with_openai
from data.planner import plan_scenario
from data.scenarios import SCENARIOS
from data.sensor_vision import add_webcam_observations, build_webcam_callback
from data.video_inference import analyze_video


st.set_page_config(
    page_title="AI 경로 계획 Agent",
    page_icon="🚗",
    layout="wide",
)

st.markdown(
    """
    <style>
    :root {
      --navy: #102638; --navy-soft: #18394c; --teal: #0e9b83;
      --teal-dark: #087968; --ink: #173247; --muted: #647b8d;
      --line: #dce6ed; --canvas: #f3f7fa;
    }
    .stApp { background: var(--canvas); color: var(--ink); }
    [data-testid="stHeader"] { background: transparent; }
    [data-testid="stMainBlockContainer"] { padding-top: 1.6rem; padding-bottom: 3rem; }
    [data-testid="stSidebar"] { background: var(--navy); }
    [data-testid="stSidebar"] * { color: #edf5f8; }
    [data-testid="stSidebar"] [data-testid="stCaptionContainer"] { color: #b8cbd5; }
    [data-testid="stSidebar"] input { color: #142b3b; }
    [data-testid="stSidebar"] [data-baseweb="select"] > div,
    [data-testid="stSidebar"] [data-testid="stTextInput"] input {
      border-radius: 10px; border-color: #496274; background: #f7fafc;
    }
    [data-testid="stSidebar"] [data-testid="stForm"] {
      border: 1px solid #355064; border-radius: 14px; padding: 1rem; background: #183346;
    }
    [data-testid="stSidebar"] [data-testid="stExpander"] {
      border: 1px solid #355064; border-radius: 12px; background: #153044;
    }
    .stButton > button, [data-testid="stFormSubmitButton"] > button {
      border-radius: 10px; border: 1px solid var(--teal); font-weight: 700;
      transition: transform .15s ease, box-shadow .15s ease;
    }
    .stButton > button[kind="primary"], [data-testid="stFormSubmitButton"] > button[kind="primary"] {
      background: var(--teal); color: white;
    }
    .stButton > button:hover, [data-testid="stFormSubmitButton"] > button:hover {
      border-color: var(--teal-dark); color: white; background: var(--teal-dark);
      transform: translateY(-1px); box-shadow: 0 5px 14px #0e9b8333;
    }
    [data-testid="stMetric"] {
      background: white; border: 1px solid var(--line); border-radius: 15px;
      padding: 1rem 1.1rem; box-shadow: 0 5px 18px #18394c0a;
    }
    [data-testid="stMetricLabel"] { color: var(--muted); }
    [data-testid="stMetricValue"] { color: var(--navy); }
    [data-testid="stAlert"] { border-radius: 13px; }
    [data-testid="stExpander"] { border: 1px solid var(--line); border-radius: 13px; background: white; }
    [data-testid="stDataFrame"] { border: 1px solid var(--line); border-radius: 12px; overflow: hidden; }
    .route-hero {
      position: relative; overflow: hidden; margin: 0 0 1.1rem; padding: 1.55rem 1.8rem;
      border-radius: 20px; color: #f4fbfd;
      background: linear-gradient(115deg, #102638 0%, #174254 62%, #087968 130%);
      box-shadow: 0 12px 30px #10263820;
    }
    .route-hero:after {
      content: ""; position: absolute; width: 270px; height: 270px; right: -85px; top: -145px;
      border: 1px solid #ffffff24; border-radius: 50%;
      box-shadow: 0 0 0 25px #ffffff0d, 0 0 0 52px #ffffff08;
    }
    .route-hero .eyebrow { color: #72d6c4; font-size: .72rem; font-weight: 800; letter-spacing: .14em; }
    .route-hero .title { margin-top: .45rem; font-size: 1.8rem; line-height: 1.2; font-weight: 800; }
    .route-hero .subtitle { margin-top: .5rem; color: #c6d9e1; font-size: .95rem; }
    .section-kicker { margin: .3rem 0 .45rem; color: var(--teal-dark); font-size: .76rem; font-weight: 800; letter-spacing: .1em; }
    @media (max-width: 700px) {
      .route-hero { padding: 1.25rem; }
      .route-hero .title { font-size: 1.45rem; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def _format_time(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    minutes, remaining_seconds = divmod(round(seconds), 60)
    return f"{minutes}분 {remaining_seconds}초"


def _render_route_animation(route: dict[str, Any]) -> None:
    """Render an interactive, simulated drive along a route geometry."""
    coordinates = route.get("geometry") or []
    if len(coordinates) < 2:
        st.info("이 경로에는 지도 애니메이션을 만들 좌표가 없습니다.")
        return

    st.subheader("경로 미리보기")
    st.caption(
        f"{route['route_id']} · {route['distance_m'] / 1000:.2f} km · "
        f"예상 주행 시간 {_format_time(route['duration_s'])}"
    )
    candidate_source = route.get("candidate_source", "")
    source_label = (
        "로컬 OSM 경로"
        if "OSM" in candidate_source or "OpenStreetMap" in candidate_source
        else "저장된 경로"
    )
    st.warning(
        f"{source_label}를 따라가는 시연용 애니메이션입니다. 실제 주행 영상이나 GPS 추적, "
        "실시간 음성 내비게이션이 아닙니다. 움직임을 재생해도 안전 판정은 바뀌지 않습니다."
    )

    route_json = json.dumps(
        {
            "coordinates": coordinates,
            "distance_m": route["distance_m"],
            "duration_s": route["duration_s"],
            "steps": route.get("steps", []),
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).replace("</", "<\\/")
    html = f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin:0; font-family: -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif; background:#f3f7fa; color:#173247; }}
  .wrap {{ border:1px solid #dce6ed; border-radius:16px; overflow:hidden; background:#fff; box-shadow:0 8px 24px #18394c12; }}
  #map {{ height:420px; width:100%; background:#eaf1f5; }}
  .panel {{ padding:14px 16px 16px; }}
  .instruction {{ font-size:18px; font-weight:700; line-height:1.35; min-height:25px; }}
  .meta {{ display:flex; justify-content:space-between; color:#aeb8c6; font-size:13px; margin-top:7px; gap:8px; }}
  input[type=range] {{ width:100%; accent-color:#0e9b83; margin:14px 0 8px; }}
  .controls {{ display:flex; align-items:center; gap:8px; }}
  button,select {{ color:#173247; background:#f4f8fa; border:1px solid #d2dfe7; border-radius:9px; padding:9px 13px; font-size:14px; cursor:pointer; }}
  button.primary {{ color:#fff; background:#0e9b83; border-color:#0e9b83; font-weight:700; }}
  button:hover,select:hover {{ filter:brightness(1.12); }}
  .leaflet-control-attribution {{ font-size:10px !important; }}
  .car-icon {{ font-size:26px; line-height:30px; text-align:center; filter:drop-shadow(0 2px 2px #0005); }}
  @media(max-width:600px) {{ #map {{height:340px}} .instruction{{font-size:16px}} .controls{{flex-wrap:wrap}} }}
</style></head><body>
<div class="wrap">
  <div id="map" aria-label="경로 애니메이션 지도"></div>
  <div class="panel">
    <div id="instruction" class="instruction">경로를 불러오는 중…</div>
    <div class="meta"><span id="distance">0 m 이동</span><span id="eta">시연 영상 · 1×</span></div>
    <input id="scrub" aria-label="경로 진행 위치" type="range" min="0" max="1000" value="0">
    <div class="controls">
      <button id="play" class="primary" type="button">⏸ 일시정지</button>
      <button id="restart" type="button">↺ 처음부터</button>
      <label for="speed" style="color:#aeb8c6;font-size:13px">재생 속도</label>
      <select id="speed" aria-label="재생 속도"><option value="1">1×</option><option value="2">2×</option><option value="4">4×</option></select>
    </div>
  </div>
</div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
const data={route_json};
const points=data.coordinates.map(c=>[c[1],c[0]]);
const map=L.map('map',{{zoomControl:true,scrollWheelZoom:false}}).fitBounds(points,{{padding:[30,30]}});
L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png',{{maxZoom:19,attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'}}).addTo(map);
L.polyline(points,{{color:'#657181',weight:7,opacity:.7}}).addTo(map);
const traveled=L.polyline([] ,{{color:'#ee4c62',weight:7,opacity:.96}}).addTo(map);
const marker=L.marker(points[0],{{icon:L.divIcon({{className:'car-icon',html:'🚗',iconSize:[30,30],iconAnchor:[15,15]}}),zIndexOffset:1000}}).addTo(map);
L.circleMarker(points[0],{{radius:7,color:'#fff',weight:2,fillColor:'#16a875',fillOpacity:1}}).addTo(map).bindTooltip('출발');
L.circleMarker(points[points.length-1],{{radius:7,color:'#fff',weight:2,fillColor:'#d94357',fillOpacity:1}}).addTo(map).bindTooltip('도착');
let lengths=[0]; for(let i=1;i<points.length;i++){{ const a=map.latLngToLayerPoint(points[i-1]),b=map.latLngToLayerPoint(points[i]); lengths.push(lengths[i-1]+a.distanceTo(b)); }}
const total=lengths[lengths.length-1]||1;
const scrub=document.getElementById('scrub'), play=document.getElementById('play'), speed=document.getElementById('speed');
let progress=0,playing=true,last=0;
function distanceAt(p){{return data.distance_m*p}}
function pointAt(p){{const target=total*p;let i=1;while(i<lengths.length-1&&lengths[i]<target)i++;const span=lengths[i]-lengths[i-1]||1,t=Math.max(0,Math.min(1,(target-lengths[i-1])/span));return [points[i-1][0]+(points[i][0]-points[i-1][0])*t,points[i-1][1]+(points[i][1]-points[i-1][1])*t]}}
function maneuverText(m){{const labels={{'depart':'출발합니다','arrive':'목적지에 도착합니다','turn-right':'우회전','turn-left':'좌회전','turn-slight-right':'약간 우회전','turn-slight-left':'약간 좌회전','turn-sharp-right':'급하게 우회전','turn-sharp-left':'급하게 좌회전','continue':'직진','new-name':'계속 직진','roundabout':'회전교차로 진입','exit-roundabout':'회전교차로에서 나갑니다','uturn':'유턴'}};return labels[m]||'경로를 따라 이동합니다'}}
function render(){{const p=pointAt(progress);marker.setLatLng(p);let i=1;while(i<lengths.length&&lengths[i]<total*progress)i++;traveled.setLatLngs(points.slice(0,Math.max(1,i)).concat([p]));const fraction=distanceAt(progress);let accumulated=0,step=data.steps[0]||{{}};for(const s of data.steps){{accumulated+=(Number(s.distance_m)||0);step=s;if(accumulated>=fraction)break}}const remain=Math.max(0,accumulated-fraction);const road=step.road_name?` · ${{step.road_name}} 방면`:'';document.getElementById('instruction').textContent=progress>=.999?'목적지에 도착했습니다':`${{maneuverText(step.maneuver)}}${{road}}`;document.getElementById('distance').textContent=`${{Math.round(fraction).toLocaleString()}} m 이동 · 남은 거리 ${{Math.max(0,Math.round(data.distance_m-fraction)).toLocaleString()}} m`;document.getElementById('eta').textContent=`시연 영상 · ${{speed.value}}×`;scrub.value=Math.round(progress*1000)}}
function frame(t){{if(!last)last=t;const dt=t-last;last=t;if(playing){{progress=Math.min(1,progress+dt/(45000/Number(speed.value)));render();if(progress>=1){{playing=false;play.textContent='▶ 다시 재생'}}}}requestAnimationFrame(frame)}}
play.onclick=()=>{{playing=!playing;last=0;play.textContent=playing?'⏸ 일시정지':'▶ 재생'}};
document.getElementById('restart').onclick=()=>{{progress=0;playing=true;last=0;play.textContent='⏸ 일시정지';render()}};
speed.onchange=()=>render();scrub.oninput=()=>{{progress=Number(scrub.value)/1000;render()}};
render();requestAnimationFrame(frame);
</script></body></html>"""
    components.html(html, height=565, scrolling=False)


def _decision_label(decision: str) -> str:
    return {"allow": "허용", "block": "차단", "review": "검토 필요"}.get(
        decision, decision
    )


def _scenario_label(scenario: dict[str, Any]) -> str:
    return f"{scenario['scenario_id']} · {scenario['description']}"


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_geocode(query: str, geocoder_base_url: str) -> list[dict[str, Any]]:
    return geocode_place(query, base_url=geocoder_base_url)


@st.cache_resource(show_spinner=False)
def _load_vision_model(model_path: str) -> Any:
    from ultralytics import YOLO

    return YOLO(model_path)


@st.fragment(run_every="1s")
def _show_sensor_snapshot(sensor_state: dict[str, Any]) -> None:
    with sensor_state["lock"]:
        snapshot = copy.deepcopy(sensor_state["latest"])
    if snapshot is None:
        st.caption("웹캠을 시작하면 감지 결과가 여기에 표시됩니다.")
        return

    st.caption(f"센서 프레임 시각(UTC): {snapshot['observed_at']}")
    detections = snapshot["detections"]
    if detections:
        st.dataframe(
            [
                {
                    "감지 객체": item["class_name"],
                    "신뢰도": f"{item['confidence']:.0%}",
                    "화면 위치 상자": item["box_normalized"],
                }
                for item in detections
            ],
            hide_index=True,
            width="stretch",
        )
    else:
        st.info("현재 처리 프레임에서 대상 객체를 감지하지 못했습니다. 안전 확인을 뜻하지 않습니다.")


def _render_webcam_risk_panel() -> None:
    st.subheader("웹캠 센서 위험 감지")
    st.caption(
        "웹캠 영상 프레임은 실행 중인 Streamlit 서버에서 로컬 처리하며 저장하지 않습니다. "
        "localhost 실행을 권장합니다. 원격 서버에 배포하면 프레임이 그 서버로 전송됩니다."
    )
    st.warning(
        "YOLO는 사람·자전거·차량·신호등 객체만 탐지합니다. 보행자 횡단 여부와 신호 색은 "
        "확정하지 않습니다. 카메라 위치와 경로 구간도 정렬되지 않아 감지 결과는 검토 사유로만 사용합니다."
    )

    try:
        from streamlit_webrtc import webrtc_streamer
    except ImportError:
        st.info("웹캠 선택 기능은 선택 의존성을 설치한 뒤 사용할 수 있습니다.")
        st.code(".venv/bin/python -m pip install -e '.[vision]'", language="bash")
        return

    model_path = os.getenv("VISION_MODEL_PATH", "yolo11n.pt")
    st.caption(
        f"객체 감지 모델: `{model_path}`. 처음 모델을 준비할 때 Ultralytics의 공개 가중치가 "
        "다운로드될 수 있습니다. 프레임 이미지는 OpenAI API로 보내지 않습니다."
    )
    if not st.session_state.get("webcam_model_ready"):
        if st.button("웹캠 감지 모델 준비", key="prepare_webcam_model"):
            try:
                with st.spinner("객체 감지 모델을 준비하는 중…"):
                    _load_vision_model(model_path)
                st.session_state["webcam_model_ready"] = True
                st.session_state["webcam_model_path"] = model_path
                st.rerun()
            except Exception as exc:
                st.error(f"모델을 준비하지 못했습니다 ({type(exc).__name__}).")
        return

    if st.session_state.get("webcam_model_path") != model_path:
        st.session_state["webcam_model_ready"] = False
        st.warning("모델 경로가 바뀌었습니다. 새 모델을 준비해 주세요.")
        return

    model = _load_vision_model(model_path)
    if "webcam_sensor_state" not in st.session_state:
        st.session_state["webcam_sensor_state"] = {
            "lock": threading.Lock(),
            "latest": None,
        }
    sensor_state = st.session_state["webcam_sensor_state"]
    st.write("카메라 권한은 아래 **START** 버튼을 눌렀을 때 브라우저가 요청합니다.")
    webrtc_streamer(
        key="road-risk-webcam",
        video_frame_callback=build_webcam_callback(model, sensor_state),
        media_stream_constraints={
            "video": {"width": {"ideal": 640}, "height": {"ideal": 480}},
            "audio": False,
        },
    )
    _show_sensor_snapshot(sensor_state)

    if st.button(
        "현재 감지를 경로 판정에 반영",
        type="primary",
        key="apply_webcam_risks",
    ):
        with sensor_state["lock"]:
            snapshot = copy.deepcopy(sensor_state["latest"])
        if snapshot is None:
            st.warning("아직 처리된 웹캠 프레임이 없습니다. 카메라를 시작해 주세요.")
        else:
            scenario = st.session_state.get("active_scenario")
            if scenario is not None and st.session_state.get("active_is_live"):
                sensor_scenario = add_webcam_observations(scenario, snapshot)
                _store_plan(sensor_scenario, is_live=True)
                st.session_state["applied_sensor_snapshot"] = snapshot
                st.rerun()


def _render_recorded_video_panel() -> None:
    st.subheader("Pexels 사전 녹화 주행 영상 · YOLO 객체 탐지")
    st.caption(
        "공개 주행 영상에서 일정 간격으로 프레임을 뽑아 로컬 YOLO로 분석합니다. "
        "이 영상은 지도 경로와 동기화되지 않으며 실시간 교통 정보가 아닙니다."
    )
    video_path = os.path.join("data", "videos", "pexels_city_drive_4483547.mp4")
    if not os.path.isfile(video_path):
        st.warning("영상 파일을 찾을 수 없습니다. 아래 Pexels 원본 페이지에서 내려받아 주세요.")
        st.markdown(
            "[Pexels 주행 영상 다운로드](https://www.pexels.com/video/point-of-view-shot-of-a-car-driving-in-a-city-4483547/)"
        )
        return
    st.markdown(
        "영상 출처: [German Korb · Pexels](https://www.pexels.com/video/point-of-view-shot-of-a-car-driving-in-a-city-4483547/) · "
        "[Pexels 라이선스](https://www.pexels.com/license/)"
    )
    st.video(video_path)
    model_path = os.getenv("VISION_MODEL_PATH", "yolo11n.pt")
    st.caption(f"모델: `{model_path}` · 프레임은 2초 간격으로 최대 12장 분석합니다.")
    if st.button("YOLO 주행 영상 분석", type="primary", key="analyze_recorded_video"):
        try:
            with st.spinner("샘플 프레임을 로컬에서 탐지하는 중…"):
                model = _load_vision_model(model_path)
                preview, detections, metadata = analyze_video(model, video_path)
            st.session_state["recorded_video_result"] = {
                "preview": preview,
                "detections": detections,
                "metadata": metadata,
            }
        except Exception as exc:
            st.error(f"영상 분석에 실패했습니다 ({type(exc).__name__}): {exc}")

    result = st.session_state.get("recorded_video_result")
    if result and "preview" not in result:
        st.session_state.pop("recorded_video_result", None)
        result = None
    if result:
        metadata = result["metadata"]
        st.success(
            f"{metadata['sampled_frames']}개 프레임 분석 완료 · "
            f"원본 {metadata['duration_s']:.1f}초 · {metadata['width']}×{metadata['height']}"
        )
        st.image(
            result["preview"],
            caption="YOLO 탐지 결과 · 접촉 시트의 각 칸은 표시된 영상 시각의 샘플 프레임입니다.",
            width="stretch",
        )
        detections = result["detections"]
        if detections:
            st.dataframe(detections, hide_index=True, width="stretch")
        else:
            st.info("샘플 프레임에서 대상 객체를 찾지 못했습니다. 안전 확인을 뜻하지 않습니다.")
def _make_live_scenario(
    origin: dict[str, Any],
    destination: dict[str, Any],
    routes: list[dict[str, Any]],
    graph_search: dict[str, Any],
    cost_mode: str,
) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "scenario_id": "local_osm_route_lookup",
        "description": "서울 OSM 그래프를 A*로 탐색한 경로",
        "origin": origin,
        "destination": destination,
        "route_data": {
            "provider": "OpenStreetMap local graph",
            "routes": routes,
            "graph_search": graph_search,
            "cost_mode": cost_mode,
        },
        # 실제 위험 감지 데이터가 없으므로 빈 목록으로 안전을 가정하지 않는다.
        # 경로별 위험 입력 자체를 비워 두면 규칙 모듈이 review로 처리한다.
        "environment": {"route_hazards": {}},
    }


def _store_plan(scenario: dict[str, Any], *, is_live: bool) -> None:
    plan = plan_scenario(scenario)
    graph_search = scenario.get("route_data", {}).get("graph_search")
    if graph_search:
        plan["route_search"] = graph_search
    st.session_state["active_plan"] = plan
    st.session_state["active_scenario"] = scenario
    st.session_state["active_is_live"] = is_live
    st.session_state.pop("active_explanation", None)
    st.session_state.pop("explanation_error", None)
    st.session_state.pop("planning_error", None)


st.markdown(
    """
    <div class="route-hero">
      <div class="eyebrow">SMART MOBILITY · ROUTE PLANNING</div>
      <div class="title">AI 경로 계획 Agent</div>
      <div class="subtitle">서울 도로 그래프 탐색 · 안전 규칙 검토 · 근거 중심 설명</div>
    </div>
    """,
    unsafe_allow_html=True,
)

scenario_by_id = {scenario["scenario_id"]: scenario for scenario in SCENARIOS}
scenario_ids = list(scenario_by_id)
default_id = "multiple_safe_routes_010"
default_index = scenario_ids.index(default_id) if default_id in scenario_ids else 0

with st.sidebar:
    st.header("시연 입력")
    input_mode = st.radio(
        "입력 방식",
        ["평가 시나리오", "서울 OSM 경로 탐색"],
        key="input_mode",
    )
    with st.expander("확장 실험 기능 · 발표 시연 범위 외", expanded=False):
        experimental_mode = st.radio(
            "실험 기능",
            ["사용 안 함", "웹캠 객체 감지", "사전 녹화 영상 YOLO 탐지"],
            key="experimental_mode",
        )

    if input_mode == "평가 시나리오":
        selected_id = st.selectbox(
            "평가 시나리오",
            options=scenario_ids,
            index=default_index,
            format_func=lambda scenario_id: _scenario_label(
                scenario_by_id[scenario_id]
            ),
        )
        selected_scenario = scenario_by_id[selected_id]
        st.text_input("출발지", value=selected_scenario["origin"]["label"], disabled=True)
        st.text_input("목적지", value=selected_scenario["destination"]["label"], disabled=True)
        st.caption("기본 목표: 안전 규칙을 통과한 경로 중 가장 빠른 경로")

        if st.button("경로 분석", type="primary", width="stretch"):
            try:
                _store_plan(selected_scenario, is_live=False)
            except Exception as exc:
                st.session_state["planning_error"] = type(exc).__name__
    elif input_mode == "서울 OSM 경로 탐색":
        cost_label = st.radio(
            "경로 최적화 기준",
            ["예상 시간 최소", "거리 최소"],
            horizontal=True,
        )
        cost_mode = "time" if cost_label == "예상 시간 최소" else "distance"
        st.caption(
            "장소명 검색에만 Nominatim을 사용합니다. 경로는 내려받은 서울 OSM 그래프에서 "
            "A*로 로컬 계산하며, 선택한 좌표는 외부 경로 서버로 전송하지 않습니다."
        )
        st.markdown(
            "Nominatim 공개 서버는 초당 최대 1회 요청 등 이용 제한이 있습니다. "
            "[이용 정책](https://operations.osmfoundation.org/policies/nominatim/)을 확인하세요."
        )
        with st.form("live_place_search"):
            origin_query = st.text_input(
                "출발 장소", placeholder="예: 서울시청"
            ).strip()
            destination_query = st.text_input(
                "도착 장소", placeholder="예: 서울역"
            ).strip()
            search_places = st.form_submit_button(
                "장소 검색", type="primary", width="stretch"
            )

        if search_places:
            st.session_state.pop("live_origin_places", None)
            st.session_state.pop("live_destination_places", None)
            st.session_state.pop("live_origin_query", None)
            st.session_state.pop("live_destination_query", None)
            st.session_state.pop("live_routes_scenario", None)
            st.session_state.pop("active_plan", None)
            st.session_state.pop("active_scenario", None)
            st.session_state.pop("active_explanation", None)
            st.session_state.pop("active_is_live", None)
            if not origin_query or not destination_query:
                st.session_state["live_lookup_error"] = "출발지와 목적지를 모두 입력해 주세요."
            else:
                st.session_state.pop("live_lookup_error", None)
                try:
                    with st.spinner("장소를 찾는 중…"):
                        st.session_state["live_origin_places"] = _cached_geocode(
                            origin_query, GEOCODER_BASE_URL
                        )
                        st.session_state["live_destination_places"] = _cached_geocode(
                            destination_query, GEOCODER_BASE_URL
                        )
                    st.session_state["live_origin_query"] = origin_query
                    st.session_state["live_destination_query"] = destination_query
                except RouteLookupError as exc:
                    st.session_state["live_lookup_error"] = str(exc)

        origin_places = st.session_state.get("live_origin_places", [])
        destination_places = st.session_state.get("live_destination_places", [])
        if st.session_state.get("live_origin_query") and st.session_state.get(
            "live_destination_query"
        ):
            if not origin_places:
                st.warning("출발 장소 검색 결과가 없습니다. 장소명을 구체적으로 입력해 주세요.")
            if not destination_places:
                st.warning("도착 장소 검색 결과가 없습니다. 장소명을 구체적으로 입력해 주세요.")

        if origin_places and destination_places:
            origin_index = st.selectbox(
                "출발 장소 확인",
                range(len(origin_places)),
                format_func=lambda index: origin_places[index]["label"],
            )
            destination_index = st.selectbox(
                "도착 장소 확인",
                range(len(destination_places)),
                format_func=lambda index: destination_places[index]["label"],
            )
            if st.button("A* 경로 탐색", type="primary", width="stretch"):
                st.session_state.pop("live_lookup_error", None)
                st.session_state.pop("active_plan", None)
                st.session_state.pop("active_scenario", None)
                st.session_state.pop("active_explanation", None)
                origin = origin_places[origin_index]
                destination = destination_places[destination_index]
                try:
                    with st.spinner("서울 OSM 그래프에서 A* 경로를 찾는 중…"):
                        route, graph_search = search_osm_graph_a_star(
                            origin,
                            destination,
                            cost_mode=cost_mode,
                        )
                    live_scenario = _make_live_scenario(
                        origin,
                        destination,
                        [route],
                        graph_search,
                        cost_mode,
                    )
                    st.session_state["live_routes_scenario"] = live_scenario
                    _store_plan(live_scenario, is_live=True)
                except RouteLookupError as exc:
                    st.session_state["live_lookup_error"] = str(exc)
                except ValueError as exc:
                    st.session_state["live_lookup_error"] = str(exc)
                except FileNotFoundError as exc:
                    st.session_state["live_lookup_error"] = (
                        f"서울 OSM 그래프 파일을 찾지 못했습니다: {exc}"
                    )
                except Exception as exc:
                    st.session_state["live_lookup_error"] = (
                        f"경로 분석에 실패했습니다 ({type(exc).__name__}): {exc}"
                    )

        lookup_error = st.session_state.get("live_lookup_error")
        if lookup_error and input_mode == "서울 OSM 경로 탐색":
            st.error(lookup_error)

        if st.session_state.get("active_plan") and st.session_state.get(
            "active_is_live"
        ):
            st.divider()
            st.caption("LLM 설명 생성은 API 사용량이 발생합니다.")
            if st.button("LLM 설명 생성", width="stretch"):
                with st.spinner("계획 결과를 바꾸지 않고 설명을 생성하는 중…"):
                    try:
                        st.session_state["active_explanation"] = explain_plan_with_openai(
                            st.session_state["active_plan"],
                            st.session_state["active_scenario"],
                        )
                        st.session_state.pop("explanation_error", None)
                    except Exception as exc:
                        st.session_state.pop("active_explanation", None)
                        st.session_state["explanation_error"] = type(exc).__name__

    current_plan = st.session_state.get("active_plan")
    current_scenario = st.session_state.get("active_scenario")
    is_current = (
        current_plan is not None
        and current_scenario is not None
        and (
            input_mode == "서울 OSM 경로 탐색"
            and st.session_state.get("active_is_live")
            or input_mode == "평가 시나리오"
            and not st.session_state.get("active_is_live")
            and current_scenario["scenario_id"] == selected_id
        )
    )
    if (
        input_mode == "평가 시나리오"
        and current_plan
        and is_current
    ):
        st.divider()
        st.caption("LLM 설명 생성은 API 사용량이 발생합니다.")
        if st.button("LLM 설명 생성", width="stretch"):
            with st.spinner("계획 결과를 바꾸지 않고 설명을 생성하는 중…"):
                try:
                    st.session_state["active_explanation"] = explain_plan_with_openai(
                        current_plan,
                        current_scenario,
                    )
                    st.session_state.pop("explanation_error", None)
                except Exception as exc:
                    st.session_state.pop("active_explanation", None)
                    st.session_state["explanation_error"] = type(exc).__name__


if experimental_mode == "사전 녹화 영상 YOLO 탐지":
    _render_recorded_video_panel()
    st.stop()
elif input_mode == "평가 시나리오":
    st.warning(
        "평가용 정적 시나리오입니다. 경로·거리·시간은 저장된 OSRM 응답에서 가져오며, "
        "신호·보행자·차량 위험 정보는 실제 센서 감지 결과가 아닙니다."
    )
else:
    st.info(
        "장소 검색은 Nominatim을 사용하며, 경로는 로컬 서울 OSM 그래프에서 계산합니다. "
        "데이터 제공: "
        "[© OpenStreetMap contributors](https://www.openstreetmap.org/copyright)."
    )

planning_error = st.session_state.get("planning_error")
if planning_error and input_mode == "평가 시나리오":
    st.error(f"경로 분석에 실패했습니다 ({planning_error}).")

current_plan = st.session_state.get("active_plan")
current_scenario = st.session_state.get("active_scenario")
is_live = bool(st.session_state.get("active_is_live"))
plan_matches_mode = current_plan is not None and (
    (input_mode == "서울 OSM 경로 탐색" and is_live)
    or (input_mode == "평가 시나리오" and not is_live)
)
if not plan_matches_mode:
    if input_mode == "평가 시나리오":
        st.info("왼쪽에서 시나리오를 선택하고 **경로 분석**을 눌러 결과를 확인하세요.")
    else:
        st.info("왼쪽에서 장소를 검색하고 **A* 경로 탐색**을 눌러 결과를 확인하세요.")
    st.stop()

decision = current_plan["safety_decision"]
recommendation = current_plan["recommendation"]

if is_live:
    st.markdown('<div class="section-kicker">LIVE ROUTE ANALYSIS</div>', unsafe_allow_html=True)
    st.subheader("서울 도로 경로 결과")
    st.write(
        f"**출발:** {current_scenario['origin']['label']}  \n"
        f"**도착:** {current_scenario['destination']['label']}"
    )
    if current_scenario.get("environment", {}).get("sensor_source"):
        st.warning(
            "웹캠 감지 결과를 후보에 참고 정보로 연결했지만, 카메라와 경로의 위치가 "
            "정렬되지 않았고 경로 전체를 관측하지 않았습니다. 안전 승인은 보류합니다."
        )
    else:
        st.warning(
            "서울 OSM 도로망을 이용한 경로입니다. 예상 시간은 도로 제한속도 또는 도로 유형별 "
            "기본 속도로 계산하며 실시간 교통·신호·보행자 센서 정보는 반영하지 않습니다. "
            "따라서 안전 경로로 승인하거나 추천하지 않습니다."
        )
    if decision == "review":
        st.info("안전 정보 추가 확인이 필요해 경로 추천을 보류했습니다.")
elif decision == "allow" and recommendation:
    st.success("안전 검사를 통과한 경로가 있습니다.")
elif decision == "review":
    st.warning("추가 확인이 필요해 경로 추천을 보류했습니다.")
else:
    st.error("안전 조건을 만족하는 경로가 없어 추천하지 않습니다.")

candidate_routes = current_scenario.get("route_data", {}).get("routes", [])
if recommendation:
    metric_columns = st.columns(3)
    metric_columns[0].metric("추천 경로", recommendation["route_id"])
    metric_columns[1].metric("예상 시간", _format_time(recommendation["duration_s"]))
    metric_columns[2].metric("거리", f"{recommendation['distance_m'] / 1000:.2f} km")
    st.caption(current_plan["selection_reason"])
elif not is_live:
    st.info(current_plan["selection_reason"])
elif is_live and candidate_routes:
    route = candidate_routes[0]
    metric_columns = st.columns(3)
    metric_columns[0].metric("경로 상태", "경로 계산 완료")
    metric_columns[1].metric("거리", f"{route['distance_m'] / 1000:.2f} km")
    metric_columns[2].metric("추정 시간", _format_time(route["duration_s"]))

if candidate_routes:
    selected_route_id = (
        recommendation["route_id"]
        if recommendation
        else min(candidate_routes, key=lambda route: route["duration_s"])["route_id"]
    )
    animated_route = next(
        route for route in candidate_routes if route["route_id"] == selected_route_id
    )
    if not recommendation:
        st.info(
            "승인된 경로가 없어 화면 시연을 위해 예상 시간이 가장 짧은 후보를 표시합니다. "
            "이는 해당 경로를 추천하거나 안전하다고 승인한다는 뜻이 아닙니다."
        )
    _render_route_animation(animated_route)

if experimental_mode == "웹캠 객체 감지":
    if is_live:
        _render_webcam_risk_panel()
    else:
        st.info("웹캠 실험은 서울 OSM 경로를 조회한 뒤 사용할 수 있습니다.")

if is_live:
    st.markdown('<div class="section-kicker">SEARCH DETAILS</div>', unsafe_allow_html=True)
    st.subheader("탐색 결과 요약")
    objective = current_scenario["route_data"].get("cost_mode", "time")
    objective_label = "예상 시간 최소" if objective == "time" else "거리 최소"
    st.caption(
        f"최적화 기준: {objective_label} · 간선 이동 시간은 속도 태그 또는 도로 유형별 "
        "기본 속도로 추정했습니다. 실시간 교통량은 반영되지 않습니다."
    )
else:
    st.subheader("경로 후보 비교")

routes_for_display = current_plan["route_assessments"]
if is_live:
    routes_for_display = sorted(routes_for_display, key=lambda route: route["duration_s"])
comparison_rows = [
    {
        "경로": route["route_id"],
        "경로 출처": route["candidate_source"],
        "거리": f"{route['distance_m'] / 1000:.2f} km",
        "예상 시간": _format_time(route["duration_s"]),
        "안전 판정": _decision_label(route["safety_decision"]),
        "선택 가능": "예" if route["eligible_for_selection"] else "아니오",
    }
    for route in routes_for_display
]
st.dataframe(comparison_rows, hide_index=True, width="stretch")

with st.expander("A* 탐색 근거", expanded=False):
    search = current_plan["route_search"]
    if is_live:
        st.caption(
            f"실제 서울 OSM 도로 그래프에서 출발·도착 좌표를 최근접 도로 노드에 연결한 뒤 "
            f"{objective_label} 기준으로 A* 탐색했습니다. 스냅 거리: 출발 "
            f"{search['snap_origin_m']:.1f}m, 도착 {search['snap_destination_m']:.1f}m."
        )
        st.caption(search["estimated_time_basis"])
    else:
        st.caption(
            "정적 시나리오에 저장된 경로 geometry를 경로별 통로 그래프로 변환해 "
            "A*로 허용 후보를 순위화합니다."
        )
    st.write(
        f"알고리즘: **{search['algorithm']}** · 그래프 노드 {search['graph_node_count']}개 · "
        f"간선 {search['graph_edge_count']}개 · 확장 노드 {search['expanded_nodes']}개"
    )
    st.caption(f"그래프 출처: {search['graph_source']} · 휴리스틱: {search['heuristic']}")
    if search["ranked_candidates"]:
        st.dataframe(
            [
                {
                    "순위": candidate["rank"],
                    "경로": candidate["route_id"],
                    "최적화 비용": (
                        f"{candidate['distance_m']:.0f} m"
                        if is_live and objective == "distance"
                        else f"{candidate['estimated_duration_s']:.1f}초"
                    ),
                    "추정 시간(초)": candidate["estimated_duration_s"],
                    "후보 예상 시간(초)": candidate["candidate_duration_s"],
                    "거리(m)": candidate["distance_m"],
                    "확장 노드": candidate["expanded_nodes"],
                }
                for candidate in search["ranked_candidates"]
            ],
            hide_index=True,
            width="stretch",
        )
    else:
        st.info("안전 검사를 통과해 A*에 전달된 경로 후보가 없습니다.")
    for candidate in search["excluded_candidates"]:
        st.write(
            f"- `{candidate['route_id']}`는 안전 판정 `{candidate['safety_decision']}`로 "
            f"탐색 후보에서 제외했습니다: {candidate['reason']}"
        )

with st.expander("경로별 안전 판정 근거", expanded=False):
    for route in routes_for_display:
        st.markdown(f"**{route['route_id']} · {_decision_label(route['safety_decision'])}**")
        for reason in route["safety_reasons"]:
            st.write(f"- {reason}")

explanation = st.session_state.get("active_explanation")
if explanation:
    st.divider()
    st.subheader("LLM 설명")
    st.write(explanation["summary"])
    st.markdown(f"**선택 근거**  \n{explanation['selection_explanation']}")

    st.markdown("**후보별 설명**")
    comparison_by_id = {
        item["route_id"]: item["comparison"]
        for item in explanation["route_comparisons"]
    }
    for route in current_plan["route_assessments"]:
        st.write(f"- **{route['route_id']}**: {comparison_by_id[route['route_id']]}")

    if recommendation and explanation["segments"]:
        with st.expander(f"{recommendation['route_id']} 구간 안내", expanded=False):
            for segment in explanation["segments"]:
                st.write(f"{segment['step_index'] + 1}. {segment['description']}")

    risk_columns = st.columns(2)
    with risk_columns[0]:
        st.markdown("**위험 요소**")
        if explanation["risks"]:
            for item in explanation["risks"]:
                st.write(f"- {item['route_id']}: {item['detail']}")
        else:
            st.write("입력된 시나리오에 별도 위험 항목이 없습니다.")
    with risk_columns[1]:
        st.markdown("**미확인 정보**")
        if explanation["unknowns"]:
            for item in explanation["unknowns"]:
                st.write(f"- {item['route_id']}: {item['detail']}")
        else:
            st.write("입력된 미확인 항목이 없습니다.")

    with st.expander("설명의 근거", expanded=False):
        for reference in explanation["evidence_refs"]:
            st.write(f"- `{reference['source_path']}` — {reference['claim']}")

explanation_error = st.session_state.get("explanation_error")
if explanation_error:
    st.warning(
        f"LLM 설명 생성에 실패했습니다 ({explanation_error}). "
        "경로 조회와 결정론적 판정 결과는 위에서 확인할 수 있습니다."
    )
