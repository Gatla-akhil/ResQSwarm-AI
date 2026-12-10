from datetime import date, datetime, timedelta, timezone
from typing import Dict
from sqlalchemy.orm import Session
from app.core.permissions import ROLES
from app.core.security import hash_password
from app.models.models import (
    AffectedArea,
    AgentExecution,
    AgentTask,
    Approval,
    DeliveryItem,
    DeliveryOrder,
    Driver,
    EmergencyIncident,
    GPSLocation,
    InventoryItem,
    InventoryTransaction,
    Notification,
    PurchaseOrder,
    ReliefCentre,
    RoadRestriction,
    Role,
    Route,
    Supplier,
    SupplierProduct,
    SystemState,
    User,
    Vehicle,
    Warehouse,
)


def ensure_roles_and_users(db: Session) -> Dict[str, User]:
    role_map: Dict[str, Role] = {}
    role_descriptions = {
        "SUPER_ADMIN": "Full platform administrator",
        "EMERGENCY_COORDINATOR": "Coordinate incidents, agents, and approvals",
        "WAREHOUSE_MANAGER": "Manage warehouse inventory and transfers",
        "SUPPLIER": "Manage supplier products and purchase confirmations",
        "FLEET_MANAGER": "Manage fleet vehicles, drivers, and dispatch",
        "RELIEF_CENTRE": "Submit relief supply requests and confirm deliveries",
        "VIEWER": "Read-only emergency dashboard viewer",
    }
    for name, perms in ROLES.items():
        role = db.query(Role).filter(Role.name == name).first()
        if not role:
            role = Role(name=name, description=role_descriptions.get(name, name), permissions=perms)
            db.add(role)
            db.flush()
        else:
            role.permissions = perms
        role_map[name] = role

    demo_users = [
        ("admin@resqswarm.local", "Arjun Rao (Super Admin)", "Admin@123", "SUPER_ADMIN", "en", "NDMA Command HQ"),
        ("coordinator@resqswarm.local", "Priya Sharma (Coordinator)", "Coord@123", "EMERGENCY_COORDINATOR", "en", "Telangana SDMA"),
        ("warehouse@resqswarm.local", "Karthik Reddy (Warehouse)", "Ware@123", "WAREHOUSE_MANAGER", "te", "Uppal Central Depot"),
        ("supplier@resqswarm.local", "Meera Nair (Supplier)", "Supp@123", "SUPPLIER", "en", "Deccan Aqua & Relief"),
        ("fleet@resqswarm.local", "Vikram Singh (Fleet)", "Fleet@123", "FLEET_MANAGER", "hi", "Rapid Relief Fleet"),
        ("relief@resqswarm.local", "Lakshmi Devi (Relief Centre)", "Relief@123", "RELIEF_CENTRE", "te", "Amberpet Relief Camp"),
        ("viewer@resqswarm.local", "Ananya Das (Observer)", "View@123", "VIEWER", "en", "State Oversight Cell"),
    ]
    users_by_role: Dict[str, User] = {}
    for email, full_name, pwd, role_name, lang, org in demo_users:
        user = db.query(User).filter(User.email == email).first()
        if not user:
            user = User(
                email=email,
                full_name=full_name,
                hashed_password=hash_password(pwd),
                role_id=role_map[role_name].id,
                preferred_language=lang,
                organization=org,
                is_active=True,
            )
            db.add(user)
            db.flush()
        users_by_role[role_name] = user

    db.commit()
    return users_by_role


def clear_operational_data(db: Session) -> None:
    # Unlink users from operational entities before clearing
    for u in db.query(User).all():
        u.supplier_id = None
        u.warehouse_id = None
        u.relief_centre_id = None
    db.flush()

    for model in [
        Notification,
        AgentTask,
        AgentExecution,
        DeliveryItem,
        DeliveryOrder,
        PurchaseOrder,
        Approval,
        GPSLocation,
        Vehicle,
        Driver,
        Route,
        RoadRestriction,
        InventoryTransaction,
        InventoryItem,
        Warehouse,
        SupplierProduct,
        Supplier,
        AffectedArea,
        EmergencyIncident,
        ReliefCentre,
    ]:
        db.query(model).delete()
    db.flush()


def seed_scenario(db: Session, scenario: str = "FLOOD_HYDERABAD") -> dict:
    users = ensure_roles_and_users(db)
    clear_operational_data(db)

    scenario = scenario.upper()
    today = date.today()

    if scenario == "CYCLONE_COASTAL":
        return _seed_cyclone_scenario(db, users, today)
    elif scenario == "SUPPLY_CHAIN_DISRUPTION":
        return _seed_supply_chain_scenario(db, users, today)
    return _seed_flood_hyderabad_scenario(db, users, today)


def _seed_flood_hyderabad_scenario(db: Session, users: Dict[str, User], today: date) -> dict:
    # 2 Warehouses in Hyderabad
    wh1 = Warehouse(
        code="WH-HYD-01",
        name="Uppal Regional Relief Hub",
        latitude=17.4018,
        longitude=78.5602,
        address="IDA Uppal, Hyderabad, Telangana",
        capacity_units=100000,
        manager_name="Karthik Reddy",
        contact_phone="+91-40-2720-1101",
        status="OPERATIONAL",
    )
    wh2 = Warehouse(
        code="WH-HYD-02",
        name="Shamshabad South Logistics Depot",
        latitude=17.2403,
        longitude=78.4294,
        address="NH-44 Logistics Park, Shamshabad, Telangana",
        capacity_units=80000,
        manager_name="Suresh Babu",
        contact_phone="+91-40-2400-2202",
        status="OPERATIONAL",
    )
    db.add_all([wh1, wh2])
    db.flush()

    if "WAREHOUSE_MANAGER" in users:
        users["WAREHOUSE_MANAGER"].warehouse_id = wh1.id

    # 10 tracked item types across the 2 warehouses (1500L total Drinking Water in WH-01 + WH-02? Let's make WH1=1100, WH2=400 => Total 1500L so 2000L demand produces 500L shortage!)
    inv_specs = [
        (wh1.id, "Drinking Water", "WATER", "litres", 1100.0, 400.0, today + timedelta(days=180), 1.0),
        (wh2.id, "Drinking Water", "WATER", "litres", 400.0, 200.0, today + timedelta(days=180), 1.0),
        (wh1.id, "Food Packets", "FOOD", "packets", 850.0, 300.0, today + timedelta(days=45), 0.5),
        (wh2.id, "Food Packets", "FOOD", "packets", 450.0, 200.0, today + timedelta(days=45), 0.5),
        (wh1.id, "Rice & Groceries", "GROCERIES", "kg", 2200.0, 500.0, today + timedelta(days=240), 1.0),
        (wh1.id, "Medicines", "MEDICAL", "kits", 180.0, 100.0, today + timedelta(days=120), 0.8),
        (wh2.id, "Medicines", "MEDICAL", "kits", 90.0, 80.0, today + timedelta(days=90), 0.8),
        (wh1.id, "First-Aid Kits", "MEDICAL", "kits", 260.0, 80.0, today + timedelta(days=365), 1.2),
        (wh1.id, "Blankets", "SHELTER", "units", 600.0, 150.0, None, 1.5),
        (wh2.id, "Clothing", "SHELTER", "sets", 500.0, 150.0, None, 1.0),
        (wh1.id, "Hygiene Kits", "SANITATION", "kits", 420.0, 150.0, today + timedelta(days=300), 1.0),
        (wh1.id, "Rescue Equipment", "RESCUE", "sets", 45.0, 20.0, None, 12.0),
        (wh2.id, "Baby Supplies", "INFANT", "kits", 160.0, 80.0, today + timedelta(days=150), 1.1),
    ]
    for wh_id, name, cat, unit, qty, thresh, exp, wt in inv_specs:
        item = InventoryItem(
            warehouse_id=wh_id,
            item_name=name,
            category=cat,
            unit=unit,
            quantity_available=qty,
            quantity_reserved=0.0,
            min_threshold=thresh,
            expiry_date=exp,
            unit_weight_kg=wt,
        )
        db.add(item)
        db.flush()
        db.add(
            InventoryTransaction(
                inventory_item_id=item.id,
                warehouse_id=wh_id,
                transaction_type="ADD",
                quantity=qty,
                balance_after=qty,
                reference_id="SEED-HYD-FLOOD",
                notes="Initial flood preparedness stock",
            )
        )

    # 3 Relief Centres (Villages A, B, C)
    rc1 = ReliefCentre(
        code="RC-HYD-A",
        name="Amberpet Musi Relief Camp (Village A)",
        latitude=17.3920,
        longitude=78.5180,
        address="Amberpet Municipal Ground, Hyderabad",
        capacity=800,
        current_occupancy=500,
        contact_name="Lakshmi Devi",
        contact_phone="+91-98480-11001",
        preferred_language="te",
        status="ACTIVE",
    )
    rc2 = ReliefCentre(
        code="RC-HYD-B",
        name="Ibrahimpatnam Lowland Centre (Village B)",
        latitude=17.1928,
        longitude=78.6470,
        address="ZPHS Campus, Ibrahimpatnam, Ranga Reddy",
        capacity=500,
        current_occupancy=300,
        contact_name="Ramesh Goud",
        contact_phone="+91-98480-11002",
        preferred_language="te",
        status="ACTIVE",
    )
    rc3 = ReliefCentre(
        code="RC-HYD-C",
        name="Medchal Shelter Point (Village C)",
        latitude=17.6297,
        longitude=78.4814,
        address="Medchal Community Hall, Telangana",
        capacity=400,
        current_occupancy=200,
        contact_name="Fatima Begum",
        contact_phone="+91-98480-11003",
        preferred_language="hi",
        status="ACTIVE",
    )
    db.add_all([rc1, rc2, rc3])
    db.flush()
    if "RELIEF_CENTRE" in users:
        users["RELIEF_CENTRE"].relief_centre_id = rc1.id

    # 5 Regional Suppliers
    suppliers_data = [
        ("SUP-HYD-01", "Deccan Aqua & Relief Supplies", 17.4401, 78.3489, "Gachibowli, Hyderabad", "orders@deccanaqua.example", "+91-40-4001-1001", 0.96, 2.5, "ACTIVE"),
        ("SUP-HYD-02", "Telangana Agro Food Corp", 17.4948, 78.3996, "Kukatpally Industrial Estate", "dispatch@tgagro.example", "+91-40-4001-1002", 0.93, 3.5, "ACTIVE"),
        ("SUP-HYD-03", "MedPlus Emergency Pharma Hub", 17.4239, 78.4738, "Panjagutta, Hyderabad", "pharma@medemergency.example", "+91-40-4001-1003", 0.98, 2.0, "ACTIVE"),
        ("SUP-HYD-04", "Charminar Textile & Shelter Works", 17.3616, 78.4747, "Old City, Hyderabad", "shelter@charminartextiles.example", "+91-40-4001-1004", 0.89, 4.5, "ACTIVE"),
        ("SUP-HYD-05", "Secunderabad Rescue Gear Co", 17.4399, 78.4983, "Ranigunj, Secunderabad", "gear@secrescue.example", "+91-40-4001-1005", 0.92, 3.0, "ACTIVE"),
    ]
    sup_objs = []
    for code, name, lat, lng, addr, email, phone, rel, lt, st in suppliers_data:
        s = Supplier(
            code=code, name=name, latitude=lat, longitude=lng, address=addr,
            contact_email=email, contact_phone=phone, reliability_score=rel,
            lead_time_hours=lt, status=st,
        )
        db.add(s)
        sup_objs.append(s)
    db.flush()
    if "SUPPLIER" in users:
        users["SUPPLIER"].supplier_id = sup_objs[0].id

    products = [
        (sup_objs[0].id, "Drinking Water", "WATER", "litres", 5000.0, 12.0, 100.0, 2.0),
        (sup_objs[0].id, "Hygiene Kits", "SANITATION", "kits", 800.0, 180.0, 20.0, 2.5),
        (sup_objs[1].id, "Food Packets", "FOOD", "packets", 3500.0, 55.0, 50.0, 3.0),
        (sup_objs[1].id, "Rice & Groceries", "GROCERIES", "kg", 8000.0, 48.0, 100.0, 4.0),
        (sup_objs[2].id, "Medicines", "MEDICAL", "kits", 900.0, 420.0, 10.0, 2.0),
        (sup_objs[2].id, "First-Aid Kits", "MEDICAL", "kits", 1200.0, 310.0, 10.0, 2.0),
        (sup_objs[2].id, "Baby Supplies", "INFANT", "kits", 600.0, 260.0, 10.0, 2.5),
        (sup_objs[3].id, "Blankets", "SHELTER", "units", 2000.0, 220.0, 25.0, 4.0),
        (sup_objs[3].id, "Clothing", "SHELTER", "sets", 1800.0, 290.0, 25.0, 4.0),
        (sup_objs[4].id, "Rescue Equipment", "RESCUE", "sets", 150.0, 4500.0, 2.0, 3.0),
        (sup_objs[4].id, "Drinking Water", "WATER", "litres", 2000.0, 14.0, 100.0, 3.0),
    ]
    for sid, item, cat, unit, qty, price, moq, lt in products:
        db.add(SupplierProduct(
            supplier_id=sid, item_name=item, category=cat, unit=unit,
            available_quantity=qty, unit_price=price, currency="INR",
            min_order_qty=moq, lead_time_hours=lt,
        ))

    # 8 Drivers + 8 Vehicles
    drivers_data = [
        ("Ravi Kumar", "TS09-2018-0011", "+91-90001-00001"),
        ("Srinivasulu M", "TS09-2019-0022", "+91-90001-00002"),
        ("Imran Khan", "TS09-2020-0033", "+91-90001-00003"),
        ("Venkatesh P", "TS07-2017-0044", "+91-90001-00004"),
        ("Prakash N", "TS08-2021-0055", "+91-90001-00005"),
        ("Deepak Sharma", "TS09-2022-0066", "+91-90001-00006"),
        ("Mahesh G", "TS07-2020-0077", "+91-90001-00007"),
        ("Syed Ali", "TS08-2019-0088", "+91-90001-00008"),
    ]
    drivers = []
    for name, lic, phone in drivers_data:
        d = Driver(name=name, license_number=lic, phone=phone, status="ACTIVE")
        db.add(d)
        drivers.append(d)
    db.flush()

    vehicles_data = [
        ("VEH-HYD-01", "TRUCK", drivers[0].id, 17.4018, 78.5602, 5000.0, 92.0, "AVAILABLE"),
        ("VEH-HYD-02", "TRUCK", drivers[1].id, 17.2403, 78.4294, 4500.0, 88.0, "AVAILABLE"),
        ("VEH-HYD-03", "MINI_TRUCK", drivers[2].id, 17.4050, 78.5550, 2000.0, 85.0, "AVAILABLE"),
        ("VEH-HYD-04", "SUPPLY_VAN", drivers[3].id, 17.3980, 78.5400, 1200.0, 95.0, "AVAILABLE"),
        ("VEH-HYD-05", "AMBULANCE", drivers[4].id, 17.3850, 78.4867, 600.0, 90.0, "AVAILABLE"),
        ("VEH-HYD-06", "BOAT", drivers[5].id, 17.3750, 78.5100, 800.0, 80.0, "AVAILABLE"),
        ("VEH-HYD-07", "RESCUE_VEHICLE", drivers[6].id, 17.4300, 78.4900, 1500.0, 84.0, "AVAILABLE"),
        ("VEH-HYD-08", "MINI_TRUCK", drivers[7].id, 17.2450, 78.4350, 2200.0, 76.0, "AVAILABLE"),
    ]
    for code, vtype, did, lat, lng, cap, fuel, st in vehicles_data:
        v = Vehicle(
            vehicle_code=code, vehicle_type=vtype, driver_id=did,
            current_lat=lat, current_lng=lng, max_cargo_kg=cap,
            current_cargo_kg=0.0, fuel_level_pct=fuel, status=st,
            gps_source="SIMULATED",
        )
        db.add(v)
        db.flush()
        db.add(GPSLocation(vehicle_id=v.id, latitude=lat, longitude=lng, speed_kmh=0.0, heading=0.0, source="SIMULATED"))

    # Flooded road restrictions in Hyderabad
    restrictions = [
        RoadRestriction(
            name="Musi River Chaderghat Flooded Causeway",
            restriction_type="FLOODED_ROAD",
            center_lat=17.3765,
            center_lng=78.4925,
            radius_km=1.4,
            severity="CRITICAL",
            is_active=True,
            notes="Water level 1.8m above bridge deck; impassable for wheeled trucks",
        ),
        RoadRestriction(
            name="LB Nagar Underpass Waterlogging",
            restriction_type="UNSAFE_ROAD",
            center_lat=17.3457,
            center_lng=78.5522,
            radius_km=0.9,
            severity="HIGH",
            is_active=True,
            notes="Heavy stagnation; divert via Inner Ring Road",
        ),
        RoadRestriction(
            name="Outer Ring Road Relief Corridor",
            restriction_type="RELIEF_CORRIDOR",
            center_lat=17.3100,
            center_lng=78.5900,
            radius_km=2.0,
            severity="LOW",
            is_active=True,
            notes="Priority emergency vehicle lane active",
        ),
    ]
    db.add_all(restrictions)

    # Seed primary Hyderabad Flood Emergency Incident
    incident = EmergencyIncident(
        incident_code="INC-HYD-001",
        title="Telangana Musi Basin Severe Flood Emergency",
        description="Heavy monsoon inflow has inundated low-lying villages around Amberpet, Ibrahimpatnam, and Medchal. Immediate drinking water, food, and medical relief needed.",
        disaster_type="FLOOD",
        severity="CRITICAL",
        status="DETECTED",
        latitude=17.3850,
        longitude=78.4867,
        affected_population=1000,
        verification_status="SIMULATION",
        source="DEMO_SCENARIO_1",
        scenario_tag="FLOOD_HYDERABAD",
        weather_snapshot={"rainfall_mm_hr": 48.5, "wind_kmh": 42.0, "temperature_c": 26.4, "source": "SIMULATED_SCENARIO"},
        required_resources=[
            {"item": "Drinking Water", "quantity": 2000, "unit": "litres", "priority": "CRITICAL"},
            {"item": "Food Packets", "quantity": 1000, "unit": "packets", "priority": "HIGH"},
            {"item": "Medicines", "quantity": 250, "unit": "kits", "priority": "HIGH"},
            {"item": "Blankets", "quantity": 400, "unit": "units", "priority": "MODERATE"},
        ],
    )
    db.add(incident)
    db.flush()

    db.add_all([
        AffectedArea(
            incident_id=incident.id,
            name="Amberpet Musi Basin (Village A)",
            latitude=17.3920, longitude=78.5180, radius_km=3.0,
            affected_population=500, priority="CRITICAL",
            required_supplies=[
                {"item": "Drinking Water", "quantity": 1000, "unit": "litres"},
                {"item": "Food Packets", "quantity": 500, "unit": "packets"},
                {"item": "Medicines", "quantity": 120, "unit": "kits"},
                {"item": "Blankets", "quantity": 200, "unit": "units"},
            ],
            accessibility_status="RESTRICTED",
        ),
        AffectedArea(
            incident_id=incident.id,
            name="Ibrahimpatnam Lowlands (Village B)",
            latitude=17.1928, longitude=78.6470, radius_km=4.0,
            affected_population=300, priority="HIGH",
            required_supplies=[
                {"item": "Drinking Water", "quantity": 600, "unit": "litres"},
                {"item": "Food Packets", "quantity": 300, "unit": "packets"},
                {"item": "Medicines", "quantity": 80, "unit": "kits"},
                {"item": "Blankets", "quantity": 120, "unit": "units"},
            ],
            accessibility_status="ACCESSIBLE",
        ),
        AffectedArea(
            incident_id=incident.id,
            name="Medchal Flood Sector (Village C)",
            latitude=17.6297, longitude=78.4814, radius_km=2.5,
            affected_population=200, priority="MODERATE",
            required_supplies=[
                {"item": "Drinking Water", "quantity": 400, "unit": "litres"},
                {"item": "Food Packets", "quantity": 200, "unit": "packets"},
                {"item": "Medicines", "quantity": 50, "unit": "kits"},
                {"item": "Blankets", "quantity": 80, "unit": "units"},
            ],
            accessibility_status="ACCESSIBLE",
        ),
    ])

    _set_system_state(db, "simulation", {"active_scenario": "FLOOD_HYDERABAD", "status": "RUNNING", "tick": 0})
    db.commit()
    return {"scenario": "FLOOD_HYDERABAD", "incident_id": incident.id, "incident_code": incident.incident_code}


def _seed_cyclone_scenario(db: Session, users: Dict[str, User], today: date) -> dict:
    wh1 = Warehouse(code="WH-VSP-01", name="Visakhapatnam Coastal Depot", latitude=17.7231, longitude=83.3012, address="Port Area, Visakhapatnam", capacity_units=60000, manager_name="Karthik Reddy", status="OPERATIONAL")
    wh2 = Warehouse(code="WH-RJY-02", name="Rajahmundry Inland Reserve", latitude=17.0005, longitude=81.8040, address="NH-16 Bypass, Rajahmundry", capacity_units=50000, manager_name="Suresh Babu", status="OPERATIONAL")
    db.add_all([wh1, wh2])
    db.flush()

    inv_specs = [
        (wh1.id, "Drinking Water", "WATER", "litres", 900.0, 500.0, today + timedelta(days=120), 1.0),
        (wh1.id, "Food Packets", "FOOD", "packets", 600.0, 400.0, today + timedelta(days=30), 0.5),
        (wh1.id, "Medicines", "MEDICAL", "kits", 120.0, 150.0, today + timedelta(days=90), 0.8),
        (wh2.id, "First-Aid Kits", "MEDICAL", "kits", 200.0, 100.0, today + timedelta(days=200), 1.2),
        (wh2.id, "Blankets", "SHELTER", "units", 500.0, 200.0, None, 1.5),
        (wh1.id, "Rescue Equipment", "RESCUE", "sets", 30.0, 20.0, None, 12.0),
        (wh2.id, "Hygiene Kits", "SANITATION", "kits", 250.0, 150.0, today + timedelta(days=200), 1.0),
        (wh2.id, "Baby Supplies", "INFANT", "kits", 90.0, 80.0, today + timedelta(days=120), 1.1),
    ]
    for wh_id, name, cat, unit, qty, thresh, exp, wt in inv_specs:
        item = InventoryItem(warehouse_id=wh_id, item_name=name, category=cat, unit=unit, quantity_available=qty, min_threshold=thresh, expiry_date=exp, unit_weight_kg=wt)
        db.add(item)

    rc1 = ReliefCentre(code="RC-CYC-01", name="Bheemunipatnam Coastal Shelter", latitude=17.8902, longitude=83.4522, capacity=900, current_occupancy=750, contact_name="Satyavati K", contact_phone="+91-98490-22001", preferred_language="te", status="ACTIVE")
    rc2 = ReliefCentre(code="RC-CYC-02", name="Anakapalle Cyclone Camp", latitude=17.6896, longitude=83.0024, capacity=600, current_occupancy=450, contact_name="Mohan Rao", contact_phone="+91-98490-22002", preferred_language="te", status="ACTIVE")
    db.add_all([rc1, rc2])

    s1 = Supplier(code="SUP-CYC-01", name="Coastal Relief Agro", latitude=17.7400, longitude=83.2500, contact_email="coastal@relief.example", reliability_score=0.88, lead_time_hours=5.0, status="DELAYED")
    s2 = Supplier(code="SUP-CYC-02", name="East Coast Medical Supply", latitude=17.6868, longitude=83.2185, contact_email="med@eastcoast.example", reliability_score=0.95, lead_time_hours=3.0, status="ACTIVE")
    db.add_all([s1, s2])
    db.flush()
    db.add_all([
        SupplierProduct(supplier_id=s1.id, item_name="Food Packets", category="FOOD", unit="packets", available_quantity=400.0, unit_price=65.0, lead_time_hours=6.0),
        SupplierProduct(supplier_id=s2.id, item_name="Medicines", category="MEDICAL", unit="kits", available_quantity=400.0, unit_price=450.0, lead_time_hours=3.0),
        SupplierProduct(supplier_id=s2.id, item_name="Drinking Water", category="WATER", unit="litres", available_quantity=3000.0, unit_price=15.0, lead_time_hours=3.0),
    ])

    d1 = Driver(name="Kiran V", license_number="AP31-2019-101", phone="+91-90002-00001")
    d2 = Driver(name="Nagesh B", license_number="AP31-2020-102", phone="+91-90002-00002")
    d3 = Driver(name="Raju P", license_number="AP31-2021-103", phone="+91-90002-00003")
    db.add_all([d1, d2, d3])
    db.flush()
    db.add_all([
        Vehicle(vehicle_code="VEH-CYC-01", vehicle_type="TRUCK", driver_id=d1.id, current_lat=17.7231, current_lng=83.3012, max_cargo_kg=4000.0, fuel_level_pct=78.0, status="AVAILABLE"),
        Vehicle(vehicle_code="VEH-CYC-02", vehicle_type="AMBULANCE", driver_id=d2.id, current_lat=17.7100, current_lng=83.2800, max_cargo_kg=700.0, fuel_level_pct=85.0, status="AVAILABLE"),
        Vehicle(vehicle_code="VEH-CYC-03", vehicle_type="BOAT", driver_id=d3.id, current_lat=17.8500, current_lng=83.4100, max_cargo_kg=900.0, fuel_level_pct=70.0, status="MAINTENANCE"),
    ])

    db.add_all([
        RoadRestriction(name="Beach Road Storm Surge Closure", restriction_type="FLOODED_ROAD", center_lat=17.7800, center_lng=83.3600, radius_km=2.5, severity="CRITICAL", is_active=True, notes="Coastal highway submerged due to storm surge"),
        RoadRestriction(name="Gosthani Bridge Structural Block", restriction_type="BLOCKED_BRIDGE", center_lat=17.8400, center_lng=83.4000, radius_km=1.2, severity="CRITICAL", is_active=True, notes="Bridge closed after gale winds"),
    ])

    inc = EmergencyIncident(
        incident_code="INC-CYC-002",
        title="Bay of Bengal Cyclone Landfall Emergency",
        description="Severe cyclonic storm causing coastal flooding, road closures, and medical supply deficits across Bheemunipatnam and Anakapalle.",
        disaster_type="CYCLONE",
        severity="CRITICAL",
        status="DETECTED",
        latitude=17.7900,
        longitude=83.3600,
        affected_population=1200,
        verification_status="SIMULATION",
        source="DEMO_SCENARIO_2",
        scenario_tag="CYCLONE_COASTAL",
        weather_snapshot={"rainfall_mm_hr": 62.0, "wind_kmh": 115.0, "temperature_c": 25.1, "source": "SIMULATED_SCENARIO"},
        required_resources=[
            {"item": "Drinking Water", "quantity": 2400, "unit": "litres", "priority": "CRITICAL"},
            {"item": "Food Packets", "quantity": 1200, "unit": "packets", "priority": "CRITICAL"},
            {"item": "Medicines", "quantity": 350, "unit": "kits", "priority": "CRITICAL"},
        ],
    )
    db.add(inc)
    db.flush()
    db.add_all([
        AffectedArea(incident_id=inc.id, name="Bheemunipatnam Coast", latitude=17.8902, longitude=83.4522, radius_km=5.0, affected_population=750, priority="CRITICAL", required_supplies=[{"item": "Drinking Water", "quantity": 1500, "unit": "litres"}, {"item": "Food Packets", "quantity": 750, "unit": "packets"}, {"item": "Medicines", "quantity": 220, "unit": "kits"}], accessibility_status="RESTRICTED"),
        AffectedArea(incident_id=inc.id, name="Anakapalle Lowlands", latitude=17.6896, longitude=83.0024, radius_km=4.0, affected_population=450, priority="HIGH", required_supplies=[{"item": "Drinking Water", "quantity": 900, "unit": "litres"}, {"item": "Food Packets", "quantity": 450, "unit": "packets"}, {"item": "Medicines", "quantity": 130, "unit": "kits"}], accessibility_status="ACCESSIBLE"),
    ])

    _set_system_state(db, "simulation", {"active_scenario": "CYCLONE_COASTAL", "status": "RUNNING", "tick": 0})
    db.commit()
    return {"scenario": "CYCLONE_COASTAL", "incident_id": inc.id, "incident_code": inc.incident_code}


def _seed_supply_chain_scenario(db: Session, users: Dict[str, User], today: date) -> dict:
    wh1 = Warehouse(code="WH-DEL-01", name="North Corridor Central Hub", latitude=28.6139, longitude=77.2090, address="Okhla Phase II, New Delhi", capacity_units=70000, manager_name="Karthik Reddy", status="LOW_STOCK")
    wh2 = Warehouse(code="WH-GUR-02", name="Manesar Backup Depot", latitude=28.3588, longitude=76.9380, address="IMT Manesar, Haryana", capacity_units=45000, manager_name="Suresh Babu", status="OPERATIONAL")
    db.add_all([wh1, wh2])
    db.flush()

    db.add_all([
        InventoryItem(warehouse_id=wh1.id, item_name="Drinking Water", category="WATER", unit="litres", quantity_available=300.0, min_threshold=1000.0, expiry_date=today + timedelta(days=90), unit_weight_kg=1.0),
        InventoryItem(warehouse_id=wh1.id, item_name="Medicines", category="MEDICAL", unit="kits", quantity_available=40.0, min_threshold=200.0, expiry_date=today + timedelta(days=60), unit_weight_kg=0.8),
        InventoryItem(warehouse_id=wh2.id, item_name="Food Packets", category="FOOD", unit="packets", quantity_available=400.0, min_threshold=500.0, expiry_date=today + timedelta(days=40), unit_weight_kg=0.5),
        InventoryItem(warehouse_id=wh2.id, item_name="Blankets", category="SHELTER", unit="units", quantity_available=150.0, min_threshold=250.0, unit_weight_kg=1.5),
    ])

    rc1 = ReliefCentre(code="RC-SCD-01", name="East Yamuna Distribution Camp", latitude=28.6500, longitude=77.2800, capacity=700, current_occupancy=600, contact_name="Sunita Verma", contact_phone="+91-98110-33001", preferred_language="hi", status="ACTIVE")
    rc2 = ReliefCentre(code="RC-SCD-02", name="Faridabad Transit Relief Post", latitude=28.4089, longitude=77.3178, capacity=500, current_occupancy=350, contact_name="Amitabh Tiwari", contact_phone="+91-98110-33002", preferred_language="hi", status="ACTIVE")
    db.add_all([rc1, rc2])

    s1 = Supplier(code="SUP-SCD-01", name="Northern Bottlers (Delayed)", latitude=28.7041, longitude=77.1025, contact_email="ops@northbottlers.example", reliability_score=0.72, lead_time_hours=18.0, status="DELAYED")
    s2 = Supplier(code="SUP-SCD-02", name="Capital Emergency Logistics", latitude=28.5355, longitude=77.3910, contact_email="supply@capitallogistics.example", reliability_score=0.91, lead_time_hours=6.0, status="ACTIVE")
    db.add_all([s1, s2])
    db.flush()
    db.add_all([
        SupplierProduct(supplier_id=s1.id, item_name="Drinking Water", category="WATER", unit="litres", available_quantity=1200.0, unit_price=16.0, lead_time_hours=18.0),
        SupplierProduct(supplier_id=s2.id, item_name="Drinking Water", category="WATER", unit="litres", available_quantity=2500.0, unit_price=19.0, lead_time_hours=6.0),
        SupplierProduct(supplier_id=s2.id, item_name="Medicines", category="MEDICAL", unit="kits", available_quantity=500.0, unit_price=480.0, lead_time_hours=5.0),
        SupplierProduct(supplier_id=s2.id, item_name="Food Packets", category="FOOD", unit="packets", available_quantity=1500.0, unit_price=60.0, lead_time_hours=6.0),
    ])

    d1 = Driver(name="Harish Kumar", license_number="DL01-2018-501", phone="+91-90003-00001")
    d2 = Driver(name="Manoj Yadav", license_number="DL01-2019-502", phone="+91-90003-00002")
    db.add_all([d1, d2])
    db.flush()
    db.add_all([
        Vehicle(vehicle_code="VEH-SCD-01", vehicle_type="MINI_TRUCK", driver_id=d1.id, current_lat=28.6139, current_lng=77.2090, max_cargo_kg=1800.0, fuel_level_pct=64.0, status="AVAILABLE"),
        Vehicle(vehicle_code="VEH-SCD-02", vehicle_type="TRUCK", driver_id=d2.id, current_lat=28.3588, current_lng=76.9380, max_cargo_kg=4000.0, fuel_level_pct=30.0, status="MAINTENANCE"),
    ])

    db.add(RoadRestriction(name="NH-24 Freight Bottleneck", restriction_type="RESTRICTED_AREA", center_lat=28.6300, center_lng=77.2500, radius_km=1.5, severity="HIGH", is_active=True, notes="Severe highway congestion delaying freight"))

    inc = EmergencyIncident(
        incident_code="INC-SCD-003",
        title="Regional Supply Chain & Freight Disruption",
        description="Severe warehouse stockout coupled with supplier lead-time delays and limited fleet capacity requiring priority reallocation.",
        disaster_type="SUPPLY_CHAIN_EMERGENCY",
        severity="HIGH",
        status="DETECTED",
        latitude=28.5700,
        longitude=77.2600,
        affected_population=950,
        verification_status="SIMULATION",
        source="DEMO_SCENARIO_3",
        scenario_tag="SUPPLY_CHAIN_DISRUPTION",
        weather_snapshot={"rainfall_mm_hr": 5.0, "wind_kmh": 18.0, "temperature_c": 31.2, "source": "SIMULATED_SCENARIO"},
        required_resources=[
            {"item": "Drinking Water", "quantity": 1900, "unit": "litres", "priority": "CRITICAL"},
            {"item": "Medicines", "quantity": 250, "unit": "kits", "priority": "HIGH"},
            {"item": "Food Packets", "quantity": 950, "unit": "packets", "priority": "HIGH"},
        ],
    )
    db.add(inc)
    db.flush()
    db.add_all([
        AffectedArea(incident_id=inc.id, name="East Yamuna Camp", latitude=28.6500, longitude=77.2800, radius_km=3.0, affected_population=600, priority="CRITICAL", required_supplies=[{"item": "Drinking Water", "quantity": 1200, "unit": "litres"}, {"item": "Medicines", "quantity": 160, "unit": "kits"}, {"item": "Food Packets", "quantity": 600, "unit": "packets"}], accessibility_status="RESTRICTED"),
        AffectedArea(incident_id=inc.id, name="Faridabad Relief Post", latitude=28.4089, longitude=77.3178, radius_km=3.0, affected_population=350, priority="HIGH", required_supplies=[{"item": "Drinking Water", "quantity": 700, "unit": "litres"}, {"item": "Medicines", "quantity": 90, "unit": "kits"}, {"item": "Food Packets", "quantity": 350, "unit": "packets"}], accessibility_status="ACCESSIBLE"),
    ])

    _set_system_state(db, "simulation", {"active_scenario": "SUPPLY_CHAIN_DISRUPTION", "status": "RUNNING", "tick": 0})
    db.commit()
    return {"scenario": "SUPPLY_CHAIN_DISRUPTION", "incident_id": inc.id, "incident_code": inc.incident_code}


def _set_system_state(db: Session, key: str, value: dict) -> None:
    st = db.query(SystemState).filter(SystemState.key == key).first()
    if st:
        st.value = value
    else:
        db.add(SystemState(key=key, value=value))
