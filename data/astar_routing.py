"""A* search for both scenario candidates and the local Seoul OSM graph."""

from __future__ import annotations

import heapq
import math
from collections import defaultdict
from itertools import count
from pathlib import Path
from typing import Any

from data.osm_routing import load_osm_graph, nearest_osm_node


EARTH_RADIUS_M = 6_371_000.0


def _haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Return straight-line distance between two (longitude, latitude) points."""
    lon_a, lat_a = map(math.radians, a)
    lon_b, lat_b = map(math.radians, b)
    delta_lon = lon_b - lon_a
    delta_lat = lat_b - lat_a
    hav = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat_a) * math.cos(lat_b) * math.sin(delta_lon / 2) ** 2
    )
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(hav)))


def _route_points(route: dict[str, Any]) -> list[tuple[float, float]]:
    points = []
    for coordinate in route.get("geometry") or []:
        if not isinstance(coordinate, (list, tuple)) or len(coordinate) < 2:
            continue
        try:
            point = (float(coordinate[0]), float(coordinate[1]))
        except (TypeError, ValueError):
            continue
        if not points or point != points[-1]:
            points.append(point)
    return points


def _build_candidate_graph(
    routes: list[dict[str, Any]],
) -> tuple[dict[Any, list[dict[str, Any]]], dict[Any, tuple[float, float]], list[tuple[float, float]], float, int]:
    """Represent each supplied route as an isolated, directed graph corridor.

    Route-scoped interior nodes keep this first-stage search within the known
    scenario candidates; it does not invent cross-connections between routes.
    """
    start, goal = ("start",), ("goal",)
    graph: dict[Any, list[dict[str, Any]]] = defaultdict(list)
    coordinates: dict[Any, tuple[float, float]] = {}
    goal_points: list[tuple[float, float]] = []
    max_speed_mps = 0.0
    edge_count = 0

    def add_edge(
        source: Any,
        target: Any,
        route_id: str,
        duration_s: float,
        distance_m: float,
    ) -> None:
        nonlocal edge_count
        graph[source].append(
            {
                "target": target,
                "route_id": route_id,
                "duration_s": duration_s,
                "distance_m": distance_m,
            }
        )
        edge_count += 1

    for route in routes:
        route_id = str(route["route_id"])
        duration_s = max(0.0, float(route.get("duration_s") or 0.0))
        distance_m = max(0.0, float(route.get("distance_m") or 0.0))
        points = _route_points(route)

        if len(points) < 2:
            # Keep candidates without a usable polyline searchable. A zero
            # heuristic is used for the whole graph in this fallback case.
            add_edge(start, goal, route_id, duration_s, distance_m)
            continue

        segment_lengths = [
            _haversine_m(points[index], points[index + 1])
            for index in range(len(points) - 1)
        ]
        geometry_length = sum(segment_lengths)
        if geometry_length <= 0:
            segment_lengths = [1.0] * (len(points) - 1)
            geometry_length = float(len(segment_lengths))

        if duration_s > 0:
            max_speed_mps = max(max_speed_mps, geometry_length / duration_s)

        nodes = [("route", route_id, index) for index in range(len(points))]
        for node, point in zip(nodes, points):
            coordinates[node] = point
        goal_points.append(points[-1])
        add_edge(start, nodes[0], route_id, 0.0, 0.0)

        elapsed_s = 0.0
        traveled_m = 0.0
        for index, segment_length in enumerate(segment_lengths):
            if index == len(segment_lengths) - 1:
                # Preserve exact route totals despite floating point rounding.
                segment_duration = max(0.0, duration_s - elapsed_s)
                segment_distance = max(0.0, distance_m - traveled_m)
            else:
                fraction = segment_length / geometry_length
                segment_duration = duration_s * fraction
                segment_distance = distance_m * fraction
                elapsed_s += segment_duration
                traveled_m += segment_distance
            add_edge(
                nodes[index],
                nodes[index + 1],
                route_id,
                segment_duration,
                segment_distance,
            )
        add_edge(nodes[-1], goal, route_id, 0.0, 0.0)

    if max_speed_mps <= 0:
        max_speed_mps = 1.0
    return graph, coordinates, goal_points, max_speed_mps, edge_count


def _search_one_route(
    graph: dict[Any, list[dict[str, Any]]],
    coordinates: dict[Any, tuple[float, float]],
    goal_points: list[tuple[float, float]],
    max_speed_mps: float,
    excluded_route_ids: set[str],
    *,
    use_heuristic: bool,
) -> tuple[str, float, float, int] | None:
    start, goal = ("start",), ("goal",)
    serial = count()

    def heuristic(node: Any) -> float:
        if not use_heuristic or node == start or node == goal:
            return 0.0
        point = coordinates.get(node)
        if point is None or not goal_points:
            return 0.0
        return min(_haversine_m(point, target) for target in goal_points) / max_speed_mps

    best_time = {start: 0.0}
    best_distance = {start: 0.0}
    came_from: dict[Any, tuple[Any, dict[str, Any]]] = {}
    frontier = [(heuristic(start), 0.0, next(serial), start)]
    expanded_nodes = 0

    while frontier:
        _, current_time, _, current = heapq.heappop(frontier)
        if current_time > best_time.get(current, math.inf):
            continue
        expanded_nodes += 1
        if current == goal:
            route_ids = []
            edge = goal
            while edge != start:
                previous, used_edge = came_from[edge]
                route_ids.append(used_edge["route_id"])
                edge = previous
            route_id = route_ids[-1]
            return (
                route_id,
                best_time[goal],
                best_distance[goal],
                expanded_nodes,
            )

        for edge in graph.get(current, []):
            route_id = edge["route_id"]
            if route_id in excluded_route_ids:
                continue
            neighbor = edge["target"]
            candidate_time = current_time + edge["duration_s"]
            if candidate_time >= best_time.get(neighbor, math.inf):
                continue
            best_time[neighbor] = candidate_time
            best_distance[neighbor] = best_distance[current] + edge["distance_m"]
            came_from[neighbor] = (current, edge)
            heapq.heappush(
                frontier,
                (
                    candidate_time + heuristic(neighbor),
                    candidate_time,
                    next(serial),
                    neighbor,
                ),
            )
    return None


def search_routes_a_star(routes: list[dict[str, Any]]) -> dict[str, Any]:
    """Rank allowed route candidates by repeated A* searches on their geometry.

    This produces an auditable search trace while preserving route IDs and the
    per-route safety decisions used by the scenario planner.
    """
    graph, coordinates, goal_points, max_speed_mps, edge_count = _build_candidate_graph(routes)
    use_heuristic = all(
        len(_route_points(route)) >= 2 and float(route.get("duration_s") or 0) > 0
        for route in routes
    )
    excluded: set[str] = set()
    ranked_candidates = []
    total_expanded = 0

    for rank in range(1, len(routes) + 1):
        result = _search_one_route(
            graph,
            coordinates,
            goal_points,
            max_speed_mps,
            excluded,
            use_heuristic=use_heuristic,
        )
        if result is None:
            break
        route_id, estimated_duration_s, path_distance_m, expanded_nodes = result
        route = next(route for route in routes if str(route["route_id"]) == route_id)
        ranked_candidates.append(
            {
                "route_id": route_id,
                "rank": rank,
                "estimated_duration_s": round(estimated_duration_s, 3),
                "distance_m": round(path_distance_m, 3),
                "expanded_nodes": expanded_nodes,
                "candidate_duration_s": round(float(route["duration_s"]), 3),
            }
        )
        total_expanded += expanded_nodes
        excluded.add(route_id)

    graph_nodes = set(graph)
    graph_nodes.update(edge["target"] for edges in graph.values() for edge in edges)
    return {
        "algorithm": "A*",
        "graph_source": "현재 시나리오의 route geometry 후보 그래프",
        "heuristic": (
            "직선거리 / 후보 경로의 최대 평균 속도"
            if use_heuristic
            else "0 (geometry가 없는 후보가 있어 Dijkstra 방식으로 탐색)"
        ),
        "graph_node_count": len(graph_nodes),
        "graph_edge_count": edge_count,
        "expanded_nodes": total_expanded,
        "ranked_candidates": ranked_candidates,
    }


def search_osm_graph_a_star(
    origin: dict[str, Any],
    destination: dict[str, Any],
    *,
    cost_mode: str = "time",
    graph: dict[str, Any] | None = None,
    graph_path: Path | str | None = None,
    max_snap_distance_m: float = 1_000.0,
    use_heuristic: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Find a route through the local OSM graph using distance or estimated time.

    Place coordinates are snapped to their nearest graph nodes. Estimated time
    uses OSM maxspeed where available and a documented road-class speed profile
    elsewhere; it is not live traffic data.
    """
    if cost_mode not in {"distance", "time"}:
        raise ValueError("cost_mode must be 'distance' or 'time'")
    graph = graph or load_osm_graph(graph_path)
    start, start_snap_m = nearest_osm_node(
        float(origin["longitude"]), float(origin["latitude"]), graph
    )
    nearest_goal, nearest_goal_snap_m = nearest_osm_node(
        float(destination["longitude"]), float(destination["latitude"]), graph
    )
    if start_snap_m > max_snap_distance_m or nearest_goal_snap_m > max_snap_distance_m:
        raise ValueError(
            "출발지 또는 도착지가 서울 도로 그래프에서 너무 멉니다. "
            f"도로 연결 거리: 출발 {start_snap_m:.0f}m, 도착 {nearest_goal_snap_m:.0f}m"
        )

    coordinates = graph["coordinates"]
    adjacency = graph["adjacency"]
    max_speed_mps = graph["max_speed_mps"]
    # A geocoder can snap to a one-way node that has no incoming edge. Search
    # nearby legal arrival nodes together so the route can end on the closest
    # node reachable under the graph's directed road rules.
    incoming_nodes = {edge[0] for edges in adjacency.values() for edge in edges}
    destination_lon = float(destination["longitude"])
    destination_lat = float(destination["latitude"])
    lon_scale = 111_195.0 * math.cos(math.radians(destination_lat))
    exact_target_id = destination.get("osm_node_id")
    if exact_target_id is not None:
        exact_target_id = str(exact_target_id)
        if exact_target_id not in coordinates:
            raise ValueError(f"지정한 OSM 목적지 노드가 그래프에 없습니다: {exact_target_id}")
        if exact_target_id not in incoming_nodes:
            raise ValueError(f"지정한 OSM 목적지 노드에 진입 가능한 도로가 없습니다: {exact_target_id}")
        arrival_candidates = [(0.0, exact_target_id)]
    else:
        arrival_candidates = []
        for node_id in incoming_nodes:
            node_lon, node_lat = coordinates[node_id]
            snap_distance = math.hypot(
                (node_lon - destination_lon) * lon_scale,
                (node_lat - destination_lat) * 111_195.0,
            )
            if snap_distance <= min(100.0, max_snap_distance_m):
                arrival_candidates.append((snap_distance, node_id))
        if not arrival_candidates:
            arrival_candidates = [(nearest_goal_snap_m, nearest_goal)]
    arrival_candidates.sort()
    arrival_nodes = {node_id for _, node_id in arrival_candidates}

    def heuristic(node_id: str) -> float:
        if not use_heuristic:
            return 0.0
        straight_distance = min(
            _haversine_m(coordinates[node_id], coordinates[arrival_node])
            for arrival_node in arrival_nodes
        )
        if cost_mode == "distance":
            return straight_distance
        return straight_distance / max_speed_mps

    serial = count()
    costs = {start: 0.0}
    came_from: dict[str, tuple[str, tuple[Any, ...]]] = {}
    frontier = [(heuristic(start), 0.0, next(serial), start)]
    expanded_nodes = 0
    goal = nearest_goal

    while frontier:
        _, current_cost, _, current = heapq.heappop(frontier)
        if current_cost > costs.get(current, math.inf):
            continue
        expanded_nodes += 1
        if current in arrival_nodes:
            goal = current
            break
        for edge in adjacency.get(current, ()):
            target, length_m, speed_mps, way_id, highway, road_name = edge
            edge_cost = length_m if cost_mode == "distance" else length_m / speed_mps
            candidate_cost = current_cost + edge_cost
            if candidate_cost >= costs.get(target, math.inf):
                continue
            costs[target] = candidate_cost
            came_from[target] = (current, edge)
            heapq.heappush(
                frontier,
                (
                    candidate_cost + heuristic(target),
                    candidate_cost,
                    next(serial),
                    target,
                ),
            )
    else:
        raise ValueError(
            "서울 도로 그래프에서 출발지와 목적지 사이 경로를 찾지 못했습니다. "
            f"가장 가까운 도로 노드: 출발 {start} ({start_snap_m:.0f}m), "
            f"도착 {nearest_goal} ({nearest_goal_snap_m:.0f}m)."
        )

    goal_snap_m = math.hypot(
        (coordinates[goal][0] - destination_lon) * lon_scale,
        (coordinates[goal][1] - destination_lat) * 111_195.0,
    )
    path_edges: list[tuple[Any, ...]] = []
    cursor = goal
    while cursor != start:
        previous, edge = came_from[cursor]
        path_edges.append(edge)
        cursor = previous
    path_edges.reverse()
    path_nodes = [start] + [edge[0] for edge in path_edges]
    distance_m = sum(edge[1] for edge in path_edges)
    duration_s = sum(edge[1] / edge[2] for edge in path_edges)
    geometry = [list(coordinates[node_id]) for node_id in path_nodes]

    steps: list[dict[str, Any]] = []
    last_way_id: int | None = None
    for edge in path_edges:
        _, length_m, _, way_id, _, road_name = edge
        if steps and last_way_id == way_id:
            steps[-1]["distance_m"] += length_m
            continue
        steps.append(
            {
                "maneuver": None,
                "road_name": road_name,
                "distance_m": length_m,
                "leg_index": 0,
            }
        )
        last_way_id = way_id
    for step in steps:
        step["distance_m"] = round(step["distance_m"], 2)

    route = {
        "route_id": "local_osm_astar",
        "candidate_source": "로컬 OpenStreetMap 도로 그래프 A*",
        "distance_m": round(distance_m, 2),
        "duration_s": round(duration_s, 2),
        "geometry": geometry,
        "steps": steps,
        "snap_origin_m": round(start_snap_m, 2),
        "snap_destination_m": round(goal_snap_m, 2),
        "snapped_origin_node_id": start,
        "snapped_destination_node_id": goal,
    }
    search = {
        "algorithm": "A*" if use_heuristic else "Dijkstra",
        "graph_source": "data/osm/seoul_drive_graph.json.gz",
        "heuristic": (
            ("직선거리" if cost_mode == "distance" else "직선거리 / 그래프 최대 추정 속도")
            if use_heuristic
            else "0 (Dijkstra 기준 탐색)"
        ),
        "graph_node_count": graph["node_count"],
        "graph_edge_count": graph["edge_count"],
        "expanded_nodes": expanded_nodes,
        "ranked_candidates": [
            {
                "route_id": route["route_id"],
                "rank": 1,
                "estimated_duration_s": route["duration_s"],
                "distance_m": route["distance_m"],
                "expanded_nodes": expanded_nodes,
                "candidate_duration_s": route["duration_s"],
            }
        ],
        "excluded_candidates": [],
        "objective": cost_mode,
        "search_cost": round(costs[goal], 3),
        "snap_origin_m": route["snap_origin_m"],
        "snap_destination_m": route["snap_destination_m"],
        "estimated_time_basis": "OSM maxspeed 또는 도로 유형별 기본 속도; 실시간 교통 미반영",
    }
    return route, search
