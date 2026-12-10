from typing import Any, Dict, List, Optional
import uuid
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload
from app.core.permissions import get_current_user, record_audit_log, require_permission
from app.database.session import get_db
from app.integrations.maps.nominatim import reverse_geocode
from app.integrations.weather.open_meteo import (
    fetch_live_usgs_earthquakes,
    fetch_open_meteo_weather,
    weather_status,
)
from app.models.models import AffectedArea, EmergencyIncident, ReliefCentre, SystemState, User
from app.services.translation_service import translate_with_fallback
from app.services.websocket_manager import ws_manager

router = APIRouter(prefix="/api/incidents", tags=["Emergency Incidents"])


class AreaIn(BaseModel):
    name: str
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    radius_km: float = Field(default=3.0, gt=0)
    affected_population: int = Field(default=100, ge=0)
    priority: str = "HIGH"
    required_supplies: List[Dict[str, Any]] = Field(default_factory=list)
    accessibility_status: str = "ACCESSIBLE"


class IncidentCreate(BaseModel):
    title: str = Field(min_length=3, max_length=255)
    description: Optional[str] = None
    disaster_type: str = "FLOOD"
    severity: str = "HIGH"
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    affected_population: int = Field(default=100, ge=0)
    source: str = "MANUAL_REPORT"
    language: str = "en"
    required_resources: List[Dict[str, Any]] = Field(default_factory=list)
    affected_areas: List[AreaIn] = Field(default_factory=list)


class IncidentPatch(BaseModel):
    severity: Optional[str] = None
    status: Optional[str] = None
    affected_population: Optional[int] = Field(default=None, ge=0)


def _serialize_incident(inc: EmergencyIncident) -> Dict[str, Any]:
    return {
        "id": inc.id,
        "incident_code": inc.incident_code,
        "title": inc.title,
        "description": inc.description,
        "disaster_type": inc.disaster_type,
        "severity": inc.severity,
        "status": inc.status,
        "latitude": inc.latitude,
        "longitude": inc.longitude,
        "affected_population": inc.affected_population,
        "verification_status": inc.verification_status,
        "source": inc.source,
        "scenario_tag": inc.scenario_tag,
        "weather_snapshot": inc.weather_snapshot,
        "required_resources": inc.required_resources,
        "created_at": inc.created_at.isoformat() if inc.created_at else None,
        "updated_at": inc.updated_at.isoformat() if inc.updated_at else None,
        "affected_areas": [
            {
                "id": a.id,
                "name": a.name,
                "latitude": a.latitude,
                "longitude": a.longitude,
                "radius_km": a.radius_km,
                "affected_population": a.affected_population,
                "priority": a.priority,
                "required_supplies": a.required_supplies,
                "accessibility_status": a.accessibility_status,
            }
            for a in inc.affected_areas
        ],
    }


@router.get("")
def list_incidents(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("incidents:read")),
):
    items = (
        db.query(EmergencyIncident)
        .options(joinedload(EmergencyIncident.affected_areas))
        .order_by(EmergencyIncident.created_at.desc())
        .all()
    )
    return [_serialize_incident(i) for i in items]


@router.get("/relief-centres")
def list_relief_centres(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    centres = db.query(ReliefCentre).order_by(ReliefCentre.id).all()
    return [
        {
            "id": c.id,
            "code": c.code,
            "name": c.name,
            "latitude": c.latitude,
            "longitude": c.longitude,
            "address": c.address,
            "capacity": c.capacity,
            "current_occupancy": c.current_occupancy,
            "contact_name": c.contact_name,
            "contact_phone": c.contact_phone,
            "preferred_language": c.preferred_language,
            "status": c.status,
        }
        for c in centres
    ]


@router.get("/weather/live")
async def get_live_weather(
    lat: float = 17.3850,
    lng: float = 78.4867,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    mode_row = db.query(SystemState).filter(SystemState.key == "app_mode").first()
    allow_demo = (mode_row.value.get("mode", "demo") == "demo") if (mode_row and isinstance(mode_row.value, dict)) else None
    data = await fetch_open_meteo_weather(lat, lng, allow_demo_fallback=allow_demo)
    geo = await reverse_geocode(lat, lng)
    return {
        "weather": data,
        "location": geo,
        "integration_status": {
            "status": weather_status.status,
            "last_success_at": weather_status.last_success_at,
            "last_error": weather_status.last_error,
        },
    }


@router.post("/sync-live")
async def sync_live_feeds(
    ingest_usgs: bool = True,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("incidents:write")),
):
    incidents = db.query(EmergencyIncident).filter(EmergencyIncident.status != "CLOSED").all()
    updated_weather = 0
    for inc in incidents:
        w = await fetch_open_meteo_weather(inc.latitude, inc.longitude, allow_demo_fallback=False)
        if w.get("api_status") == "CONNECTED":
            inc.weather_snapshot = w
            updated_weather += 1

    ingested_usgs = []
    if ingest_usgs:
        quakes = await fetch_live_usgs_earthquakes(limit=3, min_magnitude=4.8)
        for q in quakes:
            code = f"USGS-{str(q['external_id'])[:10].upper()}"
            if not db.query(EmergencyIncident).filter(EmergencyIncident.incident_code == code).first():
                new_inc = EmergencyIncident(
                    incident_code=code,
                    title=q["title"],
                    description=f"Live USGS official seismic alert (Magnitude {q['magnitude']}). Source: {q.get('url')}",
                    disaster_type="EARTHQUAKE",
                    severity=q["severity"],
                    status="DETECTED",
                    latitude=q["latitude"],
                    longitude=q["longitude"],
                    affected_population=500,
                    verification_status="VERIFIED_OFFICIAL",
                    source="USGS_LIVE_FEED",
                    required_resources=[
                        {"item": "First-Aid Kits", "quantity": 100, "unit": "kits", "priority": "CRITICAL"},
                        {"item": "Drinking Water", "quantity": 1000, "unit": "litres", "priority": "HIGH"},
                        {"item": "Rescue Equipment", "quantity": 10, "unit": "sets", "priority": "HIGH"},
                    ],
                )
                db.add(new_inc)
                ingested_usgs.append(code)

    db.commit()
    await ws_manager.broadcast("incident_update", {"synced": True, "usgs": ingested_usgs})
    return {
        "weather_updated_count": updated_weather,
        "weather_status": weather_status.status,
        "ingested_usgs_incidents": ingested_usgs,
    }


@router.post("", status_code=201)
async def create_incident(
    payload: IncidentCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    role_name = current_user.role.name if current_user.role else "VIEWER"
    if role_name == "VIEWER":
        raise HTTPException(status_code=403, detail="Viewers cannot create incidents")

    # Preserve original language info; if non-English, attempt translation annotation
    desc = payload.description or ""
    if payload.language != "en" and desc:
        tr = await translate_with_fallback(desc, payload.language, "en")
        desc = f"{desc}\n[Translated ({payload.language}->en)]: {tr['translated_text']}"

    verification = (
        "VERIFIED_OFFICIAL"
        if payload.source == "OFFICIAL_AGENCY" and role_name in ("SUPER_ADMIN", "EMERGENCY_COORDINATOR")
        else ("SIMULATION" if payload.source.startswith("SIM") else "UNVERIFIED_USER_REPORT")
    )

    inc = EmergencyIncident(
        incident_code=f"INC-{uuid.uuid4().hex[:6].upper()}",
        title=payload.title,
        description=desc,
        disaster_type=payload.disaster_type.upper(),
        severity=payload.severity.upper(),
        status="DETECTED",
        latitude=payload.latitude,
        longitude=payload.longitude,
        affected_population=payload.affected_population,
        verification_status=verification,
        source=payload.source,
        required_resources=payload.required_resources,
        created_by=current_user.id,
    )
    db.add(inc)
    db.flush()

    for area in payload.affected_areas:
        db.add(
            AffectedArea(
                incident_id=inc.id,
                name=area.name,
                latitude=area.latitude,
                longitude=area.longitude,
                radius_km=area.radius_km,
                affected_population=area.affected_population,
                priority=area.priority.upper(),
                required_supplies=area.required_supplies,
                accessibility_status=area.accessibility_status.upper(),
            )
        )

    record_audit_log(
        db,
        user=current_user,
        action="INCIDENT_CREATED",
        resource_type="incident",
        resource_id=str(inc.id),
        details={"incident_code": inc.incident_code, "severity": inc.severity, "verification": verification},
        request=request,
    )
    db.commit()
    inc = (
        db.query(EmergencyIncident)
        .options(joinedload(EmergencyIncident.affected_areas))
        .filter(EmergencyIncident.id == inc.id)
        .first()
    )
    data = _serialize_incident(inc)
    await ws_manager.broadcast("incident_update", data)
    return data


@router.get("/{incident_id}")
def get_incident(
    incident_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("incidents:read")),
):
    inc = (
        db.query(EmergencyIncident)
        .options(joinedload(EmergencyIncident.affected_areas))
        .filter(EmergencyIncident.id == incident_id)
        .first()
    )
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    return _serialize_incident(inc)


@router.patch("/{incident_id}")
async def update_incident(
    incident_id: int,
    payload: IncidentPatch,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("incidents:write")),
):
    inc = (
        db.query(EmergencyIncident)
        .options(joinedload(EmergencyIncident.affected_areas))
        .filter(EmergencyIncident.id == incident_id)
        .first()
    )
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")

    if payload.severity:
        inc.severity = payload.severity.upper()
    if payload.status:
        inc.status = payload.status.upper()
    if payload.affected_population is not None:
        inc.affected_population = payload.affected_population

    record_audit_log(
        db,
        user=current_user,
        action="INCIDENT_UPDATED",
        resource_type="incident",
        resource_id=str(inc.id),
        details=payload.model_dump(exclude_none=True),
        request=request,
    )
    db.commit()
    db.refresh(inc)
    data = _serialize_incident(inc)
    await ws_manager.broadcast("incident_update", data)
    return data
