"""Render editable SVG and presentation PNGs from saved routing evidence."""

from __future__ import annotations

import html
import json
import math
import subprocess
from pathlib import Path
from typing import Any

from data.astar_routing import search_osm_graph_a_star
from data.osm_routing import load_osm_graph


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results"
EVAL = OUT / "routing_evaluation.json"
FONT = "Apple SD Gothic Neo, Noto Sans CJK KR, Arial, sans-serif"


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def write_svg(name: str, svg: str) -> None:
    svg_path = OUT / f"{name}.svg"
    png_path = OUT / f"{name}.png"
    svg_path.write_text(svg, encoding="utf-8")
    subprocess.run(
        ["rsvg-convert", "-o", str(png_path), str(svg_path)],
        check=True,
    )
    print(f"Wrote {svg_path.relative_to(ROOT)} and {png_path.relative_to(ROOT)}")


def comparison_figure(evaluation: dict[str, Any]) -> str:
    rows = evaluation["results"]
    width, height = 1920, 1530
    max_expanded = max(row["dijkstra_expanded_nodes"] for row in rows)
    chart_x, chart_width = 665, 980
    y0, group_gap = 315, 172
    case_names = list(dict.fromkeys(row["case"] for row in rows))
    pretty = {
        "시청 → 서울역 인근": "서울시청 → 서울역 인근",
        "시청 → 명동 인근": "서울시청 → 명동 인근",
        "시청 → 종로3가 인근": "서울시청 → 종로3가 인근",
        "시청 → DDP 인근": "서울시청 → DDP 인근",
        "광화문 → 남대문시장 인근": "광화문 → 남대문시장 인근",
        "시청 → 남산동 공영주차장 입구 OSM node 7319432745": "서울시청 → 남산동 공영주차장 입구",
    }
    pieces = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
        '<title id="title">서울 OSM 그래프에서 A*와 Dijkstra 비교</title>',
        '<desc id="desc">6개 출발 도착 사례에서 거리와 시간 목적을 비교한 12개 실행의 확장 노드 수와 목적 비용 일치 결과.</desc>',
        f'<rect width="100%" height="100%" fill="#F6F8FB"/>',
        f'<text x="70" y="82" font-family="{FONT}" font-size="43" font-weight="700" fill="#14243A">A*와 Dijkstra 경로 탐색 비교</text>',
        f'<text x="72" y="132" font-family="{FONT}" font-size="24" fill="#526277">동일한 서울 OSM 그래프 · 동일한 시작/도착 스냅 · 동일한 거리 또는 시간 비용</text>',
        '<rect x="1455" y="44" width="390" height="92" rx="22" fill="#E0F2EE"/>',
        f'<text x="1650" y="83" text-anchor="middle" font-family="{FONT}" font-size="23" font-weight="600" fill="#0D6D5F">목적 비용 일치</text>',
        f'<text x="1650" y="119" text-anchor="middle" font-family="{FONT}" font-size="29" font-weight="700" fill="#0D6D5F">12 / 12 실행</text>',
        f'<circle cx="685" cy="194" r="10" fill="#147D73"/><text x="705" y="202" font-family="{FONT}" font-size="21" fill="#344357">A*</text>',
        f'<circle cx="785" cy="194" r="10" fill="#8995A5"/><text x="805" y="202" font-family="{FONT}" font-size="21" fill="#344357">Dijkstra (휴리스틱 0)</text>',
        f'<text x="72" y="260" font-family="{FONT}" font-size="18" fill="#69788B">사례 / 목적</text>',
        f'<text x="{chart_x}" y="260" font-family="{FONT}" font-size="18" fill="#69788B">확장한 그래프 노드 수</text>',
        f'<text x="1745" y="260" text-anchor="middle" font-family="{FONT}" font-size="18" fill="#69788B">A* 감소</text>',
    ]
    for tick in (0, 4000, 8000, 12000, 16000):
        x = chart_x + chart_width * tick / 16000
        pieces.append(f'<line x1="{x:.1f}" y1="280" x2="{x:.1f}" y2="1370" stroke="#DFE5EC" stroke-width="1"/>')
        pieces.append(f'<text x="{x:.1f}" y="286" text-anchor="middle" font-family="{FONT}" font-size="15" fill="#708094">{tick:,}</text>')
    by_case = {case: [row for row in rows if row["case"] == case] for case in case_names}
    for group_index, case in enumerate(case_names):
        group_y = y0 + group_index * group_gap
        pieces.append(f'<text x="72" y="{group_y}" font-family="{FONT}" font-size="23" font-weight="600" fill="#22344A">{esc(pretty.get(case, case))}</text>')
        pieces.append(f'<line x1="72" y1="{group_y + 13}" x2="1835" y2="{group_y + 13}" stroke="#E3E8EF"/>')
        for row_index, row in enumerate(by_case[case]):
            bar_y = group_y + 48 + row_index * 48
            mode = "거리 최소" if row["objective"] == "distance" else "시간 최소"
            a = row["astar_expanded_nodes"]
            d = row["dijkstra_expanded_nodes"]
            pct = 100 * (1 - a / d)
            for label, value, color, dy in (("A*", a, "#147D73", 0), ("Dijkstra", d, "#8995A5", 18)):
                y = bar_y + dy
                bar_w = chart_width * value / 16000
                pieces.append(f'<text x="110" y="{y + 4}" font-family="{FONT}" font-size="15" fill="#66768B">{mode} · {label}</text>')
                pieces.append(f'<rect x="{chart_x}" y="{y - 11}" width="{bar_w:.1f}" height="14" rx="7" fill="{color}"/>')
                pieces.append(f'<text x="{chart_x + bar_w + 10:.1f}" y="{y + 3}" font-family="{FONT}" font-size="16" font-weight="600" fill="#344357">{value:,}</text>')
            pieces.append(f'<text x="1745" y="{bar_y + 17}" text-anchor="middle" font-family="{FONT}" font-size="17" font-weight="600" fill="#147D73">−{pct:.1f}%</text>')
    pieces.extend([
        '<rect x="70" y="1396" width="1775" height="82" rx="18" fill="#EAF0F6"/>',
        f'<text x="98" y="1431" font-family="{FONT}" font-size="18" fill="#304157">해석: 이 그래프에서 A*는 12회 모두 Dijkstra와 같은 목적 비용을 찾았고, 각 비교에서 확장 노드 수도 적었습니다.</text>',
        f'<text x="98" y="1461" font-family="{FONT}" font-size="16" fill="#637287">탐색량 비교는 실제 주행시간 절감이나 도로 접근 가능성·안전성 검증을 뜻하지 않습니다. 출처: OpenStreetMap contributors, 서울 추출 그래프.</text>',
        '</svg>',
    ])
    return "\n".join(pieces)


def entrance_figure() -> str:
    graph = load_osm_graph()
    origin = {"label": "서울시청", "longitude": 126.9780, "latitude": 37.5665}
    destination = {
        "label": "남산동 공영주차장 입구",
        "longitude": 126.9857387,
        "latitude": 37.5592064,
        "osm_node_id": "7319432745",
    }
    route, search = search_osm_graph_a_star(
        origin, destination, cost_mode="distance", graph=graph
    )
    coordinates = graph["coordinates"]
    path_points = [tuple(point) for point in route["geometry"]]
    min_lon = min(p[0] for p in path_points) - 0.0012
    max_lon = max(p[0] for p in path_points) + 0.0012
    min_lat = min(p[1] for p in path_points) - 0.0011
    max_lat = max(p[1] for p in path_points) + 0.0011
    center_lat = (min_lat + max_lat) / 2
    width, height = 1600, 1060
    map_x, map_y, map_w, map_h = 85, 195, 1430, 690
    lon_m = (max_lon - min_lon) * 111_320 * math.cos(math.radians(center_lat))
    lat_m = (max_lat - min_lat) * 110_574
    scale = min((map_w - 100) / lon_m, (map_h - 80) / lat_m)
    plot_w, plot_h = lon_m * scale, lat_m * scale
    left, top = map_x + (map_w - plot_w) / 2, map_y + (map_h - plot_h) / 2

    def xy(point: tuple[float, float]) -> tuple[float, float]:
        lon, lat = point
        x = left + (lon - min_lon) * 111_320 * math.cos(math.radians(center_lat)) * scale
        y = top + (max_lat - lat) * 110_574 * scale
        return x, y

    visible_edges: set[tuple[str, str]] = set()
    for source, edges in graph["adjacency"].items():
        p1 = coordinates.get(source)
        if p1 is None or not (min_lon <= p1[0] <= max_lon and min_lat <= p1[1] <= max_lat):
            continue
        for edge in edges:
            target = edge[0]
            p2 = coordinates.get(target)
            if p2 is None or not (min_lon <= p2[0] <= max_lon and min_lat <= p2[1] <= max_lat):
                continue
            visible_edges.add(tuple(sorted((source, target))))
    backdrop_paths = []
    for a, b in visible_edges:
        x1, y1 = xy(coordinates[a])
        x2, y2 = xy(coordinates[b])
        backdrop_paths.append(f"M{x1:.1f},{y1:.1f}L{x2:.1f},{y2:.1f}")
    route_path = " ".join(
        ("M" if i == 0 else "L") + f"{xy(point)[0]:.1f},{xy(point)[1]:.1f}"
        for i, point in enumerate(path_points)
    )
    start_road = xy(coordinates[route["snapped_origin_node_id"]])
    start_place = xy((origin["longitude"], origin["latitude"]))
    end = xy((destination["longitude"], destination["latitude"]))
    distance = route["distance_m"]
    duration = route["duration_s"]
    count_edges = len(visible_edges)
    pieces = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
        '<title id="title">서울시청에서 남산동 공영주차장 OSM 입구까지의 A* 경로</title>',
        '<desc id="desc">서울시청 좌표에서 확인된 남산동 공영주차장 OSM 입구 노드까지의 계산 경로. 주변 OSM 도로 그래프는 회색, A* 경로는 청록색으로 표시됨.</desc>',
        '<rect width="100%" height="100%" fill="#F6F8FB"/>',
        f'<text x="66" y="70" font-family="{FONT}" font-size="39" font-weight="700" fill="#14243A">검증된 주차장 입구를 종점으로 지정한 경로</text>',
        f'<text x="68" y="114" font-family="{FONT}" font-size="21" fill="#526277">서울시청 → 남산동 공영주차장 · 로컬 서울 OSM 그래프 A*</text>',
        f'<rect x="1130" y="32" width="395" height="100" rx="20" fill="#E0F2EE"/>',
        f'<text x="1328" y="70" text-anchor="middle" font-family="{FONT}" font-size="20" fill="#0D6D5F">거리 최소 경로</text>',
        f'<text x="1328" y="108" text-anchor="middle" font-family="{FONT}" font-size="26" font-weight="700" fill="#0D6D5F">{distance/1000:.2f} km · 추정 {duration/60:.1f}분</text>',
        f'<rect x="{map_x}" y="{map_y}" width="{map_w}" height="{map_h}" rx="20" fill="#FFFFFF" stroke="#DCE4EC"/>',
        f'<path d="{" ".join(backdrop_paths)}" fill="none" stroke="#D1D9E3" stroke-width="1.8" stroke-linecap="round"/>',
        f'<path d="{route_path}" fill="none" stroke="#147D73" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>',
        f'<line x1="{start_place[0]:.1f}" y1="{start_place[1]:.1f}" x2="{start_road[0]:.1f}" y2="{start_road[1]:.1f}" stroke="#8166B3" stroke-width="3" stroke-dasharray="8 7"/>',
        f'<circle cx="{start_road[0]:.1f}" cy="{start_road[1]:.1f}" r="10" fill="#FFFFFF" stroke="#147D73" stroke-width="5"/>',
        f'<circle cx="{start_place[0]:.1f}" cy="{start_place[1]:.1f}" r="12" fill="#335CBA" stroke="#FFFFFF" stroke-width="4"/>',
        f'<circle cx="{end[0]:.1f}" cy="{end[1]:.1f}" r="14" fill="#D74643" stroke="#FFFFFF" stroke-width="5"/>',
        f'<rect x="{start_place[0]+18:.1f}" y="{start_place[1]-52:.1f}" width="205" height="44" rx="12" fill="#FFFFFF" stroke="#DCE4EC"/>',
        f'<text x="{start_place[0]+31:.1f}" y="{start_place[1]-23:.1f}" font-family="{FONT}" font-size="18" font-weight="600" fill="#24364B">서울시청 좌표</text>',
        f'<rect x="{end[0]-285:.1f}" y="{end[1]-58:.1f}" width="267" height="48" rx="12" fill="#FFFFFF" stroke="#DCE4EC"/>',
        f'<text x="{end[0]-270:.1f}" y="{end[1]-27:.1f}" font-family="{FONT}" font-size="17" font-weight="600" fill="#24364B">OSM 주차장 입구 node 7319432745</text>',
        '<circle cx="105" cy="933" r="10" fill="#335CBA"/><text x="126" y="941" font-family="Apple SD Gothic Neo, sans-serif" font-size="18" fill="#344357">검색 출발 좌표</text>',
        '<circle cx="335" cy="933" r="9" fill="#FFFFFF" stroke="#147D73" stroke-width="4"/><text x="356" y="941" font-family="Apple SD Gothic Neo, sans-serif" font-size="18" fill="#344357">도로 그래프 스냅점</text>',
        '<circle cx="627" cy="933" r="10" fill="#D74643"/><text x="648" y="941" font-family="Apple SD Gothic Neo, sans-serif" font-size="18" fill="#344357">확인된 주차장 입구</text>',
        '<line x1="904" y1="933" x2="960" y2="933" stroke="#147D73" stroke-width="7"/><text x="974" y="941" font-family="Apple SD Gothic Neo, sans-serif" font-size="18" fill="#344357">A* 경로</text>',
        '<line x1="1140" y1="933" x2="1196" y2="933" stroke="#8166B3" stroke-width="3" stroke-dasharray="8 7"/><text x="1210" y="941" font-family="Apple SD Gothic Neo, sans-serif" font-size="18" fill="#344357">출발 좌표 연결</text>',
        f'<text x="82" y="990" font-family="{FONT}" font-size="17" fill="#526277">입구 좌표: 126.9857387, 37.5592064 · 출발 스냅 {route["snap_origin_m"]:.1f}m · 주변 도로 간선 {count_edges:,}개</text>',
        f'<text x="82" y="1022" font-family="{FONT}" font-size="15" fill="#66768B">OSM node 및 그래프 출처: OpenStreetMap contributors / tiles.osm.kr Seoul extract · ODbL 1.0. 그래프상의 계산 결과이며 실시간 교통·회전 제한·현장 접근성 검증은 포함하지 않음.</text>',
        '</svg>',
    ]
    return "\n".join(pieces)


def main() -> None:
    evaluation = json.loads(EVAL.read_text(encoding="utf-8"))
    if not evaluation["astar_objective_cost_matches_dijkstra"]:
        raise SystemExit("A*/Dijkstra costs do not match; refusing to render the parity figure.")
    OUT.mkdir(exist_ok=True)
    write_svg("astar-dijkstra-comparison", comparison_figure(evaluation))
    write_svg("namsandong-parking-entrance-route", entrance_figure())


if __name__ == "__main__":
    main()
