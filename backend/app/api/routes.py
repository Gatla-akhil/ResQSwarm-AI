from typing import Any, Dict, Optional
import uuid
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.core.permissions import record_audit_log, require_permission
from app.database.session import get_db
from app.integrations.routing.osrm import compute_safe_route, routing_status
from app.models.models import RoadRestriction, Route, User
from app.services.websocket_manager import ws_manager

router = APIRouter(prefix="/api/routes", tags=["Routing & Road Restrictions"])


class RouteCalculateRequest(BaseModel):
    origin_lat: float = Field(ge=-90, le=90)
    origin_lng: float = Field(ge=-180, le=180)
    dest_lat: float = Field(ge=-90, le=90)
    dest_lng: float = Field(ge=-180, le=180)
    vehicle_type: str = "TRUCK"
    save_route: bool = True


class RestrictionCreate(BaseModel):
    name: str = Field(min_length=3, max_length=255)
    restriction_type: str = Field(pattern="^(FLOODED_ROAD|BLOCKED_BRIDGE|RESTRICTED_AREA|UNSAFE_ROAD|RELIEF_CORRIDOR)$")
    center_lat: float = Field(ge=-90, le=90)
    center_lng: float = Field(ge=-180, le=180)
    radius_km: float = Field(default=1.5, gt=0, le=50)
    severity: str = "HIGH"
    notes: Optional[str] = None
    geometry_geojson: Optional[Dict[str, Any]] = None


class RestrictionPatch(BaseModel):
    is_active: bool


@router.get("")
def list_routes(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("routes:read")),
):
    rows = db.query(Route).order_by(Route.created_at.desc()).limit(50).all()
    return [
        {
            "id": r.id,
            "route_code": r.route_code,
            "origin_lat": r.origin_lat,
            "origin_lng": r.origin_lng,
            "dest_lat": r.dest_lat,
            "dest_lng": r.dest_lng,
            "distance_km": r.distance_km,
            "duration_minutes": r.duration_minutes,
            "polyline_geojson": r.polyline_geojson,
            "safety_status": r.safety_status,
            "provider": r.provider,
            "avoided_zones": r.avoided_zones,
            "alternative_routes": r.alternative_routes,
            "requires_human_approval": r.requires_human_approval,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.post("/calculate")
async def calculate_route(
    payload: RouteCalculateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("routes:read")),
):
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

    result = await compute_safe_route(
        (payload.origin_lat, payload.origin_lng),
        (payload.dest_lat, payload.dest_lng),
        restrictions=restrictions,
        vehicle_type=payload.vehicle_type.upper(),
    )

    route_id = None
    route_code = f"RTE-{uuid.uuid4().hex[:8].upper()}"
    if payload.save_route:
        row = Route(
            route_code=route_code,
            origin_lat=payload.origin_lat,
            origin_lng=payload.origin_lng,
            dest_lat=payload.dest_lat,
            dest_lng=payload.dest_lng,
            distance_km=result["distance_km"],
            duration_minutes=result["duration_minutes"],
            polyline_geojson=result["polyline_geojson"],
            safety_status=result["safety_status"],
            provider=result["provider"],
            avoided_zones=result["avoided_zones"],
            alternative_routes=result["alternative_routes"],
            requires_human_approval=result["requires_human_approval"],
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        route_id = row.id

    return {
        "id": route_id,
        "route_code": route_code,
        **result,
        "integration_status": {
            "status": routing_status.status,
            "last_success_at": routing_status.last_success_at,
            "last_error": routing_status.last_error,
        },
    }


@router.get("/restrictions")
def list_restrictions(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("routes:read")),
):
    rows = db.query(RoadRestriction).order_by(RoadRestriction.created_at.desc()).all()
    return [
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
            "notes": r.notes,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.post("/restrictions", status_code=201)
async def create_restriction(
    payload: RestrictionCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("routes:write")),
):
    row = RoadRestriction(
        name=payload.name,
        restriction_type=payload.restriction_type,
        center_lat=payload.center_lat,
        center_lng=payload.center_lng,
        radius_km=payload.radius_km,
        severity=payload.severity.upper(),
        is_active=True,
        notes=payload.notes,
        geometry_geojson=payload.geometry_geojson,
        reported_by=current_user.id,
    )
    db.add(row)
    db.flush()
    record_audit_log(db, user=current_user, action="ROAD_RESTRICTION_CREATED", resource_type="road_restriction", resource_id=str(row.id), request=request)
    db.commit()
    await ws_manager.broadcast("restriction_update", {"id": row.id, "name": row.name, "is_active": True})
    return {"id": row.id, "name": row.name, "restriction_type": row.restriction_type, "is_active": row.is_active}


@router.patch("/restrictions/{restriction_id}")
async def toggle_restriction(
    restriction_id: int,
    payload: RestrictionPatch,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("routes:write")),
):
    row = db.query(RoadRestriction).filter(RoadRestriction.id == restriction_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Road restriction not found")
    row.is_active = payload.is_active
    db.commit()
    await ws_manager.broadcast("restriction_update", {"id": row.id, "is_active": row.is_active})
    return {"id": row.id, "is_active": row.is_active}


@router.delete("/restrictions/{restriction_id}")
async def delete_restriction(
    restriction_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("routes:write")),
):
    row = db.query(RoadRestriction).filter(RoadRestriction.id == restriction_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Road restriction not found")
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": restriction_id}
