"""Place geocoding and live OSRM route lookup for the Streamlit demo."""

from __future__ import annotations

import json
import os
import ssl
import threading
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import certifi


GEOCODER_BASE_URL = os.getenv(
    "GEOCODER_BASE_URL", "https://nominatim.openstreetmap.org"
).rstrip("/")
OSRM_BASE_URL = os.getenv(
    "OSRM_BASE_URL", "https://router.project-osrm.org"
).rstrip("/")
APP_USER_AGENT = os.getenv(
    "ROUTE_APP_USER_AGENT", "ai-route-planning-agent/0.1"
)
HTTP_TIMEOUT_SECONDS = 20

_geocode_lock = threading.Lock()
_last_geocode_request_at = 0.0


class RouteLookupError(RuntimeError):
    """Raised when a geocoding or routing service cannot return usable data."""


def _get_json(url: str) -> Any:
    request = Request(
        url,
        headers={
            "User-Agent": APP_USER_AGENT,
            "Accept": "application/json",
        },
    )
    try:
        # Use certifi's maintained CA bundle. Some Python/macOS installations
        # do not have a correctly configured system CA path, which otherwise
        # makes HTTPS requests to Nominatim and OSRM fail certificate checks.
        tls_context = ssl.create_default_context(cafile=certifi.where())
        with urlopen(
            request, timeout=HTTP_TIMEOUT_SECONDS, context=tls_context
        ) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise RouteLookupError(
            f"경로 서비스가 HTTP {exc.code} 응답을 반환했습니다."
        ) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise RouteLookupError(
            "경로 서비스에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요."
        ) from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RouteLookupError("경로 서비스 응답을 읽을 수 없습니다.") from exc


def geocode_place(
    query: str, base_url: str | None = None
) -> list[dict[str, Any]]:
    """Return up to five matching places for an explicit user search.

    This function is intended to be called only after form submission (never
    for autocomplete). Calls to the public Nominatim instance are serialized
    and spaced at least one second apart.
    """
    global _last_geocode_request_at

    normalized_query = query.strip()
    if not normalized_query:
        raise RouteLookupError("출발지와 목적지를 입력해 주세요.")

    params = urlencode(
        {
            "q": normalized_query,
            "format": "jsonv2",
            "limit": 5,
            "addressdetails": 0,
            "accept-language": "ko",
        }
    )
    geocoder_url = (base_url or GEOCODER_BASE_URL).rstrip("/")
    url = f"{geocoder_url}/search?{params}"

    with _geocode_lock:
        delay = 1.05 - (time.monotonic() - _last_geocode_request_at)
        if delay > 0:
            time.sleep(delay)
        try:
            results = _get_json(url)
        finally:
            _last_geocode_request_at = time.monotonic()

    if not isinstance(results, list):
        raise RouteLookupError("장소 검색 응답 형식이 올바르지 않습니다.")

    places = []
    for result in results:
        try:
            places.append(
                {
                    "label": result["display_name"],
                    "latitude": float(result["lat"]),
                    "longitude": float(result["lon"]),
                }
            )
        except (KeyError, TypeError, ValueError):
            continue
    return places


def fetch_routes(
    origin: dict[str, Any],
    destination: dict[str, Any],
    base_url: str | None = None,
) -> list[dict[str, Any]]:
    """Fetch OSRM driving route candidates and normalize their plan fields."""
    coordinates = "{:.6f},{:.6f};{:.6f},{:.6f}".format(
        origin["longitude"],
        origin["latitude"],
        destination["longitude"],
        destination["latitude"],
    )
    params = urlencode(
        {
            "alternatives": "true",
            "steps": "true",
            "overview": "full",
            "geometries": "geojson",
        }
    )
    routing_url = (base_url or OSRM_BASE_URL).rstrip("/")
    url = f"{routing_url}/route/v1/driving/{coordinates}?{params}"
    response = _get_json(url)

    if not isinstance(response, dict):
        raise RouteLookupError("OSRM 응답 형식이 올바르지 않습니다.")
    if response.get("code") != "Ok":
        if response.get("code") == "NoRoute":
            raise RouteLookupError("두 장소 사이에서 주행 경로를 찾지 못했습니다.")
        raise RouteLookupError("OSRM이 경로를 반환하지 않았습니다.")

    routes = response.get("routes")
    if not isinstance(routes, list) or not routes:
        raise RouteLookupError("OSRM 응답에 경로 후보가 없습니다.")

    normalized_routes = []
    for route_index, route in enumerate(routes, start=1):
        steps = []
        for leg_index, leg in enumerate(route.get("legs", [])):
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

        normalized_routes.append(
            {
                "route_id": f"route_{route_index}",
                "candidate_source": "실시간 OSRM 경로 조회",
                "distance_m": route["distance"],
                "duration_s": route["duration"],
                "geometry": route.get("geometry", {}).get("coordinates", []),
                "steps": steps,
            }
        )

    return normalized_routes
