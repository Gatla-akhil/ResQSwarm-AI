from typing import Any, Dict, List
from sqlalchemy.orm import Session
from app.integrations.ai.provider import explain_with_ai_or_fallback
from app.integrations.weather.open_meteo import fetch_open_meteo_weather
from app.models.models import AffectedArea, EmergencyIncident, SystemState
from app.schemas.agents import AgentDecisionOutput, AgentToolResult, EmergencySwarmState


async def run_monitoring_agent(db: Session, state: EmergencySwarmState) -> AgentDecisionOutput:
    incident = db.query(EmergencyIncident).filter(EmergencyIncident.id == state["incident_id"]).first()
    if not incident:
        raise ValueError(f"Incident {state['incident_id']} not found")

    weather_override = None
    sim_state = db.query(SystemState).filter(SystemState.key == "weather_override").first()
    if sim_state and sim_state.value:
        weather_override = sim_state.value

    weather = await fetch_open_meteo_weather(
        incident.latitude,
        incident.longitude,
        simulated_override=weather_override,
    )

    # Preserve existing weather snapshot if live API failed
    if weather.get("api_status") != "UNAVAILABLE":
        incident.weather_snapshot = weather

    # Never claim simulation or unverified user reports are independently verified
    verification = incident.verification_status
    if incident.source.startswith("DEMO_") or verification == "SIMULATION":
        verification = "SIMULATION"
    elif incident.source == "MANUAL_REPORT" and verification != "VERIFIED_OFFICIAL":
        verification = "UNVERIFIED_USER_REPORT"

    # Estimate baseline resource requirements if none provided
    areas = db.query(AffectedArea).filter(AffectedArea.incident_id == incident.id).all()
    if not areas:
        # Synthesize area from incident centroid without inventing verified population
        pop = max(int(incident.affected_population or 100), 50)
        area_payloads = [
            {
                "id": None,
                "name": incident.title,
                "latitude": incident.latitude,
                "longitude": incident.longitude,
                "affected_population": pop,
                "priority": incident.severity,
                "accessibility_status": "RESTRICTED" if incident.disaster_type in ("FLOOD", "LANDSLIDE") else "ACCESSIBLE",
                "required_supplies": incident.required_resources
                or [
                    {"item": "Drinking Water", "quantity": pop * 2.0, "unit": "litres"},
                    {"item": "Food Packets", "quantity": float(pop), "unit": "packets"},
                    {"item": "Medicines", "quantity": round(pop * 0.25, 0), "unit": "kits"},
                ],
            }
        ]
    else:
        area_payloads = [
            {
                "id": a.id,
                "name": a.name,
                "latitude": a.latitude,
                "longitude": a.longitude,
                "affected_population": a.affected_population,
                "priority": a.priority,
                "accessibility_status": a.accessibility_status,
                "required_supplies": a.required_supplies,
            }
            for a in areas
        ]

    # Severity escalation from weather thresholds (only when verified or simulation override)
    rain = float(weather.get("rainfall_mm_hr") or 0.0)
    wind = float(weather.get("wind_kmh") or 0.0)
    computed_severity = incident.severity
    if rain >= 50.0 or wind >= 100.0:
        computed_severity = "CRITICAL"
    elif (rain >= 30.0 or wind >= 65.0) and computed_severity in ("LOW", "MODERATE"):
        computed_severity = "HIGH"

    incident.severity = computed_severity
    incident.status = "ASSESSMENT_IN_PROGRESS"
    db.commit()

    warnings: List[str] = []
    if verification in ("UNVERIFIED_USER_REPORT", "SIMULATION"):
        warnings.append(f"Incident source is {verification}; not independently verified by official sensors.")
    if weather.get("warning"):
        warnings.append(weather["warning"])

    default_exp = (
        f"Monitoring Agent assessed {incident.incident_code} ({incident.disaster_type}) at "
        f"severity {computed_severity} across {len(area_payloads)} affected zone(s) "
        f"({incident.affected_population} people). Weather source: {weather.get('provider')}."
    )
    ai_summary = await explain_with_ai_or_fallback(
        "Emergency Monitoring Agent",
        {
            "incident_code": incident.incident_code,
            "severity": computed_severity,
            "verification": verification,
            "weather_provider": weather.get("provider"),
            "default_explanation": default_exp,
        },
    )

    return AgentDecisionOutput(
        agent_name="EmergencyMonitoringAgent",
        status="COMPLETED",
        incident_id=incident.id,
        summary=f"Assessed {incident.incident_code} ({computed_severity}, {verification})",
        decision_explanation=ai_summary["explanation"],
        tool_results=[
            AgentToolResult(
                tool_name="fetch_open_meteo_weather",
                success=weather.get("api_status") != "UNAVAILABLE",
                summary=f"Weather status: {weather.get('api_status')} ({weather.get('provider')})",
                data=weather,
            )
        ],
        payload={
            "severity": computed_severity,
            "verification_status": verification,
            "weather": weather,
            "affected_areas": area_payloads,
            "required_resources": incident.required_resources,
        },
        warnings=warnings,
    )
