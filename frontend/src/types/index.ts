export type LanguageCode = "en" | "hi" | "te" | "ta" | "kn" | "ml" | "bn" | "mr";

export type NavSection =
  | "overview"
  | "map"
  | "agents"
  | "incidents"
  | "inventory"
  | "suppliers"
  | "fleet"
  | "routes"
  | "orders"
  | "deliveries"
  | "analytics"
  | "communications"
  | "users"
  | "settings";

export interface Role {
  id: number;
  name: string;
  description?: string;
  permissions: string[];
}

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: Role;
  preferred_language: LanguageCode;
  organization?: string;
  is_active: boolean;
  created_at: string;
  last_login?: string;
}

export interface AffectedArea {
  id: number;
  name: string;
  latitude: number;
  longitude: number;
  radius_km: number;
  affected_population: number;
  priority: string;
  required_supplies: Array<{ item: string; quantity: number; unit: string }>;
  accessibility_status: string;
}

export interface Incident {
  id: number;
  incident_code: string;
  title: string;
  description?: string;
  disaster_type: string;
  severity: string;
  status: string;
  latitude: number;
  longitude: number;
  affected_population: number;
  verification_status: string;
  source: string;
  scenario_tag?: string;
  weather_snapshot?: Record<string, any>;
  required_resources: Array<{ item: string; quantity: number; unit: string; priority?: string }>;
  affected_areas: AffectedArea[];
  created_at: string;
}

export interface Warehouse {
  id: number;
  code: string;
  name: string;
  latitude: number;
  longitude: number;
  address?: string;
  capacity_units: number;
  manager_name?: string;
  contact_phone?: string;
  status: string;
}

export interface InventoryItem {
  id: number;
  warehouse_id: number;
  warehouse_name: string;
  warehouse_code: string;
  item_name: string;
  category: string;
  unit: string;
  quantity_available: number;
  quantity_reserved: number;
  min_threshold: number;
  expiry_date?: string | null;
  unit_weight_kg: number;
  is_low_stock: boolean;
  is_expired: boolean;
  is_expiring_soon: boolean;
  recommended_restock: number;
}

export interface SupplierProduct {
  id: number;
  item_name: string;
  category: string;
  unit: string;
  available_quantity: number;
  unit_price: number;
  currency: string;
  min_order_qty: number;
  lead_time_hours: number;
}

export interface Supplier {
  id: number;
  code: string;
  name: string;
  latitude: number;
  longitude: number;
  address?: string;
  contact_email?: string;
  contact_phone?: string;
  reliability_score: number;
  lead_time_hours: number;
  status: string;
  products: SupplierProduct[];
}

export interface Vehicle {
  id: number;
  vehicle_code: string;
  vehicle_type: string;
  driver?: { id: number; name: string; phone: string; license_number: string } | null;
  current_lat: number;
  current_lng: number;
  max_cargo_kg: number;
  current_cargo_kg: number;
  fuel_level_pct: number;
  status: string;
  current_assignment_id?: number | null;
  eta_minutes?: number | null;
  gps_source: string;
  is_simulated_gps: boolean;
}

export interface RoadRestriction {
  id: number;
  name: string;
  restriction_type: string;
  center_lat: number;
  center_lng: number;
  radius_km: number;
  severity: string;
  is_active: boolean;
  notes?: string;
}

export interface ReliefCentre {
  id: number;
  code: string;
  name: string;
  latitude: number;
  longitude: number;
  capacity: number;
  current_occupancy: number;
  contact_name?: string;
  contact_phone?: string;
  preferred_language: LanguageCode;
  status: string;
}

export interface DeliveryOrder {
  id: number;
  order_number: string;
  incident_id?: number | null;
  warehouse_id: number;
  warehouse_name: string;
  relief_centre_id: number;
  relief_centre_name: string;
  vehicle_id?: number | null;
  vehicle_code?: string | null;
  vehicle_type?: string | null;
  route?: {
    id: number;
    route_code: string;
    distance_km: number;
    duration_minutes: number;
    safety_status: string;
    polyline_geojson: { type: string; coordinates: number[][] };
    avoided_zones: Array<{ id?: number; name?: string; type?: string }>;
  } | null;
  status: string;
  priority: string;
  total_weight_kg: number;
  approval_id?: number | null;
  estimated_arrival?: string | null;
  actual_arrival?: string | null;
  proof_of_delivery?: Record<string, any> | null;
  items: Array<{ id: number; item_name: string; quantity: number; unit: string; weight_kg: number }>;
  created_at: string;
}

export interface AgentInfo {
  agent_name: string;
  role: string;
  online: boolean;
  current_task: string;
  last_execution_time?: string | null;
  current_incident_id?: number | null;
  task_status: string;
  retry_count: number;
  error?: string | null;
  tool_results: Array<{ tool_name: string; success: boolean; summary: string; data: any }>;
}

export interface ApprovalRecord {
  id: number;
  approval_type: string;
  entity_type: string;
  entity_id: number;
  title: string;
  description?: string;
  payload: Record<string, any>;
  status: string;
  decided_by_name?: string | null;
  decision_reason?: string | null;
  created_at: string;
  decided_at?: string | null;
}
