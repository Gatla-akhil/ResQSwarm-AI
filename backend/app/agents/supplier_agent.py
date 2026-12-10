from typing import Any, Dict, List
from sqlalchemy.orm import Session
from app.database.session import haversine_km
from app.integrations.ai.provider import explain_with_ai_or_fallback
from app.models.models import Supplier, SupplierProduct
from app.schemas.agents import AgentDecisionOutput, AgentToolResult, EmergencySwarmState


async def run_supplier_agent(db: Session, state: EmergencySwarmState) -> AgentDecisionOutput:
    shortages = state.get("inventory_report", {}).get("shortage_preview", [])
    inc_loc = state.get("location", {"latitude": 17.385, "longitude": 78.4867})
    suppliers = {s.id: s for s in db.query(Supplier).filter(Supplier.status != "INACTIVE").all()}

    quotes: List[Dict[str, Any]] = []
    unfilled_shortages: List[Dict[str, Any]] = []
    total_estimated_cost = 0.0

    for sh in shortages:
        item_name = sh["item"]
        needed = float(sh["shortage"])
        products = (
            db.query(SupplierProduct)
            .filter(SupplierProduct.item_name == item_name, SupplierProduct.available_quantity > 0)
            .all()
        )
        candidates = []
        for p in products:
            sup = suppliers.get(p.supplier_id)
            if not sup:
                continue
            dist = round(haversine_km(sup.latitude, sup.longitude, inc_loc["latitude"], inc_loc["longitude"]), 2)
            candidates.append({
                "supplier_id": sup.id,
                "supplier_code": sup.code,
                "supplier_name": sup.name,
                "supplier_status": sup.status,
                "reliability_score": sup.reliability_score,
                "distance_km": dist,
                "item_name": p.item_name,
                "unit": p.unit,
                "available_quantity": p.available_quantity,
                "unit_price": p.unit_price,
                "currency": p.currency,
                "lead_time_hours": p.lead_time_hours,
            })

        # Rank active suppliers first, then lowest unit_price, then shortest lead time & distance
        candidates.sort(
            key=lambda c: (
                0 if c["supplier_status"] == "ACTIVE" else 1,
                c["unit_price"],
                c["lead_time_hours"],
                c["distance_km"],
            )
        )

        remaining = needed
        selected_for_item = []
        for c in candidates:
            if remaining <= 0:
                break
            qty = round(min(remaining, c["available_quantity"]), 2)
            cost = round(qty * c["unit_price"], 2)
            total_estimated_cost += cost
            selected_for_item.append({**c, "recommended_order_qty": qty, "estimated_cost": cost})
            remaining = round(max(0.0, remaining - qty), 2)

        quotes.extend(selected_for_item)
        if remaining > 0:
            unfilled_shortages.append({"item": item_name, "unfilled_quantity": remaining})

    default_exp = (
        f"Supplier Coordination Agent evaluated {len(suppliers)} regional suppliers for {len(shortages)} shortage item(s). "
        f"Prepared {len(quotes)} verified supplier quote(s) totaling INR {round(total_estimated_cost, 2)}."
    )
    ai_summary = await explain_with_ai_or_fallback(
        "Supplier Coordination Agent",
        {"shortages": shortages, "quotes_count": len(quotes), "estimated_cost": total_estimated_cost, "default_explanation": default_exp},
    )

    warnings = []
    if unfilled_shortages:
        warnings.append(f"Regional suppliers cannot fully cover: {unfilled_shortages}")

    return AgentDecisionOutput(
        agent_name="SupplierCoordinationAgent",
        status="COMPLETED",
        incident_id=state["incident_id"],
        summary=f"Matched {len(quotes)} supplier quote(s); est. cost INR {round(total_estimated_cost, 2)}",
        decision_explanation=ai_summary["explanation"],
        tool_results=[
            AgentToolResult(
                tool_name="query_supplier_catalogues",
                success=True,
                summary=f"Queried {len(suppliers)} DB supplier records",
                data={"quotes": quotes, "unfilled_shortages": unfilled_shortages},
            )
        ],
        payload={
            "shortage_quotes": quotes,
            "total_estimated_cost": round(total_estimated_cost, 2),
            "unfilled_shortages": unfilled_shortages,
        },
        warnings=warnings,
    )
