from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
import uuid
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload
from app.core.permissions import record_audit_log, require_permission
from app.database.session import get_db
from app.integrations.routing.osrm import compute_safe_route
from app.models.models import (
    Approval,
    DeliveryItem,
    DeliveryOrder,
    InventoryItem,
    InventoryTransaction,
    ReliefCentre,
    RoadRestriction,
    Route,
    User,
    Vehicle,
    Warehouse,
)
from app.services.websocket_manager import ws_manager

router = APIRouter(prefix="/api/deliveries", tags=["Relief Orders & Deliveries"])


class DeliveryItemIn(BaseModel):
    inventory_item_id: int
    quantity: float = Field(gt=0)


class DeliveryCreate(BaseModel):
    incident_id: Optional[int] = None
    warehouse_id: int
    relief_centre_id: int
    vehicle_id: int
    priority: str = "HIGH"
    idempotency_key: str = Field(min_length=4, max_length=128)
    items: List[DeliveryItemIn]


class DeliveryStatusPatch(BaseModel):
    status: str = Field(pattern="^(DISPATCHED|IN_TRANSIT|DELIVERED|CANCELLED)$")


class ConfirmDeliveryRequest(BaseModel):
    received_by: str = Field(min_length=2, max_length=128)
    condition: str = "GOOD"
    notes: Optional[str] = None


@router.get("")
def list_deliveries(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("deliveries:read")),
):
    orders = (
        db.query(DeliveryOrder)
        .options(joinedload(DeliveryOrder.items))
        .order_by(DeliveryOrder.created_at.desc())
        .all()
    )
    warehouses = {w.id: w for w in db.query(Warehouse).all()}
    centres = {c.id: c for c in db.query(ReliefCentre).all()}
    vehicles = {v.id: v for v in db.query(Vehicle).all()}
    routes = {r.id: r for r in db.query(Route).all()}

    res = []
    for o in orders:
        wh = warehouses.get(o.warehouse_id)
        rc = centres.get(o.relief_centre_id)
        veh = vehicles.get(o.vehicle_id) if o.vehicle_id else None
        rte = routes.get(o.route_id) if o.route_id else None
        res.append({
            "id": o.id,
            "order_number": o.order_number,
            "incident_id": o.incident_id,
            "warehouse_id": o.warehouse_id,
            "warehouse_name": wh.name if wh else "",
            "relief_centre_id": o.relief_centre_id,
            "relief_centre_name": rc.name if rc else "",
            "vehicle_id": o.vehicle_id,
            "vehicle_code": veh.vehicle_code if veh else None,
            "vehicle_type": veh.vehicle_type if veh else None,
            "route": {
                "id": rte.id,
                "route_code": rte.route_code,
                "distance_km": rte.distance_km,
                "duration_minutes": rte.duration_minutes,
                "safety_status": rte.safety_status,
                "polyline_geojson": rte.polyline_geojson,
                "avoided_zones": rte.avoided_zones,
            } if rte else None,
            "status": o.status,
            "priority": o.priority,
            "total_weight_kg": o.total_weight_kg,
            "approval_id": o.approval_id,
            "estimated_arrival": o.estimated_arrival.isoformat() if o.estimated_arrival else None,
            "actual_arrival": o.actual_arrival.isoformat() if o.actual_arrival else None,
            "proof_of_delivery": o.proof_of_delivery,
            "items": [
                {
                    "id": i.id,
                    "inventory_item_id": i.inventory_item_id,
                    "item_name": i.item_name,
                    "quantity": i.quantity,
                    "unit": i.unit,
                    "weight_kg": i.weight_kg,
                }
                for i in o.items
            ],
            "created_at": o.created_at.isoformat() if o.created_at else None,
        })
    return res


@router.post("", status_code=201)
async def create_delivery_order(
    payload: DeliveryCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("deliveries:write")),
):
    existing = db.query(DeliveryOrder).filter(DeliveryOrder.idempotency_key == payload.idempotency_key).first()
    if existing:
        return {"id": existing.id, "order_number": existing.order_number, "status": existing.status, "idempotent_replay": True}

    wh = db.query(Warehouse).filter(Warehouse.id == payload.warehouse_id).first()
    rc = db.query(ReliefCentre).filter(ReliefCentre.id == payload.relief_centre_id).first()
    veh = db.query(Vehicle).filter(Vehicle.id == payload.vehicle_id).first()
    if not (wh and rc and veh):
        raise HTTPException(status_code=404, detail="Warehouse, relief centre, or vehicle not found")

    if veh.status != "AVAILABLE":
        raise HTTPException(status_code=400, detail=f"Vehicle {veh.vehicle_code} is not available (status: {veh.status})")

    total_weight = 0.0
    resolved_items = []
    for req_item in payload.items:
        inv = db.query(InventoryItem).filter(InventoryItem.id == req_item.inventory_item_id).first()
        if not inv or inv.warehouse_id != wh.id:
            raise HTTPException(status_code=404, detail=f"Inventory item {req_item.inventory_item_id} not in warehouse {wh.id}")
        if inv.quantity_available < req_item.quantity:
            raise HTTPException(
                status_code=400,
                detail=f"Insufficient stock for {inv.item_name}: available={inv.quantity_available}, requested={req_item.quantity}",
            )
        wt = round(req_item.quantity * inv.unit_weight_kg, 2)
        total_weight += wt
        resolved_items.append((inv, req_item.quantity, wt))

    if total_weight > veh.max_cargo_kg:
        raise HTTPException(
            status_code=400,
            detail=f"Cargo weight ({total_weight} kg) exceeds vehicle {veh.vehicle_code} max capacity ({veh.max_cargo_kg} kg)",
        )

    restrictions = [
        {
            "id": r.id, "name": r.name, "restriction_type": r.restriction_type,
            "geometry_geojson": r.geometry_geojson, "center_lat": r.center_lat,
            "center_lng": r.center_lng, "radius_km": r.radius_km, "is_active": r.is_active,
        }
        for r in db.query(RoadRestriction).filter(RoadRestriction.is_active == True).all()  # noqa: E712
    ]
    route_res = await compute_safe_route((wh.latitude, wh.longitude), (rc.latitude, rc.longitude), restrictions, veh.vehicle_type)
    route_row = Route(
        route_code=f"RTE-{uuid.uuid4().hex[:8].upper()}",
        origin_lat=wh.latitude, origin_lng=wh.longitude,
        dest_lat=rc.latitude, dest_lng=rc.longitude,
        distance_km=route_res["distance_km"],
        duration_minutes=route_res["duration_minutes"],
        polyline_geojson=route_res["polyline_geojson"],
        safety_status=route_res["safety_status"],
        provider=route_res["provider"],
        avoided_zones=route_res["avoided_zones"],
        requires_human_approval=route_res["requires_human_approval"],
    )
    db.add(route_row)
    db.flush()

    order_num = f"DLV-{uuid.uuid4().hex[:8].upper()}"
    dlv = DeliveryOrder(
        order_number=order_num,
        incident_id=payload.incident_id,
        warehouse_id=wh.id,
        relief_centre_id=rc.id,
        vehicle_id=veh.id,
        route_id=route_row.id,
        idempotency_key=payload.idempotency_key,
        status="PENDING_APPROVAL",
        priority=payload.priority.upper(),
        total_weight_kg=round(total_weight, 2),
        estimated_arrival=datetime.now(timezone.utc) + timedelta(minutes=max(10, int(route_res["duration_minutes"]))),
        created_by=current_user.id,
    )
    db.add(dlv)
    db.flush()

    for inv, qty, wt in resolved_items:
        db.add(DeliveryItem(
            delivery_order_id=dlv.id, inventory_item_id=inv.id,
            item_name=inv.item_name, quantity=qty, unit=inv.unit, weight_kg=wt,
        ))

    app_row = Approval(
        approval_type="VEHICLE_DISPATCH",
        entity_type="DeliveryOrder",
        entity_id=dlv.id,
        title=f"Approve Dispatch {order_num} -> {rc.name}",
        description=f"Vehicle {veh.vehicle_code}, cargo {round(total_weight, 2)} kg, route safety: {route_res['safety_status']}",
        payload={"delivery_order_id": dlv.id, "order_number": order_num, "vehicle_code": veh.vehicle_code, "total_weight_kg": round(total_weight, 2)},
        status="PENDING",
        requested_by=current_user.id,
        idempotency_key=f"apr-dlv-{payload.idempotency_key}",
    )
    db.add(app_row)
    db.flush()
    dlv.approval_id = app_row.id

    record_audit_log(db, user=current_user, action="DELIVERY_CREATED", resource_type="delivery_order", resource_id=str(dlv.id), request=request)
    db.commit()
    return {"id": dlv.id, "order_number": dlv.order_number, "status": dlv.status, "approval_id": app_row.id}


@router.patch("/{delivery_id}/status")
async def update_delivery_status(
    delivery_id: int,
    payload: DeliveryStatusPatch,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("deliveries:write")),
):
    dlv = db.query(DeliveryOrder).filter(DeliveryOrder.id == delivery_id).first()
    if not dlv:
        raise HTTPException(status_code=404, detail="Delivery order not found")
    if payload.status in ("DISPATCHED", "IN_TRANSIT") and dlv.status == "PENDING_APPROVAL":
        raise HTTPException(status_code=400, detail="Delivery requires human approval before dispatch")

    dlv.status = payload.status
    if payload.status == "DELIVERED":
        dlv.actual_arrival = datetime.now(timezone.utc)
        if dlv.vehicle_id:
            veh = db.query(Vehicle).filter(Vehicle.id == dlv.vehicle_id).first()
            if veh:
                veh.status = "AVAILABLE"
                veh.current_cargo_kg = 0.0
                veh.current_assignment_id = None
    db.commit()
    await ws_manager.broadcast("delivery_update", {"id": dlv.id, "status": dlv.status})
    return {"id": dlv.id, "status": dlv.status}


@router.post("/{delivery_id}/confirm")
async def confirm_delivery_receipt(
    delivery_id: int,
    payload: ConfirmDeliveryRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("deliveries:confirm")),
):
    dlv = (
        db.query(DeliveryOrder)
        .options(joinedload(DeliveryOrder.items))
        .filter(DeliveryOrder.id == delivery_id)
        .first()
    )
    if not dlv:
        raise HTTPException(status_code=404, detail="Delivery order not found")
    if dlv.status not in ("DISPATCHED", "IN_TRANSIT", "DELIVERED", "APPROVED"):
        raise HTTPException(status_code=400, detail=f"Cannot confirm delivery in status {dlv.status}")

    # Release reserved stock as final delivery deduction
    for item in dlv.items:
        if item.inventory_item_id:
            inv = db.query(InventoryItem).filter(InventoryItem.id == item.inventory_item_id).first()
            if inv:
                deduct = min(inv.quantity_reserved, item.quantity)
                inv.quantity_reserved = round(max(0.0, inv.quantity_reserved - deduct), 2)
                inv.version += 1
                db.add(InventoryTransaction(
                    inventory_item_id=inv.id,
                    warehouse_id=inv.warehouse_id,
                    transaction_type="DELIVERY_DEDUCT",
                    quantity=item.quantity,
                    balance_after=inv.quantity_available,
                    reference_id=dlv.order_number,
                    notes=f"Confirmed receipt by {payload.received_by}",
                    performed_by=current_user.id,
                ))

    if dlv.vehicle_id:
        veh = db.query(Vehicle).filter(Vehicle.id == dlv.vehicle_id).first()
        if veh:
            veh.status = "AVAILABLE"
            veh.current_cargo_kg = 0.0
            veh.current_assignment_id = None

    dlv.status = "CONFIRMED"
    dlv.actual_arrival = dlv.actual_arrival or datetime.now(timezone.utc)
    dlv.proof_of_delivery = {
        "received_by": payload.received_by,
        "condition": payload.condition,
        "notes": payload.notes,
        "confirmed_at": datetime.now(timezone.utc).isoformat(),
    }

    record_audit_log(
        db, user=current_user, action="DELIVERY_CONFIRMED", resource_type="delivery_order",
        resource_id=str(dlv.id), details=dlv.proof_of_delivery, request=request,
    )
    db.commit()
    await ws_manager.broadcast("delivery_update", {"id": dlv.id, "status": "CONFIRMED"})
    await ws_manager.broadcast("inventory_update", {"delivery_id": dlv.id})
    return {"id": dlv.id, "order_number": dlv.order_number, "status": dlv.status, "proof_of_delivery": dlv.proof_of_delivery}
