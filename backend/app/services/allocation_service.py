from datetime import date
from typing import Any, Dict, List, Optional, Tuple
try:
    from ortools.linear_solver import pywraplp
    HAS_ORTOOLS = True
except ImportError:
    pywraplp = None
    HAS_ORTOOLS = False
from sqlalchemy.orm import Session
from app.database.session import haversine_km
from app.models.models import (
    InventoryItem,
    InventoryTransaction,
    ReliefCentre,
    Supplier,
    SupplierProduct,
    Vehicle,
    Warehouse,
)

PRIORITY_WEIGHTS = {
    "CRITICAL": 100.0,
    "HIGH": 60.0,
    "MODERATE": 30.0,
    "LOW": 10.0,
}


def reserve_inventory_atomic(
    db: Session,
    inventory_item_id: int,
    quantity: float,
    reference_id: str,
    user_id: Optional[int] = None,
    notes: str = "Automated relief allocation reservation",
) -> InventoryItem:
    """
    Atomically reserve stock using optimistic version check + non-negative guard.
    Prevents negative inventory and concurrent double allocation.
    """
    if quantity <= 0:
        raise ValueError("Reservation quantity must be positive")

    item = db.query(InventoryItem).filter(InventoryItem.id == inventory_item_id).first()
    if not item:
        raise ValueError(f"Inventory item {inventory_item_id} not found")
    if item.quantity_available < quantity:
        raise ValueError(
            f"Insufficient stock for {item.item_name}: available={item.quantity_available}, requested={quantity}"
        )

    updated_rows = (
        db.query(InventoryItem)
        .filter(
            InventoryItem.id == inventory_item_id,
            InventoryItem.version == item.version,
            InventoryItem.quantity_available >= quantity,
        )
        .update(
            {
                InventoryItem.quantity_available: InventoryItem.quantity_available - quantity,
                InventoryItem.quantity_reserved: InventoryItem.quantity_reserved + quantity,
                InventoryItem.version: InventoryItem.version + 1,
            },
            synchronize_session=False,
        )
    )
    if updated_rows == 0:
        raise RuntimeError(
            f"Concurrent inventory modification detected for {item.item_name}; retry reservation."
        )

    db.flush()
    db.refresh(item)
    db.add(
        InventoryTransaction(
            inventory_item_id=item.id,
            warehouse_id=item.warehouse_id,
            transaction_type="RESERVE",
            quantity=quantity,
            balance_after=item.quantity_available,
            reference_id=reference_id,
            notes=notes,
            performed_by=user_id,
        )
    )
    return item


def run_deterministic_allocation(
    db: Session,
    demands: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Solve priority-weighted multi-warehouse allocation using Google OR-Tools (GLOP),
    identify exact shortages, match suppliers, and assign capacity-validated vehicles.
    """
    today = date.today()
    warehouses = {w.id: w for w in db.query(Warehouse).filter(Warehouse.status != "OFFLINE").all()}
    inv_items = (
        db.query(InventoryItem)
        .filter(InventoryItem.quantity_available > 0)
        .all()
    )
    # Exclude expired inventory
    valid_inv: List[InventoryItem] = [
        i for i in inv_items
        if i.warehouse_id in warehouses and (i.expiry_date is None or i.expiry_date >= today)
    ]

    relief_centres = db.query(ReliefCentre).all()

    # Map each demand area to nearest ReliefCentre
    demand_nodes: List[Dict[str, Any]] = []
    for idx, d in enumerate(demands):
        d_lat = float(d["latitude"])
        d_lng = float(d["longitude"])
        rc = None
        if d.get("relief_centre_id"):
            rc = next((r for r in relief_centres if r.id == d["relief_centre_id"]), None)
        if not rc and relief_centres:
            rc = min(relief_centres, key=lambda r: haversine_km(d_lat, d_lng, r.latitude, r.longitude))
        demand_nodes.append({
            "idx": idx,
            "name": d["name"],
            "latitude": d_lat,
            "longitude": d_lng,
            "population": int(d.get("affected_population", 100)),
            "priority": d.get("priority", "HIGH"),
            "accessibility_status": d.get("accessibility_status", "ACCESSIBLE"),
            "relief_centre_id": rc.id if rc else None,
            "relief_centre_name": rc.name if rc else d["name"],
            "supplies": d.get("required_supplies", []),
        })

    # Collect all distinct requested item names
    requested_items: Dict[str, float] = {}
    item_units: Dict[str, str] = {}
    for dn in demand_nodes:
        for s in dn["supplies"]:
            iname = s["item"]
            requested_items[iname] = requested_items.get(iname, 0.0) + float(s["quantity"])
            item_units[iname] = s.get("unit", "units")

    # OR-Tools LP optimization per item
    allocations_by_pair: Dict[Tuple[int, int], List[Dict[str, Any]]] = {}
    item_summaries: List[Dict[str, Any]] = []
    shortages: List[Dict[str, Any]] = []

    solver_name = "OR-Tools GLOP" if HAS_ORTOOLS else "Deterministic Priority Allocator"

    for item_name, total_req in requested_items.items():
        wh_stocks = [i for i in valid_inv if i.item_name.lower() == item_name.lower() and i.quantity_available > 0]
        total_allocated = 0.0

        if HAS_ORTOOLS:
            solver = pywraplp.Solver.CreateSolver("GLOP")
            if not solver:
                raise RuntimeError("Failed to initialize OR-Tools GLOP solver")

            vars_map: Dict[Tuple[int, int], Any] = {}
            objective = solver.Objective()

            for inv in wh_stocks:
                wh = warehouses[inv.warehouse_id]
                for dn in demand_nodes:
                    req_qty = sum(
                        float(s["quantity"]) for s in dn["supplies"] if s["item"].lower() == item_name.lower()
                    )
                    if req_qty <= 0:
                        continue
                    v = solver.NumVar(0.0, min(inv.quantity_available, req_qty), f"x_{inv.id}_{dn['idx']}")
                    vars_map[(inv.id, dn["idx"])] = (v, inv, wh, dn)
                    dist = haversine_km(wh.latitude, wh.longitude, dn["latitude"], dn["longitude"])
                    p_weight = PRIORITY_WEIGHTS.get(dn["priority"], 30.0) + (dn["population"] / 1000.0)
                    objective.SetCoefficient(v, p_weight - (0.005 * dist))

            objective.SetMaximization()

            for inv in wh_stocks:
                ct = solver.Constraint(0.0, float(inv.quantity_available), f"sup_{inv.id}")
                for (iid, _), (v, _, _, _) in vars_map.items():
                    if iid == inv.id:
                        ct.SetCoefficient(v, 1.0)

            for dn in demand_nodes:
                req_qty = sum(
                    float(s["quantity"]) for s in dn["supplies"] if s["item"].lower() == item_name.lower()
                )
                if req_qty > 0:
                    ct = solver.Constraint(0.0, req_qty, f"dem_{dn['idx']}")
                    for (_, didx), (v, _, _, _) in vars_map.items():
                        if didx == dn["idx"]:
                            ct.SetCoefficient(v, 1.0)

            status = solver.Solve()
            if status in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
                for (iid, didx), (v, inv, wh, dn) in vars_map.items():
                    qty = round(float(v.solution_value()), 2)
                    if qty > 0.01:
                        total_allocated += qty
                        pair = (wh.id, dn["idx"])
                        allocations_by_pair.setdefault(pair, []).append({
                            "inventory_item_id": inv.id,
                            "item_name": inv.item_name,
                            "quantity": qty,
                            "unit": inv.unit,
                            "weight_kg": round(qty * inv.unit_weight_kg, 2),
                        })
        else:
            # Deterministic priority-weighted & distance-ranked constraint allocator fallback
            remaining_stock = {inv.id: float(inv.quantity_available) for inv in wh_stocks}
            prioritized_nodes = sorted(
                demand_nodes,
                key=lambda dn: PRIORITY_WEIGHTS.get(dn["priority"], 30.0) + (dn["population"] / 1000.0),
                reverse=True,
            )
            for dn in prioritized_nodes:
                req_qty = sum(
                    float(s["quantity"]) for s in dn["supplies"] if s["item"].lower() == item_name.lower()
                )
                if req_qty <= 0:
                    continue
                ranked_wh = sorted(
                    wh_stocks,
                    key=lambda inv: haversine_km(
                        warehouses[inv.warehouse_id].latitude,
                        warehouses[inv.warehouse_id].longitude,
                        dn["latitude"],
                        dn["longitude"],
                    ),
                )
                need = req_qty
                for inv in ranked_wh:
                    avail = remaining_stock.get(inv.id, 0.0)
                    if avail <= 0 or need <= 0:
                        continue
                    qty = round(min(avail, need), 2)
                    if qty > 0.01:
                        remaining_stock[inv.id] = round(avail - qty, 2)
                        need = round(need - qty, 2)
                        total_allocated += qty
                        pair = (inv.warehouse_id, dn["idx"])
                        allocations_by_pair.setdefault(pair, []).append({
                            "inventory_item_id": inv.id,
                            "item_name": inv.item_name,
                            "quantity": qty,
                            "unit": inv.unit,
                            "weight_kg": round(qty * inv.unit_weight_kg, 2),
                        })

        shortage = round(max(0.0, total_req - total_allocated), 2)
        item_summaries.append({
            "item": item_name,
            "unit": item_units[item_name],
            "total_required": round(total_req, 2),
            "total_allocated": round(total_allocated, 2),
            "shortage": shortage,
        })
        if shortage > 0:
            shortages.append({
                "item": item_name,
                "unit": item_units[item_name],
                "shortage_quantity": shortage,
            })

    # Match suppliers for shortages (using actual database supplier records only)
    supplier_plans: List[Dict[str, Any]] = []
    suppliers = {s.id: s for s in db.query(Supplier).filter(Supplier.status != "INACTIVE").all()}
    for sh in shortages:
        remaining = sh["shortage_quantity"]
        products = (
            db.query(SupplierProduct)
            .filter(
                SupplierProduct.item_name == sh["item"],
                SupplierProduct.available_quantity > 0,
            )
            .all()
        )
        # Rank active suppliers ahead of delayed, then by cost + lead_time
        ranked = [p for p in products if p.supplier_id in suppliers]
        ranked.sort(
            key=lambda p: (
                0 if suppliers[p.supplier_id].status == "ACTIVE" else 1,
                p.unit_price,
                p.lead_time_hours,
            )
        )
        for p in ranked:
            if remaining <= 0:
                break
            sup = suppliers[p.supplier_id]
            order_qty = round(min(remaining, p.available_quantity), 2)
            if order_qty < p.min_order_qty and p.available_quantity >= p.min_order_qty:
                order_qty = min(p.available_quantity, p.min_order_qty)
            if order_qty <= 0:
                continue
            supplier_plans.append({
                "supplier_id": sup.id,
                "supplier_name": sup.name,
                "supplier_status": sup.status,
                "item_name": p.item_name,
                "quantity": order_qty,
                "unit": p.unit,
                "unit_price": p.unit_price,
                "estimated_cost": round(order_qty * p.unit_price, 2),
                "currency": p.currency,
                "lead_time_hours": p.lead_time_hours,
            })
            remaining = round(max(0.0, remaining - order_qty), 2)

    # Assign available vehicles within cargo capacity to warehouse->relief centre deliveries
    available_vehicles = (
        db.query(Vehicle)
        .filter(Vehicle.status == "AVAILABLE")
        .order_by(Vehicle.max_cargo_kg.desc())
        .all()
    )
    used_vehicle_ids = set()
    delivery_plans: List[Dict[str, Any]] = []
    unassigned_loads: List[Dict[str, Any]] = []

    # Sort pairs by demand priority descending
    sorted_pairs = sorted(
        allocations_by_pair.items(),
        key=lambda kv: PRIORITY_WEIGHTS.get(demand_nodes[kv[0][1]]["priority"], 30.0),
        reverse=True,
    )

    for (wh_id, dn_idx), items in sorted_pairs:
        wh = warehouses[wh_id]
        dn = demand_nodes[dn_idx]
        total_weight = round(sum(i["weight_kg"] for i in items), 2)
        if total_weight <= 0:
            continue

        # Select best available vehicle capable of carrying load (prefer BOAT if RESTRICTED)
        candidates = [v for v in available_vehicles if v.id not in used_vehicle_ids]
        if dn["accessibility_status"] == "RESTRICTED":
            candidates.sort(
                key=lambda v: (
                    0 if v.vehicle_type in ("BOAT", "RESCUE_VEHICLE") else 1,
                    0 if v.max_cargo_kg >= total_weight else 1,
                    haversine_km(v.current_lat, v.current_lng, wh.latitude, wh.longitude),
                )
            )
        else:
            candidates.sort(
                key=lambda v: (
                    0 if v.max_cargo_kg >= total_weight else 1,
                    abs(v.max_cargo_kg - total_weight),
                    haversine_km(v.current_lat, v.current_lng, wh.latitude, wh.longitude),
                )
            )

        chosen = next((v for v in candidates if v.max_cargo_kg >= total_weight), None)
        if not chosen and candidates:
            # Split load to fit largest candidate without EVER exceeding max_cargo_kg
            chosen = candidates[0]
            scale = chosen.max_cargo_kg / total_weight
            scaled_items = []
            for it in items:
                sq = round(it["quantity"] * scale, 2)
                if sq > 0:
                    scaled_items.append({
                        **it,
                        "quantity": sq,
                        "weight_kg": round(it["weight_kg"] * scale, 2),
                    })
            remainder_weight = round(total_weight - sum(i["weight_kg"] for i in scaled_items), 2)
            unassigned_loads.append({
                "warehouse_id": wh_id,
                "target": dn["name"],
                "unassigned_weight_kg": remainder_weight,
                "reason": "Single vehicle capacity reached; remaining load requires additional trip or vehicle.",
            })
            items = scaled_items
            total_weight = round(sum(i["weight_kg"] for i in items), 2)

        if not chosen:
            unassigned_loads.append({
                "warehouse_id": wh_id,
                "target": dn["name"],
                "unassigned_weight_kg": total_weight,
                "reason": "No available vehicle in fleet.",
            })
            continue

        used_vehicle_ids.add(chosen.id)
        delivery_plans.append({
            "warehouse_id": wh.id,
            "warehouse_name": wh.name,
            "warehouse_lat": wh.latitude,
            "warehouse_lng": wh.longitude,
            "relief_centre_id": dn["relief_centre_id"],
            "relief_centre_name": dn["relief_centre_name"],
            "dest_lat": dn["latitude"],
            "dest_lng": dn["longitude"],
            "priority": dn["priority"],
            "vehicle_id": chosen.id,
            "vehicle_code": chosen.vehicle_code,
            "vehicle_type": chosen.vehicle_type,
            "vehicle_max_cargo_kg": chosen.max_cargo_kg,
            "total_weight_kg": total_weight,
            "items": items,
        })

    return {
        "solver": solver_name,
        "item_summaries": item_summaries,
        "shortages": shortages,
        "supplier_procurement_plans": supplier_plans,
        "delivery_plans": delivery_plans,
        "unassigned_loads": unassigned_loads,
    }
