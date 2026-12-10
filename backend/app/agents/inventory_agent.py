from datetime import date, timedelta
from typing import Any, Dict, List
from sqlalchemy.orm import Session
from app.integrations.ai.provider import explain_with_ai_or_fallback
from app.models.models import InventoryItem, Warehouse
from app.schemas.agents import AgentDecisionOutput, AgentToolResult, EmergencySwarmState


async def run_inventory_agent(db: Session, state: EmergencySwarmState) -> AgentDecisionOutput:
    today = date.today()
    soon_cutoff = today + timedelta(days=30)

    warehouses = {w.id: w for w in db.query(Warehouse).all()}
    items = db.query(InventoryItem).all()

    stock_by_item: Dict[str, float] = {}
    low_stock_alerts: List[Dict[str, Any]] = []
    expiring_soon: List[Dict[str, Any]] = []
    expired_items: List[Dict[str, Any]] = []
    warehouse_snapshot: List[Dict[str, Any]] = []

    for it in items:
        wh = warehouses.get(it.warehouse_id)
        wh_name = wh.name if wh else f"WH-{it.warehouse_id}"
        is_expired = bool(it.expiry_date and it.expiry_date < today)
        if is_expired:
            expired_items.append({"id": it.id, "warehouse": wh_name, "item": it.item_name, "expiry_date": str(it.expiry_date)})
            continue

        if wh and wh.status != "OFFLINE":
            stock_by_item[it.item_name] = round(stock_by_item.get(it.item_name, 0.0) + it.quantity_available, 2)

        if it.quantity_available <= it.min_threshold:
            low_stock_alerts.append({
                "warehouse": wh_name,
                "item": it.item_name,
                "available": it.quantity_available,
                "min_threshold": it.min_threshold,
                "recommended_restock": round(max(0.0, it.min_threshold * 2 - it.quantity_available), 2),
            })

        if it.expiry_date and it.expiry_date <= soon_cutoff:
            expiring_soon.append({"warehouse": wh_name, "item": it.item_name, "expiry_date": str(it.expiry_date), "quantity": it.quantity_available})

        warehouse_snapshot.append({
            "inventory_item_id": it.id,
            "warehouse_id": it.warehouse_id,
            "warehouse_name": wh_name,
            "item_name": it.item_name,
            "unit": it.unit,
            "quantity_available": it.quantity_available,
            "quantity_reserved": it.quantity_reserved,
            "unit_weight_kg": it.unit_weight_kg,
        })

    # Compute exact demand vs available stock across affected areas
    demand_totals: Dict[str, float] = {}
    for area in state.get("affected_areas", []):
        for s in area.get("required_supplies", []):
            demand_totals[s["item"]] = demand_totals.get(s["item"], 0.0) + float(s["quantity"])

    shortage_preview: List[Dict[str, Any]] = []
    for item_name, req_qty in demand_totals.items():
        avail = stock_by_item.get(item_name, 0.0)
        if req_qty > avail:
            shortage_preview.append({
                "item": item_name,
                "required": round(req_qty, 2),
                "available": round(avail, 2),
                "shortage": round(req_qty - avail, 2),
            })

    default_exp = (
        f"Inventory Agent audited {len(warehouses)} warehouses ({len(items)} SKU lines). "
        f"Detected {len(shortage_preview)} item shortage(s) against incident demand and {len(low_stock_alerts)} below-threshold item(s)."
    )
    ai_summary = await explain_with_ai_or_fallback(
        "Inventory Management Agent",
        {"shortages": shortage_preview, "low_stock_count": len(low_stock_alerts), "default_explanation": default_exp},
    )

    return AgentDecisionOutput(
        agent_name="InventoryManagementAgent",
        status="COMPLETED",
        incident_id=state["incident_id"],
        summary=f"Audited {len(items)} stock lines; {len(shortage_preview)} item shortage(s) found",
        decision_explanation=ai_summary["explanation"],
        tool_results=[
            AgentToolResult(
                tool_name="query_warehouse_inventory",
                success=True,
                summary=f"Inspected {len(warehouses)} warehouses and {len(items)} inventory items",
                data={"stock_by_item": stock_by_item, "shortage_preview": shortage_preview},
            )
        ],
        payload={
            "stock_by_item": stock_by_item,
            "demand_totals": demand_totals,
            "shortage_preview": shortage_preview,
            "low_stock_alerts": low_stock_alerts,
            "expiring_soon": expiring_soon,
            "expired_excluded": expired_items,
            "warehouse_snapshot": warehouse_snapshot,
        },
        warnings=[f"{len(expired_items)} expired item(s) excluded from allocation"] if expired_items else [],
    )
