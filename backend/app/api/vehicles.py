from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload
from app.core.permissions import record_audit_log, require_permission
from app.database.session import get_db
from app.models.models import Driver, GPSLocation, User, Vehicle
from app.services.websocket_manager import ws_manager

router = APIRouter(prefix="/api/vehicles", tags=["Fleet Management"])


class VehicleCreate(BaseModel):
    vehicle_code: str = Field(min_length=3, max_length=32)
    vehicle_type: str
    driver_name: Optional[str] = None
    driver_phone: Optional[str] = None
    current_lat: float = Field(ge=-90, le=90)
    current_lng: float = Field(ge=-180, le=180)
    max_cargo_kg: float = Field(gt=0)
    fuel_level_pct: float = Field(default=100.0, ge=0, le=100)


class LocationUpdate(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    speed_kmh: float = Field(default=0.0, ge=0)
    heading: float = Field(default=0.0, ge=0, le=360)
    source: str = Field(default="SIMULATED", pattern="^(SIMULATED|LIVE_TELEMATICS)$")


class VehicleStatusUpdate(BaseModel):
    status: str
    fuel_level_pct: Optional[float] = Field(default=None, ge=0, le=100)


@router.get("")
def list_vehicles(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("fleet:read")),
):
    vehicles = db.query(Vehicle).options(joinedload(Vehicle.driver)).order_by(Vehicle.id).all()
    return [
        {
            "id": v.id,
            "vehicle_code": v.vehicle_code,
            "vehicle_type": v.vehicle_type,
            "driver": {
                "id": v.driver.id,
                "name": v.driver.name,
                "phone": v.driver.phone,
                "license_number": v.driver.license_number,
            } if v.driver else None,
            "current_lat": v.current_lat,
            "current_lng": v.current_lng,
            "max_cargo_kg": v.max_cargo_kg,
            "current_cargo_kg": v.current_cargo_kg,
            "fuel_level_pct": v.fuel_level_pct,
            "status": v.status,
            "current_assignment_id": v.current_assignment_id,
            "eta_minutes": v.eta_minutes,
            "gps_source": v.gps_source,
            "is_simulated_gps": v.gps_source == "SIMULATED",
            "updated_at": v.updated_at.isoformat() if v.updated_at else None,
        }
        for v in vehicles
    ]


@router.post("", status_code=201)
def register_vehicle(
    payload: VehicleCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("fleet:write")),
):
    if db.query(Vehicle).filter(Vehicle.vehicle_code == payload.vehicle_code.upper()).first():
        raise HTTPException(status_code=400, detail="Vehicle code already exists")

    driver_id = None
    if payload.driver_name:
        drv = Driver(
            name=payload.driver_name,
            license_number=f"LIC-{payload.vehicle_code.upper()}",
            phone=payload.driver_phone or "+91-90000-00000",
        )
        db.add(drv)
        db.flush()
        driver_id = drv.id

    v = Vehicle(
        vehicle_code=payload.vehicle_code.upper(),
        vehicle_type=payload.vehicle_type.upper(),
        driver_id=driver_id,
        current_lat=payload.current_lat,
        current_lng=payload.current_lng,
        max_cargo_kg=payload.max_cargo_kg,
        fuel_level_pct=payload.fuel_level_pct,
        status="AVAILABLE",
        gps_source="SIMULATED",
    )
    db.add(v)
    db.flush()
    db.add(GPSLocation(vehicle_id=v.id, latitude=v.current_lat, longitude=v.current_lng, source="SIMULATED"))
    record_audit_log(db, user=current_user, action="VEHICLE_REGISTERED", resource_type="vehicle", resource_id=str(v.id), request=request)
    db.commit()
    return {"id": v.id, "vehicle_code": v.vehicle_code, "status": v.status}


@router.patch("/{vehicle_id}/location")
async def update_vehicle_location(
    vehicle_id: int,
    payload: LocationUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("fleet:write")),
):
    v = db.query(Vehicle).filter(Vehicle.id == vehicle_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="Vehicle not found")

    v.current_lat = payload.latitude
    v.current_lng = payload.longitude
    v.gps_source = payload.source
    db.add(GPSLocation(
        vehicle_id=v.id,
        latitude=payload.latitude,
        longitude=payload.longitude,
        speed_kmh=payload.speed_kmh,
        heading=payload.heading,
        source=payload.source,
    ))
    db.commit()
    await ws_manager.broadcast("gps_update", [{
        "vehicle_id": v.id,
        "vehicle_code": v.vehicle_code,
        "latitude": v.current_lat,
        "longitude": v.current_lng,
        "gps_source": v.gps_source,
        "is_simulated": v.gps_source == "SIMULATED",
    }])
    return {"id": v.id, "latitude": v.current_lat, "longitude": v.current_lng, "gps_source": v.gps_source}


@router.patch("/{vehicle_id}/status")
def update_vehicle_status(
    vehicle_id: int,
    payload: VehicleStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("fleet:write")),
):
    v = db.query(Vehicle).filter(Vehicle.id == vehicle_id).first()
    if not v:
        raise HTTPException(status_code=404, detail="Vehicle not found")
    v.status = payload.status.upper()
    if payload.fuel_level_pct is not None:
        v.fuel_level_pct = payload.fuel_level_pct
    db.commit()
    return {"id": v.id, "status": v.status, "fuel_level_pct": v.fuel_level_pct}


@router.get("/{vehicle_id}/history")
def get_vehicle_history(
    vehicle_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("fleet:read")),
):
    rows = (
        db.query(GPSLocation)
        .filter(GPSLocation.vehicle_id == vehicle_id)
        .order_by(GPSLocation.recorded_at.desc())
        .limit(50)
        .all()
    )
    return [
        {
            "id": r.id,
            "latitude": r.latitude,
            "longitude": r.longitude,
            "speed_kmh": r.speed_kmh,
            "heading": r.heading,
            "source": r.source,
            "recorded_at": r.recorded_at.isoformat() if r.recorded_at else None,
        }
        for r in rows
    ]
