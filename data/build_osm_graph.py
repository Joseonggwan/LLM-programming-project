"""Extract a drivable directed graph from the Seoul OpenStreetMap PBF extract."""

from __future__ import annotations

import argparse
import gzip
import json
import math
from pathlib import Path
from typing import Any

import osmium


DEFAULT_PBF = Path(__file__).parent / "osm" / "seoul.osm.pbf"
DEFAULT_OUTPUT = Path(__file__).parent / "osm" / "seoul_drive_graph.json.gz"

DRIVABLE_HIGHWAYS = {
    "motorway",
    "motorway_link",
    "trunk",
    "trunk_link",
    "primary",
    "primary_link",
    "secondary",
    "secondary_link",
    "tertiary",
    "tertiary_link",
    "unclassified",
    "residential",
    "living_street",
    "service",
    "road",
}
DENIED = {"no", "private"}
EARTH_RADIUS_M = 6_371_000.0


def _tags(way: Any) -> dict[str, str]:
    return {tag.k: tag.v for tag in way.tags}


def _is_drivable(tags: dict[str, str]) -> bool:
    if tags.get("highway") not in DRIVABLE_HIGHWAYS:
        return False
    if tags.get("area") == "yes":
        return False
    for key in ("access", "vehicle", "motor_vehicle", "motorcar"):
        if tags.get(key, "").lower() in DENIED:
            return False
    return True


def _haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lon_a, lat_a = map(math.radians, a)
    lon_b, lat_b = map(math.radians, b)
    dlon, dlat = lon_b - lon_a, lat_b - lat_a
    hav = math.sin(dlat / 2) ** 2 + math.cos(lat_a) * math.cos(lat_b) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(hav)))


def _speed_kph(value: str | None) -> float | None:
    if not value:
        return None
    token = value.split(";")[0].strip().lower()
    try:
        speed = float(token.split()[0])
    except (ValueError, IndexError):
        return None
    if "mph" in token:
        speed *= 1.609344
    return speed if speed > 0 else None


class DrivableWays(osmium.SimpleHandler):
    def __init__(self) -> None:
        super().__init__()
        self.ways: list[dict[str, Any]] = []
        self.used_node_ids: set[int] = set()

    def way(self, way: Any) -> None:
        tags = _tags(way)
        if not _is_drivable(tags):
            return
        node_ids = [int(node.ref) for node in way.nodes]
        if len(node_ids) < 2:
            return
        self.used_node_ids.update(node_ids)
        self.ways.append({"id": int(way.id), "nodes": node_ids, "tags": tags})


class NodeLocations(osmium.SimpleHandler):
    def __init__(self, needed: set[int]) -> None:
        super().__init__()
        self.needed = needed
        self.coordinates: dict[int, tuple[float, float]] = {}

    def node(self, node: Any) -> None:
        node_id = int(node.id)
        if node_id not in self.needed or not node.location.valid():
            return
        self.coordinates[node_id] = (float(node.location.lon), float(node.location.lat))


def build_graph(pbf_path: Path) -> dict[str, Any]:
    ways_handler = DrivableWays()
    ways_handler.apply_file(str(pbf_path), locations=False)

    locations_handler = NodeLocations(ways_handler.used_node_ids)
    locations_handler.apply_file(str(pbf_path), locations=False)
    coordinates = locations_handler.coordinates

    nodes: dict[str, dict[str, float]] = {
        str(node_id): {"lon": lon, "lat": lat}
        for node_id, (lon, lat) in coordinates.items()
    }
    edges: list[dict[str, Any]] = []
    skipped_segments = 0

    for way in ways_handler.ways:
        tags = way["tags"]
        highway = tags["highway"]
        is_reverse_only = tags.get("oneway", "").lower() == "-1"
        is_oneway = (
            is_reverse_only
            or tags.get("oneway", "").lower() in {"yes", "true", "1"}
            or tags.get("junction") == "roundabout"
            or highway in {"motorway", "motorway_link"}
        )
        refs = way["nodes"]
        ordered_pairs = list(zip(refs, refs[1:]))
        if is_reverse_only:
            ordered_pairs = [(target, source) for source, target in reversed(ordered_pairs)]

        for source, target in ordered_pairs:
            if source not in coordinates or target not in coordinates:
                skipped_segments += 1
                continue
            length_m = _haversine_m(coordinates[source], coordinates[target])
            if length_m <= 0:
                continue
            edge = {
                "source": str(source),
                "target": str(target),
                "way_id": way["id"],
                "length_m": round(length_m, 2),
                "highway": highway,
                "name": tags.get("name"),
                "maxspeed_kph": _speed_kph(tags.get("maxspeed")),
            }
            edges.append(edge)
            if not is_oneway:
                edges.append({**edge, "source": str(target), "target": str(source)})

    return {
        "schema_version": 1,
        "source": "OpenStreetMap Seoul extract (tiles.osm.kr)",
        "attribution": "© OpenStreetMap contributors, ODbL 1.0",
        "coordinate_order": "WGS84 longitude, latitude",
        "routing_profile": "car; highway and access tags filtered; one-way direction applied",
        "node_count": len(nodes),
        "directed_edge_count": len(edges),
        "skipped_segments_missing_coordinates": skipped_segments,
        "nodes": nodes,
        "edges": edges,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_PBF, help="Input .osm.pbf file")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Output .json.gz graph")
    args = parser.parse_args()
    if not args.input.is_file():
        parser.error(f"OSM PBF not found: {args.input}")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    graph = build_graph(args.input)
    with gzip.open(args.output, "wt", encoding="utf-8") as output_file:
        json.dump(graph, output_file, ensure_ascii=False, separators=(",", ":"))
    print(
        f"Saved {args.output}: {graph['node_count']:,} nodes, "
        f"{graph['directed_edge_count']:,} directed edges; "
        f"{graph['skipped_segments_missing_coordinates']:,} segments skipped"
    )


if __name__ == "__main__":
    main()
