import os
import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

os.environ["DATABASE_URL"] = "sqlite:///./test_resqswarm.db"
os.environ["APP_MODE"] = "demo"

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import app  # noqa: E402
from app.database.session import Base, engine, SessionLocal  # noqa: E402
from app.database.seed import seed_scenario  # noqa: E402
from app.models.models import InventoryItem, Vehicle  # noqa: E402
from app.services.allocation_service import reserve_inventory_atomic  # noqa: E402


@pytest.fixture(scope="module")
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_scenario(db, "FLOOD_HYDERABAD")
    finally:
        db.close()
    with TestClient(app) as c:
        yield c
    Base.metadata.drop_all(bind=engine)
    db_file = Path("test_resqswarm.db")
    if db_file.exists():
        try:
            db_file.unlink()
        except OSError:
            pass


def get_token(client: TestClient, email: str, password: str) -> dict:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health_and_rbac(client: TestClient):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["is_demo_mode"] is True

    viewer_hdr = get_token(client, "viewer@resqswarm.local", "View@123")
    coord_hdr = get_token(client, "coordinator@resqswarm.local", "Coord@123")

    # Viewer can read incidents, cannot mutate inventory or trigger agents
    assert client.get("/api/incidents", headers=viewer_hdr).status_code == 200
    assert client.post("/api/agents/run/1", headers=viewer_hdr).status_code == 403
    assert client.post("/api/incidents", json={
        "title": "Test", "latitude": 17.3, "longitude": 78.4, "affected_population": 10
    }, headers=viewer_hdr).status_code == 403

    # Coordinator can read & trigger
    assert client.get("/api/agents/status", headers=coord_hdr).status_code == 200


def test_full_end_to_end_multi_agent_flood_workflow(client: TestClient):
    admin_hdr = get_token(client, "admin@resqswarm.local", "Admin@123")
    relief_hdr = get_token(client, "relief@resqswarm.local", "Relief@123")

    # Reset scenario cleanly
    res_reset = client.post(
        "/api/analytics/simulation/control",
        json={"action": "RESET", "scenario": "FLOOD_HYDERABAD"},
        headers=admin_hdr,
    )
    assert res_reset.status_code == 200
    inc_id = res_reset.json()["incident_id"]

    # Run all 7 agents through LangGraph
    run_resp = client.post(f"/api/agents/run/{inc_id}", json={}, headers=admin_hdr)
    assert run_resp.status_code == 200, run_resp.text
    data = run_resp.json()
    assert data["status"] == "AWAITING_APPROVAL"

    # Verify 2000L water demand vs 1500L warehouse stock -> 500L shortage detected
    summaries = data["allocation_plan"]["item_summaries"]
    water = next(s for s in summaries if s["item"] == "Drinking Water")
    assert water["total_required"] == 2000.0
    assert water["total_allocated"] == 1500.0
    assert water["shortage"] == 500.0

    # Verify all 7 agents logged execution tasks
    execs = client.get("/api/agents/executions", headers=admin_hdr).json()
    assert len(execs) >= 1
    assert len(execs[0]["tasks"]) == 7

    # Verify approvals are pending (human approval required before dispatch/purchase)
    approvals = client.get("/api/agents/approvals", headers=admin_hdr).json()
    pending_dlv = [a for a in approvals if a["status"] == "PENDING" and a["approval_type"] == "VEHICLE_DISPATCH"]
    assert len(pending_dlv) >= 1

    # Approve first vehicle dispatch
    apr_id = pending_dlv[0]["id"]
    dec = client.post(
        f"/api/agents/approvals/{apr_id}/decide",
        json={"decision": "APPROVED", "reason": "Verified corridor & urgency"},
        headers=admin_hdr,
    )
    assert dec.status_code == 200, dec.text

    # Step GPS simulator until delivery arrives
    for _ in range(8):
        client.post("/api/analytics/simulation/control", json={"action": "TICK_GPS"}, headers=admin_hdr)

    deliveries = client.get("/api/deliveries", headers=admin_hdr).json()
    target_dlv = next(d for d in deliveries if d["approval_id"] == apr_id)
    assert target_dlv["status"] in ("DISPATCHED", "IN_TRANSIT", "DELIVERED")

    # Relief centre confirms receipt
    conf = client.post(
        f"/api/deliveries/{target_dlv['id']}/confirm",
        json={"received_by": "Lakshmi Devi", "condition": "GOOD", "notes": "All seals intact"},
        headers=relief_hdr,
    )
    assert conf.status_code == 200, conf.text
    assert conf.json()["status"] == "CONFIRMED"

    # Analytics reflects completed delivery
    ov = client.get("/api/analytics/overview", headers=admin_hdr).json()
    assert ov["kpis"]["completed_deliveries"] >= 1


def test_insufficient_inventory_and_concurrent_reservation(client: TestClient):
    admin_hdr = get_token(client, "admin@resqswarm.local", "Admin@123")
    inv_list = client.get("/api/inventory", headers=admin_hdr).json()
    water_item = next(i for i in inv_list if i["item_name"] == "Drinking Water")

    # Attempt reserving more than available -> 400
    over_res = client.post(
        f"/api/inventory/{water_item['id']}/reserve",
        json={"quantity": water_item["quantity_available"] + 9999, "reference_id": "TEST-OVER"},
        headers=admin_hdr,
    )
    assert over_res.status_code == 400

    # Concurrent reservation optimistic lock test directly on DB session
    db1 = SessionLocal()
    db2 = SessionLocal()
    try:
        item1 = db1.query(InventoryItem).filter(InventoryItem.id == water_item["id"]).first()
        avail = item1.quantity_available
        reserve_inventory_atomic(db1, water_item["id"], avail, "CONC-1")
        db1.commit()

        with pytest.raises(ValueError):
            reserve_inventory_atomic(db2, water_item["id"], 10.0, "CONC-2")
    finally:
        db1.close()
        db2.close()


def test_vehicle_capacity_duplicate_order_and_invalid_gps(client: TestClient):
    admin_hdr = get_token(client, "admin@resqswarm.local", "Admin@123")
    client.post("/api/analytics/simulation/control", json={"action": "RESET", "scenario": "FLOOD_HYDERABAD"}, headers=admin_hdr)

    vehicles = client.get("/api/vehicles", headers=admin_hdr).json()
    ambulance = next(v for v in vehicles if v["vehicle_type"] == "AMBULANCE")  # 600kg max
    inv = client.get("/api/inventory", headers=admin_hdr).json()
    rice = next(i for i in inv if i["item_name"] == "Rice & Groceries")  # 2200kg available, 1kg/unit
    centres = client.get("/api/incidents/relief-centres", headers=admin_hdr).json()

    # Capacity exceeded -> 400
    over_cap = client.post(
        "/api/deliveries",
        json={
            "warehouse_id": rice["warehouse_id"],
            "relief_centre_id": centres[0]["id"],
            "vehicle_id": ambulance["id"],
            "idempotency_key": "test-cap-exceeded-1",
            "items": [{"inventory_item_id": rice["id"], "quantity": 900.0}],
        },
        headers=admin_hdr,
    )
    assert over_cap.status_code == 400
    assert "exceeds" in over_cap.json()["detail"].lower()

    # Valid order + duplicate idempotency replay
    valid_payload = {
        "warehouse_id": rice["warehouse_id"],
        "relief_centre_id": centres[0]["id"],
        "vehicle_id": ambulance["id"],
        "idempotency_key": "test-idem-key-1",
        "items": [{"inventory_item_id": rice["id"], "quantity": 100.0}],
    }
    r1 = client.post("/api/deliveries", json=valid_payload, headers=admin_hdr)
    assert r1.status_code == 201
    r2 = client.post("/api/deliveries", json=valid_payload, headers=admin_hdr)
    assert r2.status_code == 201
    assert r2.json().get("idempotent_replay") is True
    assert r1.json()["order_number"] == r2.json()["order_number"]

    # Invalid GPS coordinates -> 422
    bad_gps = client.patch(
        f"/api/vehicles/{ambulance['id']}/location",
        json={"latitude": 125.0, "longitude": 78.4, "source": "SIMULATED"},
        headers=admin_hdr,
    )
    assert bad_gps.status_code == 422


def test_no_available_vehicles_and_supplier_rejection(client: TestClient):
    admin_hdr = get_token(client, "admin@resqswarm.local", "Admin@123")
    supp_hdr = get_token(client, "supplier@resqswarm.local", "Supp@123")

    # Put all vehicles in MAINTENANCE
    db = SessionLocal()
    try:
        db.query(Vehicle).update({Vehicle.status: "MAINTENANCE"})
        db.commit()
    finally:
        db.close()

    inc_id = client.get("/api/incidents", headers=admin_hdr).json()[0]["id"]
    res = client.post(f"/api/agents/run/{inc_id}", json={}, headers=admin_hdr)
    assert res.status_code == 200
    assert len(res.json()["allocation_plan"]["unassigned_loads"]) >= 1

    # Supplier rejection on PO
    pos = client.get("/api/suppliers/purchase-orders", headers=admin_hdr).json()
    if pos:
        rej = client.post(
            f"/api/suppliers/purchase-orders/{pos[0]['id']}/confirm",
            json={"action": "REJECT", "notes": "Fleet strike delay"},
            headers=supp_hdr,
        )
        assert rej.status_code == 200
        assert rej.json()["status"] == "REJECTED"


def test_unsafe_route_avoidance_agent_failure_translation_and_scenarios(client: TestClient):
    admin_hdr = get_token(client, "admin@resqswarm.local", "Admin@123")

    # Route across Musi Chaderghat Flooded Causeway (17.3765, 78.4925)
    route_res = client.post(
        "/api/routes/calculate",
        json={"origin_lat": 17.392, "origin_lng": 78.518, "dest_lat": 17.3616, "dest_lng": 78.4747, "vehicle_type": "TRUCK"},
        headers=admin_hdr,
    )
    assert route_res.status_code == 200
    rdata = route_res.json()
    assert rdata["safety_status"] in ("UNVERIFIED", "RESTRICTED_AVOIDED", "BLOCKED")

    # Agent failure injection
    inc_id = client.get("/api/incidents", headers=admin_hdr).json()[0]["id"]
    fail_res = client.post(
        f"/api/agents/run/{inc_id}",
        json={"simulate_failure_agent": "RouteOptimisationAgent"},
        headers=admin_hdr,
    )
    assert fail_res.status_code == 500

    # Translation failure fallback
    tr_fail = client.post(
        "/api/analytics/communications/translate",
        json={"text": "Send 500L water to Zone A", "source_language": "en", "target_language": "te", "simulate_failure": True},
        headers=admin_hdr,
    )
    assert tr_fail.status_code == 200
    assert tr_fail.json()["fallback_used"] is True
    assert tr_fail.json()["target_language"] == "en"

    # All 3 demo scenarios start cleanly
    for sc in ("CYCLONE_COASTAL", "SUPPLY_CHAIN_DISRUPTION", "FLOOD_HYDERABAD"):
        sc_res = client.post(
            "/api/analytics/simulation/control",
            json={"action": "START_SCENARIO", "scenario": sc},
            headers=admin_hdr,
        )
        assert sc_res.status_code == 200
        assert sc_res.json()["scenario"] == sc
