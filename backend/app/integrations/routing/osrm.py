from abc import ABC, abstractmethod
import asyncio
from datetime import datetime, timezone
import math
from typing import Any, Dict, List, Optional, Tuple
import httpx
from shapely.geometry import LineString, Point, shape
from app.core.config import get_settings
from app.database.session import haversine_km

settings = get_settings()


class RoutingStatus:
    last_success_at: Optional[str] = None
    last_error: Optional[str] = None
    status: str = "NOT_CHECKED"


routing_status = RoutingStatus()


class BaseRoutingProvider(ABC):
    @abstractmethod
    async def calculate(
        self,
        origin: Tuple[float, float],
        dest: Tuple[float, float],
        waypoints: Optional[List[Tuple[float, float]]] = None,
    ) -> Dict[str, Any]:
        pass


class OSRMRoutingProvider(BaseRoutingProvider):
    MIRROR_BASES = [
        settings.OSRM_BASE_URL.rstrip("/"),
        "https://routing.openstreetmap.de/routed-car",
    ]

    async def calculate(
        self,
        origin: Tuple[float, float],
        dest: Tuple[float, float],
        waypoints: Optional[List[Tuple[float, float]]] = None,
    ) -> Dict[str, Any]:
        pts = [origin] + (waypoints or []) + [dest]
        coords_str = ";".join(f"{lng:.6f},{lat:.6f}" for lat, lng in pts)
        params = {
            "overview": "full",
            "geometries": "geojson",
            "alternatives": "true" if not waypoints else "false",
        }

        last_exc: Optional[Exception] = None
        data = None
        used_provider = "osrm"

        for base_url in self.MIRROR_BASES:
            url = f"{base_url}/route/v1/driving/{coords_str}"
            for attempt in range(2):
                try:
                    async with httpx.AsyncClient(
                        timeout=10.0,
                        follow_redirects=True,
                        headers={"User-Agent": "ResQSwarmAI/1.0"},
                    ) as client:
                        resp = await client.get(url, params=params)
                        resp.raise_for_status()
                        data = resp.json()
                    if data.get("routes"):
                        used_provider = "osrm" if "project-osrm" in base_url else "osrm_mirror"
                        break
                except Exception as exc:
                    last_exc = exc
                    if attempt == 0:
                        await asyncio.sleep(0.3)
            if data and data.get("routes"):
                break

        routes = (data or {}).get("routes") or []
        if not routes:
            raise RuntimeError(f"OSRM returned no feasible routes ({last_exc})")

        routing_status.last_success_at = datetime.now(timezone.utc).isoformat()
        routing_status.last_error = None
        routing_status.status = "CONNECTED"

        parsed_routes = []
        for idx, r in enumerate(routes):
            parsed_routes.append({
                "index": idx,
                "distance_km": round(float(r["distance"]) / 1000.0, 2),
                "duration_minutes": round(float(r["duration"]) / 60.0, 1),
                "geometry": r["geometry"],
                "provider": used_provider,
            })
        return {"primary": parsed_routes[0], "alternatives": parsed_routes[1:]}


class CustomProductionRoutingProvider(BaseRoutingProvider):
    """Adapter for commercial/government production routing engines (e.g. Mapbox, HERE, Google, private OSRM)."""

    async def calculate(
        self,
        origin: Tuple[float, float],
        dest: Tuple[float, float],
        waypoints: Optional[List[Tuple[float, float]]] = None,
    ) -> Dict[str, Any]:
        if not settings.CUSTOM_ROUTING_URL:
            raise RuntimeError("CUSTOM_ROUTING_URL is not configured")
        headers = {}
        if settings.CUSTOM_ROUTING_API_KEY:
            headers["Authorization"] = f"Bearer {settings.CUSTOM_ROUTING_API_KEY}"
        payload = {
            "origin": {"lat": origin[0], "lng": origin[1]},
            "destination": {"lat": dest[0], "lng": dest[1]},
            "waypoints": [{"lat": w[0], "lng": w[1]} for w in (waypoints or [])],
        }
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            resp = await client.post(settings.CUSTOM_ROUTING_URL, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        routing_status.last_success_at = datetime.now(timezone.utc).isoformat()
        routing_status.last_error = None
        routing_status.status = "CONNECTED"
        return data


def _build_corridor_geometry(
    origin: Tuple[float, float],
    dest: Tuple[float, float],
    waypoints: Optional[List[Tuple[float, float]]] = None,
    speed_kmh: float = 35.0,
) -> Dict[str, Any]:
    pts = [origin] + (waypoints or []) + [dest]
    coords = [[lng, lat] for lat, lng in pts]
    dist_km = sum(haversine_km(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]) for i in range(len(pts) - 1))
    road_dist = round(dist_km * 1.25, 2)
    duration_min = round((road_dist / max(speed_kmh, 5.0)) * 60.0, 1)
    return {
        "distance_km": road_dist,
        "duration_minutes": duration_min,
        "geometry": {"type": "LineString", "coordinates": coords},
        "provider": "geometric_fallback",
    }


def check_route_restrictions(
    geometry_geojson: Dict[str, Any],
    restrictions: List[Dict[str, Any]],
    vehicle_type: str = "TRUCK",
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Returns (violated_hazards, active_corridors).
    Boats can traverse FLOODED_ROAD zones unless BLOCKED_BRIDGE / RESTRICTED_AREA.
    """
    coords = geometry_geojson.get("coordinates") or []
    if len(coords) < 2:
        return [], []

    line = LineString([(c[0], c[1]) for c in coords])
    violated = []
    corridors = []

    for r in restrictions:
        if not r.get("is_active", True):
            continue
        rtype = r.get("restriction_type", "")
        if rtype == "RELIEF_CORRIDOR":
            corridors.append(r)
            continue
        if vehicle_type == "BOAT" and rtype == "FLOODED_ROAD":
            continue

        if r.get("geometry_geojson"):
            try:
                zone_geom = shape(r["geometry_geojson"])
            except Exception:
                zone_geom = Point(r["center_lng"], r["center_lat"]).buffer(r.get("radius_km", 1.0) / 111.0)
        else:
            zone_geom = Point(r["center_lng"], r["center_lat"]).buffer(r.get("radius_km", 1.0) / 111.0)

        if line.intersects(zone_geom):
            violated.append(r)

    return violated, corridors


def _compute_detour_waypoint(
    origin: Tuple[float, float],
    dest: Tuple[float, float],
    hazard: Dict[str, Any],
) -> Tuple[float, float]:
    h_lat = float(hazard["center_lat"])
    h_lng = float(hazard["center_lng"])
    radius_deg = (float(hazard.get("radius_km", 1.5)) + 1.2) / 111.0

    dx = dest[1] - origin[1]
    dy = dest[0] - origin[0]
    norm = math.hypot(dx, dy) or 1.0
    px = -dy / norm
    py = dx / norm
    return (round(h_lat + py * radius_deg, 6), round(h_lng + px * radius_deg, 6))


async def compute_safe_route(
    origin: Tuple[float, float],
    dest: Tuple[float, float],
    restrictions: List[Dict[str, Any]],
    vehicle_type: str = "TRUCK",
) -> Dict[str, Any]:
    provider: BaseRoutingProvider = (
        CustomProductionRoutingProvider()
        if settings.ROUTING_PROVIDER.lower() == "custom" and settings.CUSTOM_ROUTING_URL
        else OSRMRoutingProvider()
    )

    osrm_ok = True
    try:
        res = await provider.calculate(origin, dest)
        primary = res["primary"]
        alternatives = res.get("alternatives", [])
    except Exception as exc:
        osrm_ok = False
        routing_status.last_error = str(exc)
        routing_status.status = "UNAVAILABLE"
        speed = 20.0 if vehicle_type == "BOAT" else 35.0
        primary = _build_corridor_geometry(origin, dest, speed_kmh=speed)
        alternatives = []

    violated, corridors = check_route_restrictions(primary["geometry"], restrictions, vehicle_type)
    avoided_zones: List[Dict[str, Any]] = []

    if violated:
        clean_alt = None
        for alt in alternatives:
            v_alt, _ = check_route_restrictions(alt["geometry"], restrictions, vehicle_type)
            if not v_alt:
                clean_alt = alt
                break

        if clean_alt:
            avoided_zones = [{"id": z.get("id"), "name": z.get("name"), "type": z.get("restriction_type")} for z in violated]
            alternatives = [primary] + [a for a in alternatives if a is not clean_alt]
            primary = clean_alt
            violated = []
        else:
            detour_wp = _compute_detour_waypoint(origin, dest, violated[0])
            try:
                if osrm_ok:
                    detour_res = await provider.calculate(origin, dest, waypoints=[detour_wp])
                    detour_route = detour_res["primary"]
                else:
                    detour_route = _build_corridor_geometry(origin, dest, waypoints=[detour_wp])
            except Exception:
                detour_route = _build_corridor_geometry(origin, dest, waypoints=[detour_wp])

            v_detour, _ = check_route_restrictions(detour_route["geometry"], restrictions, vehicle_type)
            alternatives = [primary] + alternatives
            avoided_zones = [{"id": z.get("id"), "name": z.get("name"), "type": z.get("restriction_type")} for z in violated]
            primary = detour_route
            violated = v_detour

    if violated:
        safety_status = "BLOCKED"
        requires_human_approval = True
    elif not osrm_ok:
        safety_status = "UNVERIFIED"
        requires_human_approval = True
    elif avoided_zones:
        safety_status = "RESTRICTED_AVOIDED"
        requires_human_approval = False
    else:
        safety_status = "UNVERIFIED"
        requires_human_approval = True

    return {
        "distance_km": primary["distance_km"],
        "duration_minutes": primary["duration_minutes"],
        "polyline_geojson": primary["geometry"],
        "provider": primary["provider"],
        "safety_status": safety_status,
        "avoided_zones": avoided_zones,
        "alternative_routes": alternatives[:2],
        "corridors_available": [{"id": c.get("id"), "name": c.get("name")} for c in corridors],
        "requires_human_approval": requires_human_approval,
        "osrm_connected": osrm_ok,
        "warning": None if osrm_ok else f"Routing provider unreachable ({routing_status.last_error}); fallback route is UNVERIFIED and requires human approval.",
    }
