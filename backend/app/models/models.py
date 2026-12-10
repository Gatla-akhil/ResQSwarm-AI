from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import relationship
from app.database.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Role(Base):
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(64), unique=True, nullable=False, index=True)
    description = Column(String(255), nullable=True)
    permissions = Column(JSON, nullable=False, default=list)

    users = relationship("User", back_populates="role")


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    full_name = Column(String(255), nullable=False)
    hashed_password = Column(String(255), nullable=False)
    role_id = Column(Integer, ForeignKey("roles.id"), nullable=False)
    preferred_language = Column(String(10), nullable=False, default="en")
    organization = Column(String(255), nullable=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=True)
    warehouse_id = Column(Integer, ForeignKey("warehouses.id"), nullable=True)
    relief_centre_id = Column(Integer, ForeignKey("relief_centres.id"), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_login = Column(DateTime(timezone=True), nullable=True)

    role = relationship("Role", back_populates="users")


class EmergencyIncident(Base):
    __tablename__ = "emergency_incidents"

    id = Column(Integer, primary_key=True, index=True)
    incident_code = Column(String(32), unique=True, nullable=False, index=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    disaster_type = Column(String(64), nullable=False, index=True)
    severity = Column(String(32), nullable=False, default="MODERATE", index=True)
    status = Column(String(48), nullable=False, default="DETECTED", index=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    affected_population = Column(Integer, nullable=False, default=0)
    verification_status = Column(String(48), nullable=False, default="UNVERIFIED_USER_REPORT")
    source = Column(String(64), nullable=False, default="MANUAL_REPORT")
    scenario_tag = Column(String(64), nullable=True, index=True)
    weather_snapshot = Column(JSON, nullable=True)
    required_resources = Column(JSON, nullable=False, default=list)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    affected_areas = relationship("AffectedArea", back_populates="incident", cascade="all, delete-orphan")


class AffectedArea(Base):
    __tablename__ = "affected_areas"

    id = Column(Integer, primary_key=True, index=True)
    incident_id = Column(Integer, ForeignKey("emergency_incidents.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    radius_km = Column(Float, nullable=False, default=5.0)
    affected_population = Column(Integer, nullable=False, default=0)
    priority = Column(String(32), nullable=False, default="HIGH")
    required_supplies = Column(JSON, nullable=False, default=list)
    accessibility_status = Column(String(32), nullable=False, default="ACCESSIBLE")

    incident = relationship("EmergencyIncident", back_populates="affected_areas")


class ReliefCentre(Base):
    __tablename__ = "relief_centres"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(32), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=False)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    address = Column(String(500), nullable=True)
    capacity = Column(Integer, nullable=False, default=500)
    current_occupancy = Column(Integer, nullable=False, default=0)
    contact_name = Column(String(255), nullable=True)
    contact_phone = Column(String(64), nullable=True)
    preferred_language = Column(String(10), nullable=False, default="en")
    status = Column(String(32), nullable=False, default="ACTIVE")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class Warehouse(Base):
    __tablename__ = "warehouses"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(32), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=False)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    address = Column(String(500), nullable=True)
    capacity_units = Column(Integer, nullable=False, default=50000)
    manager_name = Column(String(255), nullable=True)
    contact_phone = Column(String(64), nullable=True)
    status = Column(String(32), nullable=False, default="OPERATIONAL")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    inventory_items = relationship("InventoryItem", back_populates="warehouse", cascade="all, delete-orphan")


class InventoryItem(Base):
    __tablename__ = "inventory_items"
    __table_args__ = (
        CheckConstraint("quantity_available >= 0", name="ck_inv_available_non_neg"),
        CheckConstraint("quantity_reserved >= 0", name="ck_inv_reserved_non_neg"),
        Index("ix_inv_warehouse_item", "warehouse_id", "item_name"),
    )

    id = Column(Integer, primary_key=True, index=True)
    warehouse_id = Column(Integer, ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False, index=True)
    item_name = Column(String(128), nullable=False, index=True)
    category = Column(String(64), nullable=False)
    unit = Column(String(32), nullable=False, default="units")
    quantity_available = Column(Float, nullable=False, default=0.0)
    quantity_reserved = Column(Float, nullable=False, default=0.0)
    min_threshold = Column(Float, nullable=False, default=100.0)
    expiry_date = Column(Date, nullable=True)
    unit_weight_kg = Column(Float, nullable=False, default=1.0)
    version = Column(Integer, nullable=False, default=1)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    warehouse = relationship("Warehouse", back_populates="inventory_items")


class InventoryTransaction(Base):
    __tablename__ = "inventory_transactions"

    id = Column(Integer, primary_key=True, index=True)
    inventory_item_id = Column(Integer, ForeignKey("inventory_items.id", ondelete="CASCADE"), nullable=False, index=True)
    warehouse_id = Column(Integer, ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False, index=True)
    transaction_type = Column(String(32), nullable=False)
    quantity = Column(Float, nullable=False)
    balance_after = Column(Float, nullable=False)
    reference_id = Column(String(64), nullable=True)
    notes = Column(Text, nullable=True)
    performed_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class Supplier(Base):
    __tablename__ = "suppliers"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(32), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=False)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    address = Column(String(500), nullable=True)
    contact_email = Column(String(255), nullable=True)
    contact_phone = Column(String(64), nullable=True)
    reliability_score = Column(Float, nullable=False, default=0.95)
    lead_time_hours = Column(Float, nullable=False, default=6.0)
    status = Column(String(32), nullable=False, default="ACTIVE")
    api_endpoint = Column(String(500), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    products = relationship("SupplierProduct", back_populates="supplier", cascade="all, delete-orphan")


class SupplierProduct(Base):
    __tablename__ = "supplier_products"

    id = Column(Integer, primary_key=True, index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False, index=True)
    item_name = Column(String(128), nullable=False, index=True)
    category = Column(String(64), nullable=False)
    unit = Column(String(32), nullable=False, default="units")
    available_quantity = Column(Float, nullable=False, default=0.0)
    unit_price = Column(Float, nullable=False, default=0.0)
    currency = Column(String(10), nullable=False, default="INR")
    min_order_qty = Column(Float, nullable=False, default=1.0)
    lead_time_hours = Column(Float, nullable=False, default=4.0)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    supplier = relationship("Supplier", back_populates="products")


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"

    id = Column(Integer, primary_key=True, index=True)
    po_number = Column(String(48), unique=True, nullable=False, index=True)
    incident_id = Column(Integer, ForeignKey("emergency_incidents.id"), nullable=True, index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=False, index=True)
    idempotency_key = Column(String(128), unique=True, nullable=False, index=True)
    status = Column(String(32), nullable=False, default="PENDING_APPROVAL", index=True)
    total_cost = Column(Float, nullable=False, default=0.0)
    currency = Column(String(10), nullable=False, default="INR")
    items = Column(JSON, nullable=False, default=list)
    approval_id = Column(Integer, ForeignKey("approvals.id"), nullable=True)
    supplier_notes = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    confirmed_at = Column(DateTime(timezone=True), nullable=True)


class Driver(Base):
    __tablename__ = "drivers"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    license_number = Column(String(64), unique=True, nullable=False)
    phone = Column(String(64), nullable=False)
    status = Column(String(32), nullable=False, default="ACTIVE")

    vehicles = relationship("Vehicle", back_populates="driver")


class Vehicle(Base):
    __tablename__ = "vehicles"
    __table_args__ = (
        CheckConstraint("current_cargo_kg >= 0", name="ck_veh_cargo_non_neg"),
        CheckConstraint("current_cargo_kg <= max_cargo_kg", name="ck_veh_cargo_max"),
    )

    id = Column(Integer, primary_key=True, index=True)
    vehicle_code = Column(String(32), unique=True, nullable=False, index=True)
    vehicle_type = Column(String(32), nullable=False, index=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=True)
    current_lat = Column(Float, nullable=False)
    current_lng = Column(Float, nullable=False)
    max_cargo_kg = Column(Float, nullable=False, default=2000.0)
    current_cargo_kg = Column(Float, nullable=False, default=0.0)
    fuel_level_pct = Column(Float, nullable=False, default=100.0)
    status = Column(String(32), nullable=False, default="AVAILABLE", index=True)
    current_assignment_id = Column(Integer, nullable=True)
    eta_minutes = Column(Integer, nullable=True)
    gps_source = Column(String(32), nullable=False, default="SIMULATED")
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    driver = relationship("Driver", back_populates="vehicles")


class GPSLocation(Base):
    __tablename__ = "gps_locations"

    id = Column(Integer, primary_key=True, index=True)
    vehicle_id = Column(Integer, ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False, index=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    speed_kmh = Column(Float, nullable=False, default=0.0)
    heading = Column(Float, nullable=False, default=0.0)
    source = Column(String(32), nullable=False, default="SIMULATED")
    recorded_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)


class RoadRestriction(Base):
    __tablename__ = "road_restrictions"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    restriction_type = Column(String(48), nullable=False, index=True)
    geometry_geojson = Column(JSON, nullable=True)
    center_lat = Column(Float, nullable=False)
    center_lng = Column(Float, nullable=False)
    radius_km = Column(Float, nullable=False, default=1.5)
    severity = Column(String(32), nullable=False, default="HIGH")
    is_active = Column(Boolean, nullable=False, default=True, index=True)
    notes = Column(Text, nullable=True)
    reported_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class Route(Base):
    __tablename__ = "routes"

    id = Column(Integer, primary_key=True, index=True)
    route_code = Column(String(48), unique=True, nullable=False, index=True)
    origin_lat = Column(Float, nullable=False)
    origin_lng = Column(Float, nullable=False)
    dest_lat = Column(Float, nullable=False)
    dest_lng = Column(Float, nullable=False)
    distance_km = Column(Float, nullable=False)
    duration_minutes = Column(Float, nullable=False)
    polyline_geojson = Column(JSON, nullable=False)
    safety_status = Column(String(32), nullable=False, default="UNVERIFIED")
    provider = Column(String(32), nullable=False, default="osrm")
    avoided_zones = Column(JSON, nullable=False, default=list)
    alternative_routes = Column(JSON, nullable=False, default=list)
    requires_human_approval = Column(Boolean, nullable=False, default=True)
    approved_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class DeliveryOrder(Base):
    __tablename__ = "delivery_orders"

    id = Column(Integer, primary_key=True, index=True)
    order_number = Column(String(48), unique=True, nullable=False, index=True)
    incident_id = Column(Integer, ForeignKey("emergency_incidents.id"), nullable=True, index=True)
    warehouse_id = Column(Integer, ForeignKey("warehouses.id"), nullable=False)
    relief_centre_id = Column(Integer, ForeignKey("relief_centres.id"), nullable=False)
    vehicle_id = Column(Integer, ForeignKey("vehicles.id"), nullable=True)
    route_id = Column(Integer, ForeignKey("routes.id"), nullable=True)
    idempotency_key = Column(String(128), unique=True, nullable=False, index=True)
    status = Column(String(32), nullable=False, default="PROPOSED", index=True)
    priority = Column(String(32), nullable=False, default="HIGH")
    total_weight_kg = Column(Float, nullable=False, default=0.0)
    estimated_arrival = Column(DateTime(timezone=True), nullable=True)
    actual_arrival = Column(DateTime(timezone=True), nullable=True)
    proof_of_delivery = Column(JSON, nullable=True)
    approval_id = Column(Integer, ForeignKey("approvals.id"), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    items = relationship("DeliveryItem", back_populates="delivery_order", cascade="all, delete-orphan")


class DeliveryItem(Base):
    __tablename__ = "delivery_items"

    id = Column(Integer, primary_key=True, index=True)
    delivery_order_id = Column(Integer, ForeignKey("delivery_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    inventory_item_id = Column(Integer, ForeignKey("inventory_items.id"), nullable=True)
    item_name = Column(String(128), nullable=False)
    quantity = Column(Float, nullable=False)
    unit = Column(String(32), nullable=False)
    weight_kg = Column(Float, nullable=False, default=0.0)

    delivery_order = relationship("DeliveryOrder", back_populates="items")


class AgentExecution(Base):
    __tablename__ = "agent_executions"

    id = Column(Integer, primary_key=True, index=True)
    execution_id = Column(String(64), unique=True, nullable=False, index=True)
    incident_id = Column(Integer, ForeignKey("emergency_incidents.id"), nullable=True, index=True)
    orchestrator_status = Column(String(32), nullable=False, default="RUNNING")
    shared_state = Column(JSON, nullable=False, default=dict)
    total_steps = Column(Integer, nullable=False, default=0)
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    tasks = relationship("AgentTask", back_populates="execution", cascade="all, delete-orphan")


class AgentTask(Base):
    __tablename__ = "agent_tasks"

    id = Column(Integer, primary_key=True, index=True)
    execution_id = Column(String(64), ForeignKey("agent_executions.execution_id", ondelete="CASCADE"), nullable=False, index=True)
    agent_name = Column(String(64), nullable=False, index=True)
    step_order = Column(Integer, nullable=False, default=1)
    status = Column(String(32), nullable=False, default="PENDING")
    input_payload = Column(JSON, nullable=False, default=dict)
    output_payload = Column(JSON, nullable=True)
    decision_explanation = Column(Text, nullable=True)
    tool_results = Column(JSON, nullable=False, default=list)
    retry_count = Column(Integer, nullable=False, default=0)
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    execution = relationship("AgentExecution", back_populates="tasks")


class Approval(Base):
    __tablename__ = "approvals"

    id = Column(Integer, primary_key=True, index=True)
    approval_type = Column(String(48), nullable=False, index=True)
    entity_type = Column(String(48), nullable=False)
    entity_id = Column(Integer, nullable=False)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    payload = Column(JSON, nullable=False, default=dict)
    status = Column(String(32), nullable=False, default="PENDING", index=True)
    requested_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    decided_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    decision_reason = Column(Text, nullable=True)
    idempotency_key = Column(String(128), unique=True, nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    decided_at = Column(DateTime(timezone=True), nullable=True)


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    incident_id = Column(Integer, ForeignKey("emergency_incidents.id"), nullable=True, index=True)
    relief_centre_id = Column(Integer, ForeignKey("relief_centres.id"), nullable=True)
    recipient_role = Column(String(64), nullable=True)
    channel = Column(String(32), nullable=False, default="DASHBOARD")
    canonical_message = Column(JSON, nullable=False, default=dict)
    translations = Column(JSON, nullable=False, default=dict)
    source_language = Column(String(10), nullable=False, default="en")
    target_language = Column(String(10), nullable=False, default="en")
    status = Column(String(32), nullable=False, default="SENT")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    user_email = Column(String(255), nullable=True)
    user_role = Column(String(64), nullable=True)
    action = Column(String(128), nullable=False, index=True)
    resource_type = Column(String(64), nullable=False)
    resource_id = Column(String(64), nullable=True)
    details = Column(JSON, nullable=True)
    ip_address = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)


class SystemState(Base):
    __tablename__ = "system_states"

    key = Column(String(128), primary_key=True)
    value = Column(JSON, nullable=False, default=dict)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
