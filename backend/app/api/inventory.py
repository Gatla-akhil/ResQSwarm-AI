from datetime import date, timedelta
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload
from app.core.permissions import record_audit_log, require_permission
from app.database.session import get_db
from app.models.models import InventoryItem, InventoryTransaction, User, Warehouse
from app.services.allocation_service import reserve_inventory_atomic
from app.services.websocket_manager import ws_manager

router = APIRouter(prefix="/api/inventory", tags=["Inventory & Warehouses"])


class InventoryAdd(BaseModel):
    warehouse_id: int
    item_name: str = Field(min_length=2, max_length=128)
    category: str = "GENERAL"
    unit: str = "units"
    quantity_available: float = Field(ge=0)
    min_threshold: float = Field(default=100.0, ge=0)
    expiry_date: Optional[date] = None
    unit_weight_kg: float = Field(default=1.0, gt=0)


class InventoryEdit(BaseModel):
    quantity_available: Optional[float] = Field(default=None, ge=0)
    min_threshold: Optional[float] = Field(default=None, ge=0)
    expiry_date: Optional[date] = None
    unit_weight_kg: Optional[float] = Field(default=None, gt=0)


class ReserveRequest(BaseModel):
    quantity: float = Field(gt=0)
    reference_id: str = Field(min_length=2, max_length=64)
    notes: str = "Manual reservation"


class TransferRequest(BaseModel):
    source_warehouse_id: int
    target_warehouse_id: int
    item_name: str
    quantity: float = Field(gt=0)
    notes: str = "Inter-warehouse stock transfer"


@router.get("/warehouses")
def list_warehouses(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("inventory:read")),
):
    whs = db.query(Warehouse).order_by(Warehouse.id).all()
    return [
        {
            "id": w.id,
            "code": w.code,
            "name": w.name,
            "latitude": w.latitude,
            "longitude": w.longitude,
            "address": w.address,
            "capacity_units": w.capacity_units,
            "manager_name": w.manager_name,
            "contact_phone": w.contact_phone,
            "status": w.status,
        }
        for w in whs
    ]


@router.get("")
def list_inventory(
    warehouse_id: Optional[int] = None,
    low_stock_only: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("inventory:read")),
):
    q = db.query(InventoryItem).options(joinedload(InventoryItem.warehouse))
    if warehouse_id:
        q = q.filter(InventoryItem.warehouse_id == warehouse_id)
    items = q.order_by(InventoryItem.warehouse_id, InventoryItem.item_name).all()
    today = date.today()
    soon = today + timedelta(days=30)

    res = []
    for it in items:
        is_low = it.quantity_available <= it.min_threshold
        if low_stock_only and not is_low:
            continue
        is_expired = bool(it.expiry_date and it.expiry_date < today)
        is_expiring_soon = bool(it.expiry_date and today <= it.expiry_date <= soon)
        res.append({
            "id": it.id,
            "warehouse_id": it.warehouse_id,
            "warehouse_name": it.warehouse.name if it.warehouse else "",
            "warehouse_code": it.warehouse.code if it.warehouse else "",
            "item_name": it.item_name,
            "category": it.category,
            "unit": it.unit,
            "quantity_available": it.quantity_available,
            "quantity_reserved": it.quantity_reserved,
            "min_threshold": it.min_threshold,
            "expiry_date": str(it.expiry_date) if it.expiry_date else None,
            "unit_weight_kg": it.unit_weight_kg,
            "is_low_stock": is_low,
            "is_expired": is_expired,
            "is_expiring_soon": is_expiring_soon,
            "recommended_restock": round(max(0.0, it.min_threshold * 2 - it.quantity_available), 2) if is_low else 0.0,
            "updated_at": it.updated_at.isoformat() if it.updated_at else None,
        })
    return res


@router.post("", status_code=201)
async def add_stock(
    payload: InventoryAdd,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("inventory:write")),
):
    wh = db.query(Warehouse).filter(Warehouse.id == payload.warehouse_id).first()
    if not wh:
        raise HTTPException(status_code=404, detail="Warehouse not found")

    existing = (
        db.query(InventoryItem)
        .filter(InventoryItem.warehouse_id == payload.warehouse_id, InventoryItem.item_name == payload.item_name)
        .first()
    )
    if existing:
        existing.quantity_available = round(existing.quantity_available + payload.quantity_available, 2)
        existing.version += 1
        item = existing
    else:
        item = InventoryItem(
            warehouse_id=payload.warehouse_id,
            item_name=payload.item_name,
            category=payload.category.upper(),
            unit=payload.unit,
            quantity_available=payload.quantity_available,
            min_threshold=payload.min_threshold,
            expiry_date=payload.expiry_date,
            unit_weight_kg=payload.unit_weight_kg,
        )
        db.add(item)
        db.flush()

    db.add(
        InventoryTransaction(
            inventory_item_id=item.id,
            warehouse_id=item.warehouse_id,
            transaction_type="ADD",
            quantity=payload.quantity_available,
            balance_after=item.quantity_available,
            reference_id="MANUAL_ADD",
            notes=f"Added {payload.quantity_available} {item.unit}",
            performed_by=current_user.id,
        )
    )
    record_audit_log(
        db, user=current_user, action="INVENTORY_ADDED", resource_type="inventory_item",
        resource_id=str(item.id), details=payload.model_dump(mode="json"), request=request,
    )
    db.commit()
    db.refresh(item)
    await ws_manager.broadcast("inventory_update", {"item_id": item.id, "warehouse_id": item.warehouse_id})
    return {"id": item.id, "item_name": item.item_name, "quantity_available": item.quantity_available}


@router.patch("/{item_id}")
async def edit_stock(
    item_id: int,
    payload: InventoryEdit,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("inventory:write")),
):
    item = db.query(InventoryItem).filter(InventoryItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Inventory item not found")
    if payload.quantity_available is not None:
        if payload.quantity_available < 0:
            raise HTTPException(status_code=400, detail="Quantity cannot be negative")
        diff = round(payload.quantity_available - item.quantity_available, 2)
        item.quantity_available = payload.quantity_available
        item.version += 1
        db.add(
            InventoryTransaction(
                inventory_item_id=item.id,
                warehouse_id=item.warehouse_id,
                transaction_type="ADD" if diff >= 0 else "REMOVE",
                quantity=abs(diff),
                balance_after=item.quantity_available,
                reference_id="MANUAL_EDIT",
                notes="Manual stock adjustment",
                performed_by=current_user.id,
            )
        )
    if payload.min_threshold is not None:
        item.min_threshold = payload.min_threshold
    if payload.expiry_date is not None:
        item.expiry_date = payload.expiry_date
    if payload.unit_weight_kg is not None:
        item.unit_weight_kg = payload.unit_weight_kg

    record_audit_log(
        db, user=current_user, action="INVENTORY_EDITED", resource_type="inventory_item",
        resource_id=str(item.id), details=payload.model_dump(mode="json", exclude_none=True), request=request,
    )
    db.commit()
    await ws_manager.broadcast("inventory_update", {"item_id": item.id})
    return {"id": item.id, "quantity_available": item.quantity_available, "min_threshold": item.min_threshold}


@router.delete("/{item_id}")
async def delete_stock(
    item_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("inventory:write")),
):
    item = db.query(InventoryItem).filter(InventoryItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Inventory item not found")
    if item.quantity_reserved > 0:
        raise HTTPException(status_code=400, detail="Cannot delete inventory item with active reservations")
    record_audit_log(
        db, user=current_user, action="INVENTORY_DELETED", resource_type="inventory_item",
        resource_id=str(item.id), details={"item_name": item.item_name}, request=request,
    )
    db.delete(item)
    db.commit()
    await ws_manager.broadcast("inventory_update", {"deleted_id": item_id})
    return {"deleted": True, "id": item_id}


@router.post("/{item_id}/reserve")
async def reserve_stock(
    item_id: int,
    payload: ReserveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("inventory:write")),
):
    try:
        item = reserve_inventory_atomic(
            db, item_id, payload.quantity, payload.reference_id, current_user.id, payload.notes
        )
        db.commit()
        await ws_manager.broadcast("inventory_update", {"item_id": item.id})
        return {
            "id": item.id,
            "quantity_available": item.quantity_available,
            "quantity_reserved": item.quantity_reserved,
        }
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/transfer")
async def transfer_stock(
    payload: TransferRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("inventory:write")),
):
    if payload.source_warehouse_id == payload.target_warehouse_id:
        raise HTTPException(status_code=400, detail="Source and target warehouses must differ")

    src = (
        db.query(InventoryItem)
        .filter(
            InventoryItem.warehouse_id == payload.source_warehouse_id,
            InventoryItem.item_name == payload.item_name,
        )
        .first()
    )
    if not src or src.quantity_available < payload.quantity:
        raise HTTPException(status_code=400, detail="Insufficient available stock in source warehouse")

    target_wh = db.query(Warehouse).filter(Warehouse.id == payload.target_warehouse_id).first()
    if not target_wh:
        raise HTTPException(status_code=404, detail="Target warehouse not found")

    updated = (
        db.query(InventoryItem)
        .filter(
            InventoryItem.id == src.id,
            InventoryItem.version == src.version,
            InventoryItem.quantity_available >= payload.quantity,
        )
        .update(
            {
                InventoryItem.quantity_available: InventoryItem.quantity_available - payload.quantity,
                InventoryItem.version: InventoryItem.version + 1,
            },
            synchronize_session=False,
        )
    )
    if updated == 0:
        db.rollback()
        raise HTTPException(status_code=409, detail="Concurrent stock update detected; please retry transfer")

    db.refresh(src)
    dst = (
        db.query(InventoryItem)
        .filter(
            InventoryItem.warehouse_id == payload.target_warehouse_id,
            InventoryItem.item_name == payload.item_name,
        )
        .first()
    )
    if dst:
        dst.quantity_available = round(dst.quantity_available + payload.quantity, 2)
        dst.version += 1
    else:
        dst = InventoryItem(
            warehouse_id=payload.target_warehouse_id,
            item_name=src.item_name,
            category=src.category,
            unit=src.unit,
            quantity_available=payload.quantity,
            min_threshold=src.min_threshold,
            expiry_date=src.expiry_date,
            unit_weight_kg=src.unit_weight_kg,
        )
        db.add(dst)
        db.flush()

    db.add(InventoryTransaction(
        inventory_item_id=src.id, warehouse_id=src.warehouse_id, transaction_type="TRANSFER_OUT",
        quantity=payload.quantity, balance_after=src.quantity_available, reference_id=f"WH-{target_wh.id}",
        notes=payload.notes, performed_by=current_user.id,
    ))
    db.add(InventoryTransaction(
        inventory_item_id=dst.id, warehouse_id=dst.warehouse_id, transaction_type="TRANSFER_IN",
        quantity=payload.quantity, balance_after=dst.quantity_available, reference_id=f"WH-{src.warehouse_id}",
        notes=payload.notes, performed_by=current_user.id,
    ))
    record_audit_log(
        db, user=current_user, action="INVENTORY_TRANSFERRED", resource_type="inventory_item",
        resource_id=str(src.id), details=payload.model_dump(), request=request,
    )
    db.commit()
    await ws_manager.broadcast("inventory_update", {"source": src.warehouse_id, "target": dst.warehouse_id})
    return {"transferred": payload.quantity, "source_balance": src.quantity_available, "target_balance": dst.quantity_available}


@router.get("/transactions")
def list_transactions(
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("inventory:read")),
):
    rows = db.query(InventoryTransaction).order_by(InventoryTransaction.created_at.desc()).limit(min(limit, 300)).all()
    return [
        {
            "id": r.id,
            "inventory_item_id": r.inventory_item_id,
            "warehouse_id": r.warehouse_id,
            "transaction_type": r.transaction_type,
            "quantity": r.quantity,
            "balance_after": r.balance_after,
            "reference_id": r.reference_id,
            "notes": r.notes,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]
