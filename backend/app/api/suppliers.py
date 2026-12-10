from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import uuid
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload
from app.core.permissions import record_audit_log, require_permission
from app.database.session import get_db
from app.models.models import Approval, PurchaseOrder, Supplier, SupplierProduct, User

router = APIRouter(prefix="/api/suppliers", tags=["Suppliers & Procurement"])


class SupplierCreate(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    address: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    lead_time_hours: float = Field(default=6.0, gt=0)


class ProductCreate(BaseModel):
    item_name: str
    category: str = "GENERAL"
    unit: str = "units"
    available_quantity: float = Field(ge=0)
    unit_price: float = Field(gt=0)
    currency: str = "INR"
    min_order_qty: float = Field(default=1.0, gt=0)
    lead_time_hours: float = Field(default=4.0, gt=0)


class PurchaseOrderCreate(BaseModel):
    supplier_id: int
    incident_id: Optional[int] = None
    idempotency_key: str = Field(min_length=4, max_length=128)
    items: List[Dict[str, Any]]


class SupplierConfirmPO(BaseModel):
    action: str = Field(pattern="^(CONFIRM|REJECT)$")
    notes: Optional[str] = None


@router.get("")
def list_suppliers(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("suppliers:read")),
):
    sups = db.query(Supplier).options(joinedload(Supplier.products)).order_by(Supplier.id).all()
    return [
        {
            "id": s.id,
            "code": s.code,
            "name": s.name,
            "latitude": s.latitude,
            "longitude": s.longitude,
            "address": s.address,
            "contact_email": s.contact_email,
            "contact_phone": s.contact_phone,
            "reliability_score": s.reliability_score,
            "lead_time_hours": s.lead_time_hours,
            "status": s.status,
            "products": [
                {
                    "id": p.id,
                    "item_name": p.item_name,
                    "category": p.category,
                    "unit": p.unit,
                    "available_quantity": p.available_quantity,
                    "unit_price": p.unit_price,
                    "currency": p.currency,
                    "min_order_qty": p.min_order_qty,
                    "lead_time_hours": p.lead_time_hours,
                }
                for p in s.products
            ],
        }
        for s in sups
    ]


@router.post("", status_code=201)
def register_supplier(
    payload: SupplierCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("suppliers:write")),
):
    sup = Supplier(
        code=f"SUP-{uuid.uuid4().hex[:6].upper()}",
        name=payload.name,
        latitude=payload.latitude,
        longitude=payload.longitude,
        address=payload.address,
        contact_email=payload.contact_email,
        contact_phone=payload.contact_phone,
        lead_time_hours=payload.lead_time_hours,
        status="ACTIVE",
    )
    db.add(sup)
    db.flush()
    record_audit_log(db, user=current_user, action="SUPPLIER_REGISTERED", resource_type="supplier", resource_id=str(sup.id), request=request)
    db.commit()
    db.refresh(sup)
    return {"id": sup.id, "code": sup.code, "name": sup.name, "status": sup.status}


@router.post("/{supplier_id}/products", status_code=201)
def add_supplier_product(
    supplier_id: int,
    payload: ProductCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("suppliers:write")),
):
    sup = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not sup:
        raise HTTPException(status_code=404, detail="Supplier not found")
    prod = SupplierProduct(supplier_id=supplier_id, **payload.model_dump())
    db.add(prod)
    db.commit()
    db.refresh(prod)
    return {"id": prod.id, "item_name": prod.item_name, "available_quantity": prod.available_quantity, "unit_price": prod.unit_price}


@router.get("/purchase-orders")
def list_purchase_orders(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("suppliers:read")),
):
    pos = db.query(PurchaseOrder).order_by(PurchaseOrder.created_at.desc()).all()
    sups = {s.id: s.name for s in db.query(Supplier).all()}
    return [
        {
            "id": po.id,
            "po_number": po.po_number,
            "incident_id": po.incident_id,
            "supplier_id": po.supplier_id,
            "supplier_name": sups.get(po.supplier_id, ""),
            "idempotency_key": po.idempotency_key,
            "status": po.status,
            "total_cost": po.total_cost,
            "currency": po.currency,
            "items": po.items,
            "approval_id": po.approval_id,
            "supplier_notes": po.supplier_notes,
            "created_at": po.created_at.isoformat() if po.created_at else None,
            "confirmed_at": po.confirmed_at.isoformat() if po.confirmed_at else None,
        }
        for po in pos
    ]


@router.post("/purchase-orders", status_code=201)
def create_purchase_order(
    payload: PurchaseOrderCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("incidents:write")),
):
    existing = db.query(PurchaseOrder).filter(PurchaseOrder.idempotency_key == payload.idempotency_key).first()
    if existing:
        return {"id": existing.id, "po_number": existing.po_number, "status": existing.status, "idempotent_replay": True}

    sup = db.query(Supplier).filter(Supplier.id == payload.supplier_id).first()
    if not sup:
        raise HTTPException(status_code=404, detail="Supplier not found")

    total_cost = round(sum(float(i.get("quantity", 0)) * float(i.get("unit_price", 0)) for i in payload.items), 2)
    po = PurchaseOrder(
        po_number=f"PO-{uuid.uuid4().hex[:8].upper()}",
        incident_id=payload.incident_id,
        supplier_id=payload.supplier_id,
        idempotency_key=payload.idempotency_key,
        status="PENDING_APPROVAL",
        total_cost=total_cost,
        items=payload.items,
        created_by=current_user.id,
    )
    db.add(po)
    db.flush()

    app_row = Approval(
        approval_type="PURCHASE_ORDER",
        entity_type="PurchaseOrder",
        entity_id=po.id,
        title=f"Approve PO {po.po_number} ({sup.name})",
        description=f"Procurement order totaling INR {total_cost}",
        payload={"po_number": po.po_number, "total_cost": total_cost, "items": payload.items},
        status="PENDING",
        requested_by=current_user.id,
        idempotency_key=f"apr-po-{payload.idempotency_key}",
    )
    db.add(app_row)
    db.flush()
    po.approval_id = app_row.id

    record_audit_log(db, user=current_user, action="PURCHASE_ORDER_CREATED", resource_type="purchase_order", resource_id=str(po.id), request=request)
    db.commit()
    return {"id": po.id, "po_number": po.po_number, "status": po.status, "approval_id": app_row.id}


@router.post("/purchase-orders/{po_id}/confirm")
def confirm_purchase_order(
    po_id: int,
    payload: SupplierConfirmPO,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("purchase_orders:confirm")),
):
    po = db.query(PurchaseOrder).filter(PurchaseOrder.id == po_id).first()
    if not po:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    if po.status not in ("APPROVED", "PENDING_APPROVAL"):
        raise HTTPException(status_code=400, detail=f"PO in status {po.status} cannot be confirmed/rejected")
    if payload.action == "CONFIRM" and po.status != "APPROVED":
        raise HTTPException(status_code=400, detail="Purchase order must pass human approval before supplier confirmation")

    if payload.action == "CONFIRM":
        po.status = "CONFIRMED"
        po.confirmed_at = datetime.now(timezone.utc)
        for item in po.items:
            prod = (
                db.query(SupplierProduct)
                .filter(SupplierProduct.supplier_id == po.supplier_id, SupplierProduct.item_name == item.get("item_name"))
                .first()
            )
            if prod:
                prod.available_quantity = max(0.0, round(prod.available_quantity - float(item.get("quantity", 0)), 2))
    else:
        po.status = "REJECTED"

    po.supplier_notes = payload.notes
    record_audit_log(
        db, user=current_user, action=f"SUPPLIER_PO_{payload.action}", resource_type="purchase_order",
        resource_id=str(po.id), details={"notes": payload.notes}, request=request,
    )
    db.commit()
    return {"id": po.id, "po_number": po.po_number, "status": po.status}
