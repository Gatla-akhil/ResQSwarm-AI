from typing import Any, Dict, List
from sqlalchemy.orm import Session, joinedload
from app.integrations.ai.provider import explain_with_ai_or_fallback
from app.models.models import Vehicle
from app.schemas.agents import AgentDecisionOutput, AgentToolResult, EmergencySwarmState


async def run_fleet_agent(db: Session, state: EmergencySwarmState) -> AgentDecisionOutput:
    vehicles = db.query(Vehicle).options(joinedload(Vehicle.driver)).all()
    available: List[Dict[str, Any]] = []
    unavailable: List[Dict[str, Any]] = []

    for v in vehicles:
        info = {
            "vehicle_id": v.id,
            "vehicle_code": v.vehicle_code,
            "vehicle_type": v.vehicle_type,
            "max_cargo_kg": v.max_cargo_kg,
            "current_cargo_kg": v.current_cargo_kg,
            "available_capacity_kg": round(v.max_cargo_kg - v.current_cargo_kg, 2),
            "fuel_level_pct": v.fuel_level_pct,
            "status": v.status,
            "gps_source": v.gps_source,
            "latitude": v.current_lat,
            "longitude": v.current_lng,
            "driver_name": v.driver.name if v.driver else "Unassigned",
        }
        if v.status == "AVAILABLE" and v.fuel_level_pct >= 15.0:
            available.append(info)
        else:
            unavailable.append(info)

    total_capacity = round(sum(v["available_capacity_kg"] for v in available), 2)
    warnings = []
    if not available:
        warnings.append("No AVAILABLE vehicles with sufficient fuel found in fleet.")

    default_exp = (
        f"Fleet Management Agent inspected {len(vehicles)} vehicles: {len(available)} available "
        f"(total cargo capacity {total_capacity} kg), {len(unavailable)} busy or in maintenance."
    )
    ai_summary = await explain_with_ai_or_fallback(
        "Fleet Management Agent",
        {"available_count": len(available), "total_capacity_kg": total_capacity, "default_explanation": default_exp},
    )

    return AgentDecisionOutput(
        agent_name="FleetManagementAgent",
        status="COMPLETED",
        incident_id=state["incident_id"],
        summary=f"{len(available)}/{len(vehicles)} vehicles available ({total_capacity} kg capacity)",
        decision_explanation=ai_summary["explanation"],
        tool_results=[
            AgentToolResult(
                tool_name="inspect_fleet_telemetry",
                success=True,
                summary=f"Checked {len(vehicles)} fleet units (GPS sources preserved)",
                data={"available_count": len(available), "total_capacity_kg": total_capacity},
            )
        ],
        payload={
            "available_vehicles": available,
            "unavailable_vehicles": unavailable,
            "total_available_capacity_kg": total_capacity,
        },
        warnings=warnings,
    )
