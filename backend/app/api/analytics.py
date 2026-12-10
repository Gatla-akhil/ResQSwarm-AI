from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.core.permissions import get_current_user, record_audit_log, require_permission
from app.database.seed import seed_scenario
from app.database.session import get_db
from app.integrations.ai.provider import ai_status
from app.integrations.gps.simulator import SimulatedGPSProvider
from app.integrations.routing.osrm import routing_status
from app.integrations.weather.open_meteo import weather_status
from app.models.models import (
    Approval,
    DeliveryOrder,
    EmergencyIncident,
    InventoryItem,
    InventoryTransaction,
    Notification,
    ReliefCentre,
    SystemState,
    User,
    Vehicle,
)
from app.services.translation_service import (
    SUPPORTED_LANGUAGES,
    build_canonical_relief_message,
    render_canonical_message_in_language,
    translate_with_fallback,
)
from app.services.websocket_manager import ws_manager

router = APIRouter(prefix="/api/analytics", tags=["Analytics, Comms & Simulation"])
settings = get_settings()
gps_simulator = SimulatedGPSProvider()


class SendNotificationRequest(BaseModel):
    incident_id: Optional[int] = None
    relief_centre_id: Optional[int] = None
    target_language: str = "en"
    custom_note: Optional[str] = None


class TranslatePreviewRequest(BaseModel):
    text: str
    source_language: str = "en"
    target_language: str = "hi"
    simulate_failure: bool = False


class SimulationControlRequest(BaseModel):
    action: str = Field(pattern="^(START_SCENARIO|PAUSE|RESUME|RESET|TICK_GPS|OVERRIDE_WEATHER)$")
    scenario: Optional[str] = None
    weather_override: Optional[Dict[str, Any]] = None


class ModeSwitchRequest(BaseModel):
    mode: str = Field(pattern="^(demo|live|DEMO|LIVE)$")


def get_effective_mode(db: Session) -> str:
    mode_row = db.query(SystemState).filter(SystemState.key == "app_mode").first()
    if mode_row and isinstance(mode_row.value, dict) and mode_row.value.get("mode"):
        return str(mode_row.value["mode"]).lower()
    return settings.APP_MODE.lower()


@router.get("/overview")
def get_overview_analytics(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("analytics:read")),
):
    incidents = db.query(EmergencyIncident).all()
    inv_items = db.query(InventoryItem).all()
    vehicles = db.query(Vehicle).all()
    deliveries = db.query(DeliveryOrder).all()
    approvals = db.query(Approval).all()
    txs = db.query(InventoryTransaction).all()

    active_incidents = [i for i in incidents if i.status not in ("RESOLVED", "CLOSED")]
    total_affected = sum(i.affected_population for i in active_incidents)
    total_available_inv = round(sum(i.quantity_available for i in inv_items), 1)
    critical_shortages = [i for i in inv_items if i.quantity_available <= i.min_threshold]
    avail_vehicles = [v for v in vehicles if v.status == "AVAILABLE"]
    in_progress_dlv = [d for d in deliveries if d.status in ("DISPATCHED", "IN_TRANSIT")]
    completed_dlv = [d for d in deliveries if d.status in ("DELIVERED", "CONFIRMED")]
    pending_approvals = [a for a in approvals if a.status == "PENDING"]

    # Charts data from live DB
    sev_counts = {"CRITICAL": 0, "HIGH": 0, "MODERATE": 0, "LOW": 0}
    for i in incidents:
        sev_counts[i.severity] = sev_counts.get(i.severity, 0) + 1

    stock_chart = [
        {
            "item": i.item_name,
            "available": i.quantity_available,
            "reserved": i.quantity_reserved,
            "threshold": i.min_threshold,
        }
        for i in inv_items[:10]
    ]

    veh_status_counts: Dict[str, int] = {}
    for v in vehicles:
        veh_status_counts[v.status] = veh_status_counts.get(v.status, 0) + 1

    dlv_total = len(deliveries)
    completion_rate = round((len(completed_dlv) / dlv_total) * 100.0, 1) if dlv_total else 0.0

    # Resource consumption from inventory transactions
    consumed_by_type: Dict[str, float] = {}
    for t in txs:
        consumed_by_type[t.transaction_type] = round(consumed_by_type.get(t.transaction_type, 0.0) + t.quantity, 1)

    sim_row = db.query(SystemState).filter(SystemState.key == "simulation").first()
    eff_mode = get_effective_mode(db)

    return {
        "mode": eff_mode.upper(),
        "is_demo_mode": eff_mode == "demo",
        "simulation": sim_row.value if sim_row else {"active_scenario": "FLOOD_HYDERABAD", "status": "RUNNING", "tick": 0},
        "kpis": {
            "active_emergencies": len(active_incidents),
            "total_affected_population": total_affected,
            "available_inventory_units": total_available_inv,
            "critical_shortages": len(critical_shortages),
            "available_vehicles": len(avail_vehicles),
            "total_vehicles": len(vehicles),
            "deliveries_in_progress": len(in_progress_dlv),
            "completed_deliveries": len(completed_dlv),
            "pending_approvals": len(pending_approvals),
            "delivery_completion_rate_pct": completion_rate,
        },
        "charts": {
            "incidents_by_severity": [{"name": k, "value": v} for k, v in sev_counts.items()],
            "inventory_vs_threshold": stock_chart,
            "vehicle_utilization": [{"status": k, "count": v} for k, v in veh_status_counts.items()],
            "transaction_breakdown": [{"type": k, "quantity": v} for k, v in consumed_by_type.items()],
        },
        "integrations": {
            "weather": {"provider": "Open-Meteo", "status": weather_status.status, "last_success_at": weather_status.last_success_at, "last_error": weather_status.last_error},
            "routing": {"provider": settings.ROUTING_PROVIDER.upper(), "status": routing_status.status, "last_success_at": routing_status.last_success_at, "last_error": routing_status.last_error},
            "ai": {"provider": ai_status.provider, "last_success_at": ai_status.last_success_at, "last_error": ai_status.last_error},
            "gps": {"provider": settings.GPS_PROVIDER.upper(), "is_simulated": settings.GPS_PROVIDER == "simulator"},
        },
    }


@router.get("/communications")
def list_communications(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("communications:read")),
):
    rows = db.query(Notification).order_by(Notification.created_at.desc()).limit(50).all()
    return {
        "supported_languages": SUPPORTED_LANGUAGES,
        "notifications": [
            {
                "id": n.id,
                "incident_id": n.incident_id,
                "relief_centre_id": n.relief_centre_id,
                "recipient_role": n.recipient_role,
                "channel": n.channel,
                "canonical_message": n.canonical_message,
                "translations": n.translations,
                "source_language": n.source_language,
                "target_language": n.target_language,
                "status": n.status,
                "created_at": n.created_at.isoformat() if n.created_at else None,
            }
            for n in rows
        ],
    }


@router.post("/communications/send", status_code=201)
async def send_multilingual_notification(
    payload: SendNotificationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("communications:write")),
):
    inc = db.query(EmergencyIncident).filter(EmergencyIncident.id == payload.incident_id).first() if payload.incident_id else db.query(EmergencyIncident).first()
    rc = db.query(ReliefCentre).filter(ReliefCentre.id == payload.relief_centre_id).first() if payload.relief_centre_id else db.query(ReliefCentre).first()
    if not inc or not rc:
        raise HTTPException(status_code=404, detail="Incident or Relief Centre not found")

    canonical = build_canonical_relief_message(
        incident_code=inc.incident_code,
        title=inc.title,
        severity=inc.severity,
        location_name=rc.name,
        latitude=rc.latitude,
        longitude=rc.longitude,
        supplies=inc.required_resources or [],
        medical_note=payload.custom_note or "Prioritize clean drinking water, ORS packets, and emergency medical triage.",
    )
    translations = {
        code: render_canonical_message_in_language(canonical, code)
        for code in SUPPORTED_LANGUAGES
    }
    target = payload.target_language if payload.target_language in SUPPORTED_LANGUAGES else "en"
    notif = Notification(
        incident_id=inc.id,
        relief_centre_id=rc.id,
        recipient_role="RELIEF_CENTRE",
        channel="DASHBOARD",
        canonical_message=canonical,
        translations=translations,
        source_language="en",
        target_language=target,
        status="SENT",
    )
    db.add(notif)
    db.commit()
    db.refresh(notif)
    await ws_manager.broadcast("notification_sent", {"id": notif.id, "target_language": target})
    return {"id": notif.id, "canonical_message": canonical, "translations": translations}


@router.post("/communications/translate")
async def preview_translation(
    payload: TranslatePreviewRequest,
    current_user: User = Depends(get_current_user),
):
    return await translate_with_fallback(
        payload.text,
        payload.source_language,
        payload.target_language,
        simulate_failure=payload.simulate_failure,
    )


@router.get("/simulation")
def get_simulation_state(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    sim_row = db.query(SystemState).filter(SystemState.key == "simulation").first()
    weather_row = db.query(SystemState).filter(SystemState.key == "weather_override").first()
    eff_mode = get_effective_mode(db)
    return {
        "mode": eff_mode,
        "is_demo_mode": eff_mode == "demo",
        "simulation": sim_row.value if sim_row else {"active_scenario": "FLOOD_HYDERABAD", "status": "RUNNING", "tick": 0},
        "weather_override": weather_row.value if weather_row else None,
    }


@router.post("/mode")
async def switch_runtime_mode(
    payload: ModeSwitchRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("simulation:control")),
):
    new_mode = payload.mode.lower()
    row = db.query(SystemState).filter(SystemState.key == "app_mode").first()
    if row:
        row.value = {"mode": new_mode}
    else:
        db.add(SystemState(key="app_mode", value={"mode": new_mode}))
    record_audit_log(
        db,
        user=current_user,
        action="APP_MODE_CHANGED",
        resource_type="system",
        details={"mode": new_mode},
        request=request,
    )
    db.commit()
    await ws_manager.broadcast("mode_changed", {"mode": new_mode})
    return {"mode": new_mode.upper(), "is_demo_mode": new_mode == "demo"}


@router.post("/simulation/control")
async def control_simulation(
    payload: SimulationControlRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("simulation:control")),
):
    sim_row = db.query(SystemState).filter(SystemState.key == "simulation").first()
    sim_val = dict(sim_row.value) if sim_row else {"active_scenario": "FLOOD_HYDERABAD", "status": "RUNNING", "tick": 0}

    if payload.action in ("START_SCENARIO", "RESET"):
        scenario_name = (payload.scenario or sim_val.get("active_scenario") or "FLOOD_HYDERABAD").upper()
        # Clear weather override on reset
        db.query(SystemState).filter(SystemState.key == "weather_override").delete()
        res = seed_scenario(db, scenario_name)
        record_audit_log(db, user=current_user, action=f"SIMULATION_{payload.action}", resource_type="simulation", details=res, request=request)
        db.commit()
        await ws_manager.broadcast("simulation_reset", res)
        return {"ok": True, **res}

    if payload.action == "PAUSE":
        sim_val["status"] = "PAUSED"
    elif payload.action == "RESUME":
        sim_val["status"] = "RUNNING"
    elif payload.action == "TICK_GPS":
        if sim_val.get("status") == "PAUSED":
            return {"ok": False, "message": "Simulation is paused", "updates": []}
        updates = gps_simulator.step_vehicles(db)
        sim_val["tick"] = int(sim_val.get("tick", 0)) + 1
        if sim_row:
            sim_row.value = sim_val
        else:
            db.add(SystemState(key="simulation", value=sim_val))
        db.commit()
        if updates:
            await ws_manager.broadcast("gps_update", updates)
        return {"ok": True, "tick": sim_val["tick"], "updates": updates}
    elif payload.action == "OVERRIDE_WEATHER":
        w_row = db.query(SystemState).filter(SystemState.key == "weather_override").first()
        if payload.weather_override:
            if w_row:
                w_row.value = payload.weather_override
            else:
                db.add(SystemState(key="weather_override", value=payload.weather_override))
        else:
            db.query(SystemState).filter(SystemState.key == "weather_override").delete()
        db.commit()
        return {"ok": True, "weather_override": payload.weather_override}

    if sim_row:
        sim_row.value = sim_val
    else:
        db.add(SystemState(key="simulation", value=sim_val))
    db.commit()
    await ws_manager.broadcast("simulation_state", sim_val)
    return {"ok": True, "simulation": sim_val}
