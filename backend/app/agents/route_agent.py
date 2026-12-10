from typing import Any, Dict, List
import uuid
from sqlalchemy.orm import Session
from app.integrations.ai.provider import explain_with_ai_or_fallback
from app.integrations.routing.osrm import compute_safe_route
from app.models.models import ReliefCentre, RoadRestriction, Warehouse
from app.schemas.agents import AgentDecisionOutput, AgentToolResult, EmergencySwarmState


async def run_route_agent(db: Session, state: EmergencySwarmState) -> AgentDecisionOutput:
    warehouses = db.query(Warehouse).filter(Warehouse.status != "OFFLINE").all()
    relief_centres = db.query(ReliefCentre).all()
    restrictions = [
        {
            "id": r.id,
            "name": r.name,
            "restriction_type": r.restriction_type,
            "geometry_geojson": r.geometry_geojson,
            "center_lat": r.center_lat,
            "center_lng": r.center_lng,
            "radius_km": r.radius_km,
            "severity": r.severity,
            "is_active": r.is_active,
        }
        for r in db.query(RoadRestriction).filter(RoadRestriction.is_active == True).all()  # noqa: E712
    ]

    areas = state.get("affected_areas", [])
    avail_vehicles = state.get("fleet_report", {}).get("available_vehicles", [])
    primary_vtype = avail_vehicles[0]["vehicle_type"] if avail_vehicles else "TRUCK"

    calculated_routes: List[Dict[str, Any]] = []
    warnings: List[str] = []

    # Calculate feasible routes from warehouses to nearest relief centres for each affected area
    targets: List[Dict[str, Any]] = []
    for area in areas:
        targets.append({
            "name": area["name"],
            "lat": float(area["latitude"]),
            "lng": float(area["longitude"]),
            "accessibility": area.get("accessibility_status", "ACCESSIBLE"),
        })
    if not targets and relief_centres:
        for rc in relief_centres[:3]:
            targets.append({"name": rc.name, "lat": rc.latitude, "lng": rc.longitude, "accessibility": "ACCESSIBLE"})

    for wh in warehouses[:2]:
        for tgt in targets:
            vtype = "BOAT" if (tgt["accessibility"] == "RESTRICTED" and any(v["vehicle_type"] == "BOAT" for v in avail_vehicles)) else primary_vtype
            res = await compute_safe_route(
                (wh.latitude, wh.longitude),
                (tgt["lat"], tgt["lng"]),
                restrictions=restrictions,
                vehicle_type=vtype,
            )
            if res.get("warning"):
                warnings.append(res["warning"])
            calculated_routes.append({
                "route_code": f"RTE-{uuid.uuid4().hex[:8].upper()}",
                "warehouse_id": wh.id,
                "warehouse_name": wh.name,
                "target_name": tgt["name"],
                "origin_lat": wh.latitude,
                "origin_lng": wh.longitude,
                "dest_lat": tgt["lat"],
                "dest_lng": tgt["lng"],
                "vehicle_type_checked": vtype,
                **res,
            })

    unverified_count = sum(1 for r in calculated_routes if r["safety_status"] in ("UNVERIFIED", "BLOCKED"))
    avoided_count = sum(len(r.get("avoided_zones", [])) for r in calculated_routes)

    default_exp = (
        f"Route Optimisation Agent evaluated {len(calculated_routes)} corridor(s) against {len(restrictions)} "
        f"active hazard zone(s). Avoided {avoided_count} restricted segment(s); "
        f"{unverified_count} route(s) flagged for mandatory human safety approval."
    )
    ai_summary = await explain_with_ai_or_fallback(
        "Route Optimisation Agent",
        {"route_count": len(calculated_routes), "avoided_count": avoided_count, "unverified_count": unverified_count, "default_explanation": default_exp},
    )

    return AgentDecisionOutput(
        agent_name="RouteOptimisationAgent",
        status="COMPLETED",
        incident_id=state["incident_id"],
        summary=f"Calculated {len(calculated_routes)} routes ({avoided_count} hazard detours, {unverified_count} require approval)",
        decision_explanation=ai_summary["explanation"],
        tool_results=[
            AgentToolResult(
                tool_name="compute_safe_route",
                success=True,
                summary=f"Evaluated {len(calculated_routes)} routes avoiding {len(restrictions)} restricted zones",
                data={"route_count": len(calculated_routes), "avoided_zones": avoided_count},
            )
        ],
        payload={
            "routes": calculated_routes,
            "active_restrictions_count": len(restrictions),
            "unverified_routes_count": unverified_count,
        },
        warnings=list(dict.fromkeys(warnings)),
    )
