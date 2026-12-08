"""Reproducible A* versus Dijkstra checks on the bundled Seoul OSM graph."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from data.astar_routing import search_osm_graph_a_star
from data.osm_routing import load_osm_graph


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "results" / "routing_evaluation.json"
CASES: list[dict[str, Any]] = [
    {"name": "시청 → 서울역 인근", "origin": {"label": "서울시청", "longitude": 126.9780, "latitude": 37.5665}, "destination": {"label": "서울역", "longitude": 126.9723, "latitude": 37.5563}},
    {"name": "시청 → 명동 인근", "origin": {"label": "서울시청", "longitude": 126.9780, "latitude": 37.5665}, "destination": {"label": "명동", "longitude": 126.9850, "latitude": 37.5636}},
    {"name": "시청 → 종로3가 인근", "origin": {"label": "서울시청", "longitude": 126.9780, "latitude": 37.5665}, "destination": {"label": "종로3가", "longitude": 126.9910, "latitude": 37.5710}},
    {"name": "시청 → DDP 인근", "origin": {"label": "서울시청", "longitude": 126.9780, "latitude": 37.5665}, "destination": {"label": "동대문디자인플라자", "longitude": 127.0095, "latitude": 37.5671}},
    {"name": "광화문 → 남대문시장 인근", "origin": {"label": "광화문", "longitude": 126.9769, "latitude": 37.5729}, "destination": {"label": "남대문시장", "longitude": 126.9770, "latitude": 37.5592}},
    {"name": "시청 → 남산동 공영주차장 입구 OSM node 7319432745", "origin": {"label": "서울시청", "longitude": 126.9780, "latitude": 37.5665}, "destination": {"label": "남산동 공영주차장 입구", "longitude": 126.9857387, "latitude": 37.5592064, "osm_node_id": "7319432745"}},
]


def main() -> None:
    graph = load_osm_graph()
    results = []
    all_equal = True
    for case in CASES:
        for mode in ("distance", "time"):
            outcome: dict[str, Any] = {"case": case["name"], "objective": mode}
            try:
                astar_route, astar = search_osm_graph_a_star(case["origin"], case["destination"], cost_mode=mode, graph=graph)
                dijkstra_route, dijkstra = search_osm_graph_a_star(case["origin"], case["destination"], cost_mode=mode, graph=graph, use_heuristic=False)
                objective_cost_a = astar["search_cost"]
                objective_cost_d = dijkstra["search_cost"]
                equal = abs(objective_cost_a - objective_cost_d) <= max(1e-6, abs(objective_cost_d) * 1e-9)
                all_equal &= equal
                outcome.update({
                    "status": "ok" if equal else "cost_mismatch",
                    "astar_cost": objective_cost_a,
                    "dijkstra_cost": objective_cost_d,
                    "cost_equal": equal,
                    "distance_m": astar_route["distance_m"],
                    "estimated_duration_s": astar_route["duration_s"],
                    "astar_expanded_nodes": astar["expanded_nodes"],
                    "dijkstra_expanded_nodes": dijkstra["expanded_nodes"],
                    "origin_snap_m": astar_route["snap_origin_m"],
                    "destination_snap_m": astar_route["snap_destination_m"],
                    "destination_node_id": case["destination"].get("osm_node_id"),
                    "reached_destination_node_id": astar_route["snapped_destination_node_id"],
                })
            except Exception as exc:  # Keep failures visible in the saved evaluation.
                all_equal = False
                outcome.update({"status": "route_failure", "error": str(exc)})
            results.append(outcome)
    payload = {
        "graph_file": "data/osm/seoul_drive_graph.json.gz",
        "graph_nodes": graph["node_count"],
        "directed_edges": graph["edge_count"],
        "case_count": len(CASES),
        "runs": len(results),
        "astar_objective_cost_matches_dijkstra": all_equal,
        "limitations": [
            "OSM road graph is a static snapshot; no live traffic, signals, or incident data.",
            "Estimated duration uses OSM maxspeed or road-class fallback speeds.",
            "Landmark coordinates are representative lookup points, not confirmed vehicle entrances, except the explicitly identified OSM parking entrance node.",
            "This checks graph-search objective cost, not legal access, route safety, or real-world travel time.",
        ],
        "results": results,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {OUTPUT.relative_to(ROOT)}: {len(results)} runs; all A* costs match Dijkstra: {all_equal}")
    for row in results:
        print(f"{row['case']} [{row['objective']}]: {row['status']}; cost={row.get('astar_cost')}; expanded A*/Dijkstra={row.get('astar_expanded_nodes')}/{row.get('dijkstra_expanded_nodes')}")


if __name__ == "__main__":
    main()
