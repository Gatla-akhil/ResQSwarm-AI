from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List
import uuid
from sqlalchemy.orm import Session
from app.integrations.ai.provider import explain_with_ai_or_fallback
from app.models.models import (
    Approval,
    DeliveryItem,
    DeliveryOrder,
    EmergencyIncident,
    PurchaseOrder,
    Route,
)
from app.schemas.agents import AgentDecisionOutput, AgentToolResult, EmergencySwarmState
from app.services.allocation_service import run_deterministic_allocation


async def run_orchestrator_agent(db: Session, state: EmergencySwarmState) -> AgentDecisionOutput:
    incident = db.query(EmergencyIncident).filter(EmergencyIncident.id == state["incident_id"]).first()
    if not incident:
        raise ValueError(f"Incident {state['incident_id']} not found")

    areas = state.get("affected_areas", [])
    allocation = run_deterministic_allocation(db, areas)
    precomputed_routes = state.get("route_report", {}).get("routes", [])

    created_deliveries: List[Dict[str, Any]] = []
    created_purchase_orders: List[Dict[str, Any]] = []
    created_approvals: List[Dict[str, Any]] = []

    # 1. Persist proposed Delivery Orders (PENDING_APPROVAL - never dispatched without human sign-off!)
    for idx, plan in enumerate(allocation.get("delivery_plans", [])):
        if not plan.get("relief_centre_id"):
            continue
        matched_route = next(
            (
                r for r in precomputed_routes
                if r["warehouse_id"] == plan["warehouse_id"]
                and abs(r["dest_lat"] - plan["dest_lat"]) < 0.05
                and abs(r["dest_lng"] - plan["dest_lng"]) < 0.05
            ),
            precomputed_routes[0] if precomputed_routes else None,
        )

        route_id = None
        eta_dt = datetime.now(timezone.utc) + timedelta(minutes=45)
        if matched_route:
            route_row = Route(
                route_code=f"RTE-{uuid.uuid4().hex[:8].upper()}",
                origin_lat=matched_route["origin_lat"],
                origin_lng=matched_route["origin_lng"],
                dest_lat=matched_route["dest_lat"],
                dest_lng=matched_route["dest_lng"],
                distance_km=matched_route["distance_km"],
                duration_minutes=matched_route["duration_minutes"],
                polyline_geojson=matched_route["polyline_geojson"],
                safety_status=matched_route["safety_status"],
                provider=matched_route["provider"],
                avoided_zones=matched_route.get("avoided_zones", []),
                alternative_routes=matched_route.get("alternative_routes", []),
                requires_human_approval=matched_route.get("requires_human_approval", True),
            )
            db.add(route_row)
            db.flush()
            route_id = route_row.id
            eta_dt = datetime.now(timezone.utc) + timedelta(minutes=max(10, int(matched_route["duration_minutes"])))

        order_num = f"DLV-{incident.incident_code}-{idx + 1}-{uuid.uuid4().hex[:4].upper()}"
        idem_key = f"dlv-{state['execution_id']}-{plan['warehouse_id']}-{plan['relief_centre_id']}-{idx}"

        existing_dlv = db.query(DeliveryOrder).filter(DeliveryOrder.idempotency_key == idem_key).first()
        if existing_dlv:
            continue

        dlv = DeliveryOrder(
            order_number=order_num,
            incident_id=incident.id,
            warehouse_id=plan["warehouse_id"],
            relief_centre_id=plan["relief_centre_id"],
            vehicle_id=plan["vehicle_id"],
            route_id=route_id,
            idempotency_key=idem_key,
            status="PENDING_APPROVAL",
            priority=plan["priority"],
            total_weight_kg=plan["total_weight_kg"],
            estimated_arrival=eta_dt,
        )
        db.add(dlv)
        db.flush()

        for it in plan["items"]:
            db.add(
                DeliveryItem(
                    delivery_order_id=dlv.id,
                    inventory_item_id=it["inventory_item_id"],
                    item_name=it["item_name"],
                    quantity=it["quantity"],
                    unit=it["unit"],
                    weight_kg=it["weight_kg"],
                )
            )

        app_row = Approval(
            approval_type="VEHICLE_DISPATCH",
            entity_type="DeliveryOrder",
            entity_id=dlv.id,
            title=f"Approve Dispatch {order_num} -> {plan['relief_centre_name']}",
            description=(
                f"Dispatch {plan['vehicle_code']} ({plan['vehicle_type']}, {plan['total_weight_kg']}kg / "
                f"{plan['vehicle_max_cargo_kg']}kg max) from {plan['warehouse_name']}. "
                f"Route safety: {matched_route['safety_status'] if matched_route else 'UNVERIFIED'}."
            ),
            payload={
                "delivery_order_id": dlv.id,
                "order_number": order_num,
                "vehicle_code": plan["vehicle_code"],
                "total_weight_kg": plan["total_weight_kg"],
                "items": plan["items"],
                "route_safety": matched_route["safety_status"] if matched_route else "UNVERIFIED",
            },
            status="PENDING",
            idempotency_key=f"apr-dlv-{idem_key}",
        )
        db.add(app_row)
        db.flush()
        dlv.approval_id = app_row.id

        created_deliveries.append({
            "delivery_order_id": dlv.id,
            "order_number": order_num,
            "vehicle_code": plan["vehicle_code"],
            "relief_centre_name": plan["relief_centre_name"],
            "total_weight_kg": plan["total_weight_kg"],
            "status": "PENDING_APPROVAL",
            "approval_id": app_row.id,
        })
        created_approvals.append({"approval_id": app_row.id, "type": "VEHICLE_DISPATCH", "title": app_row.title})

    # 2. Group supplier procurement plans per supplier and create PurchaseOrders + Approvals
    by_supplier: Dict[int, List[Dict[str, Any]]] = {}
    for sp in allocation.get("supplier_procurement_plans", []):
        by_supplier.setdefault(sp["supplier_id"], []).append(sp)

    for s_idx, (sup_id, sp_items) in enumerate(by_supplier.items()):
        total_cost = round(sum(i["estimated_cost"] for i in sp_items), 2)
        po_num = f"PO-{incident.incident_code}-{s_idx + 1}-{uuid.uuid4().hex[:4].upper()}"
        idem_key = f"po-{state['execution_id']}-{sup_id}-{s_idx}"
        if db.query(PurchaseOrder).filter(PurchaseOrder.idempotency_key == idem_key).first():
            continue

        po = PurchaseOrder(
            po_number=po_num,
            incident_id=incident.id,
            supplier_id=sup_id,
            idempotency_key=idem_key,
            status="PENDING_APPROVAL",
            total_cost=total_cost,
            currency=sp_items[0].get("currency", "INR"),
            items=sp_items,
        )
        db.add(po)
        db.flush()

        app_row = Approval(
            approval_type="PURCHASE_ORDER",
            entity_type="PurchaseOrder",
            entity_id=po.id,
            title=f"Approve Procurement {po_num} ({sp_items[0]['supplier_name']})",
            description=f"Purchase shortage supplies totaling INR {total_cost} from {sp_items[0]['supplier_name']}.",
            payload={"purchase_order_id": po.id, "po_number": po_num, "total_cost": total_cost, "items": sp_items},
            status="PENDING",
            idempotency_key=f"apr-po-{idem_key}",
        )
        db.add(app_row)
        db.flush()
        po.approval_id = app_row.id

        created_purchase_orders.append({
            "purchase_order_id": po.id,
            "po_number": po_num,
            "supplier_name": sp_items[0]["supplier_name"],
            "total_cost": total_cost,
            "status": "PENDING_APPROVAL",
            "approval_id": app_row.id,
        })
        created_approvals.append({"approval_id": app_row.id, "type": "PURCHASE_ORDER", "title": app_row.title})

    incident.status = "PENDING_APPROVAL" if created_approvals else "PLAN_PROPOSED"
    db.commit()

    default_exp = (
        f"Logistics Orchestrator solved allocation via {allocation['solver']}: proposed "
        f"{len(created_deliveries)} delivery order(s) and {len(created_purchase_orders)} purchase order(s). "
        f"{len(created_approvals)} consequential action(s) queued for mandatory human approval."
    )
    ai_summary = await explain_with_ai_or_fallback(
        "Logistics Orchestrator Agent",
        {
            "deliveries": len(created_deliveries),
            "purchase_orders": len(created_purchase_orders),
            "approvals_required": len(created_approvals),
            "shortages": allocation.get("shortages", []),
            "default_explanation": default_exp,
        },
    )

    return AgentDecisionOutput(
        agent_name="LogisticsOrchestratorAgent",
        status="COMPLETED",
        incident_id=incident.id,
        summary=f"Proposed {len(created_deliveries)} deliveries, {len(created_purchase_orders)} POs; {len(created_approvals)} approvals pending",
        decision_explanation=ai_summary["explanation"],
        tool_results=[
            AgentToolResult(
                tool_name="run_deterministic_allocation",
                success=True,
                summary=f"OR-Tools GLOP solved {len(allocation.get('item_summaries', []))} item constraints",
                data={
                    "item_summaries": allocation.get("item_summaries", []),
                    "shortages": allocation.get("shortages", []),
                    "unassigned_loads": allocation.get("unassigned_loads", []),
                },
            )
        ],
        payload={
            "allocation": allocation,
            "proposed_deliveries": created_deliveries,
            "proposed_purchase_orders": created_purchase_orders,
            "pending_approvals": created_approvals,
        },
    )
