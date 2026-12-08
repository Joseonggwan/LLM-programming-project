"""Load the compressed Seoul OSM graph and snap coordinates to road nodes."""

from __future__ import annotations

import gzip
import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any


DEFAULT_GRAPH_PATH = Path(__file__).parent / "osm" / "seoul_drive_graph.json.gz"
DEFAULT_SPEED_KPH = {
    "motorway": 90,
    "motorway_link": 60,
    "trunk": 70,
    "trunk_link": 50,
    "primary": 50,
    "primary_link": 40,
    "secondary": 40,
    "secondary_link": 35,
    "tertiary": 35,
    "tertiary_link": 30,
    "unclassified": 30,
    "residential": 30,
    "living_street": 15,
    "service": 15,
    "road": 30,
}
EARTH_RADIUS_M = 6_371_000.0


@lru_cache(maxsize=2)
def load_osm_graph(graph_path: str | Path | None = None) -> dict[str, Any]:
    """Load and compile the gzip JSON graph for repeated route searches."""
    path = Path(graph_path) if graph_path else DEFAULT_GRAPH_PATH
    if not path.is_file():
        raise FileNotFoundError(f"OSM 도로 그래프 파일을 찾을 수 없습니다: {path}")
    with gzip.open(path, "rt", encoding="utf-8") as graph_file:
        raw_graph = json.load(graph_file)

    coordinates = {
        node_id: (node["lon"], node["lat"])
        for node_id, node in raw_graph["nodes"].items()
    }
    adjacency: dict[str, list[tuple[Any, ...]]] = {}
    max_speed_mps = 1.0
    for edge in raw_graph["edges"]:
        highway = edge["highway"]
        speed_kph = edge["maxspeed_kph"] or DEFAULT_SPEED_KPH.get(highway, 30)
        speed_mps = max(1.0, float(speed_kph) / 3.6)
        adjacency.setdefault(edge["source"], []).append(
            (
                edge["target"],
                float(edge["length_m"]),
                speed_mps,
                edge["way_id"],
                highway,
                edge["name"],
            )
        )
        max_speed_mps = max(max_speed_mps, speed_mps)

    return {
        "coordinates": coordinates,
        "adjacency": adjacency,
        "node_count": raw_graph["node_count"],
        "edge_count": raw_graph["directed_edge_count"],
        "max_speed_mps": max_speed_mps,
    }


def nearest_osm_node(
    longitude: float, latitude: float, graph: dict[str, Any]
) -> tuple[str, float]:
    """Return the nearest road node and its approximate distance in metres."""
    lon_scale = 111_195.0 * math.cos(math.radians(latitude))
    lat_scale = 111_195.0
    best_node: str | None = None
    best_squared_distance = math.inf
    for node_id, (node_lon, node_lat) in graph["coordinates"].items():
        dx = (node_lon - longitude) * lon_scale
        dy = (node_lat - latitude) * lat_scale
        squared_distance = dx * dx + dy * dy
        if squared_distance < best_squared_distance:
            best_node = node_id
            best_squared_distance = squared_distance
    if best_node is None:
        raise ValueError("OSM 그래프에 도로 노드가 없습니다.")
    return best_node, math.sqrt(best_squared_distance)
