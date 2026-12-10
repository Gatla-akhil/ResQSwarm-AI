import React, { useState } from "react";
import { CheckCircle2, Navigation, Route as RouteIcon, ShieldAlert, Truck } from "lucide-react";
import { apiRequest } from "../services/api";
import {
  DeliveryOrder,
  InventoryItem,
  LanguageCode,
  ReliefCentre,
  RoadRestriction,
  Vehicle,
  Warehouse,
} from "../types";
import { translate } from "../i18n/translations";

interface Props {
  language: LanguageCode;
  mode: "routes" | "orders" | "deliveries";
  warehouses: Warehouse[];
  reliefCentres: ReliefCentre[];
  vehicles: Vehicle[];
  inventory: InventoryItem[];
  restrictions: RoadRestriction[];
  deliveries: DeliveryOrder[];
  routes: any[];
  autoGps?: boolean;
  onToggleAutoGps?: () => void;
  onRefresh: () => Promise<void>;
}

export const DeliveriesAndRoutesPanel: React.FC<Props> = ({
  language,
  mode,
  warehouses,
  reliefCentres,
  vehicles,
  inventory,
  restrictions,
  deliveries,
  routes,
  autoGps = false,
  onToggleAutoGps,
  onRefresh,
}) => {
  const t = (k: string) => translate(language, k);
  const [error, setError] = useState<string | null>(null);
  const [calcResult, setCalcResult] = useState<any>(null);
  const [routeReq, setRouteReq] = useState({
    origin_lat: warehouses[0]?.latitude || 17.4018,
    origin_lng: warehouses[0]?.longitude || 78.5602,
    dest_lat: reliefCentres[0]?.latitude || 17.392,
    dest_lng: reliefCentres[0]?.longitude || 78.518,
    vehicle_type: "TRUCK",
  });
  const [zoneForm, setZoneForm] = useState({
    name: "",
    restriction_type: "FLOODED_ROAD",
    center_lat: 17.38,
    center_lng: 78.5,
    radius_km: 1.2,
    severity: "HIGH",
    notes: "",
  });
  const [orderForm, setOrderForm] = useState({
    warehouse_id: warehouses[0]?.id || 1,
    relief_centre_id: reliefCentres[0]?.id || 1,
    vehicle_id: vehicles.find((v) => v.status === "AVAILABLE")?.id || vehicles[0]?.id || 1,
    inventory_item_id: inventory[0]?.id || 1,
    quantity: 100,
    priority: "HIGH",
  });
  const [podReceiver, setPodReceiver] = useState<Record<number, string>>({});

  const handleCalculateRoute = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const res = await apiRequest("/api/routes/calculate", { method: "POST", body: JSON.stringify(routeReq) });
      setCalcResult(res);
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleAddRestriction = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/routes/restrictions", { method: "POST", body: JSON.stringify(zoneForm) });
      setZoneForm({ ...zoneForm, name: "", notes: "" });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleToggleRestriction = async (r: RoadRestriction) => {
    await apiRequest(`/api/routes/restrictions/${r.id}`, {
      method: "PATCH",
      body: JSON.stringify({ is_active: !r.is_active }),
    });
    await onRefresh();
  };

  const handleCreateOrder = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/deliveries", {
        method: "POST",
        body: JSON.stringify({
          warehouse_id: Number(orderForm.warehouse_id),
          relief_centre_id: Number(orderForm.relief_centre_id),
          vehicle_id: Number(orderForm.vehicle_id),
          priority: orderForm.priority,
          idempotency_key: `ui-dlv-${Date.now()}`,
          items: [{ inventory_item_id: Number(orderForm.inventory_item_id), quantity: Number(orderForm.quantity) }],
        }),
      });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleTickGps = async () => {
    setError(null);
    try {
      await apiRequest("/api/analytics/simulation/control", {
        method: "POST",
        body: JSON.stringify({ action: "TICK_GPS" }),
      });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleConfirmDelivery = async (id: number) => {
    setError(null);
    try {
      await apiRequest(`/api/deliveries/${id}/confirm`, {
        method: "POST",
        body: JSON.stringify({
          received_by: podReceiver[id] || "Camp Coordinator",
          condition: "GOOD",
          notes: "Delivered and verified",
        }),
      });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleApproveDispatch = async (approvalId: number) => {
    setError(null);
    try {
      await apiRequest(`/api/agents/approvals/${approvalId}/decide`, {
        method: "POST",
        body: JSON.stringify({ decision: "APPROVED", reason: "Approved from Relief Orders view" }),
      });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  if (mode === "routes") {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        {error && <div className="alert-banner alert-error">{error}</div>}
        <div className="grid-2">
          <form className="card" onSubmit={handleCalculateRoute}>
            <div className="card-title"><RouteIcon size={15} /> {t("calculateRoute")}</div>
            <div className="form-grid">
              <input className="input" type="number" step="0.0001" value={routeReq.origin_lat} onChange={(e) => setRouteReq({ ...routeReq, origin_lat: Number(e.target.value) })} placeholder="Origin Lat" />
              <input className="input" type="number" step="0.0001" value={routeReq.origin_lng} onChange={(e) => setRouteReq({ ...routeReq, origin_lng: Number(e.target.value) })} placeholder="Origin Lng" />
              <input className="input" type="number" step="0.0001" value={routeReq.dest_lat} onChange={(e) => setRouteReq({ ...routeReq, dest_lat: Number(e.target.value) })} placeholder="Dest Lat" />
              <input className="input" type="number" step="0.0001" value={routeReq.dest_lng} onChange={(e) => setRouteReq({ ...routeReq, dest_lng: Number(e.target.value) })} placeholder="Dest Lng" />
              <select className="select" value={routeReq.vehicle_type} onChange={(e) => setRouteReq({ ...routeReq, vehicle_type: e.target.value })}>
                <option value="TRUCK">TRUCK</option>
                <option value="BOAT">BOAT (Flood-capable)</option>
                <option value="AMBULANCE">AMBULANCE</option>
              </select>
            </div>
            <button className="btn btn-primary" type="submit">{t("calculateRoute")}</button>
            {calcResult && (
              <div style={{ marginTop: 12, padding: 10, border: "1px solid var(--border)", borderRadius: 8, fontSize: 12 }}>
                <div><strong>{calcResult.route_code}</strong> · {calcResult.distance_km} km · {calcResult.duration_minutes} min</div>
                <div>Provider: {calcResult.provider} · Safety: <span className={`badge ${calcResult.safety_status === "RESTRICTED_AVOIDED" ? "badge-ok" : "badge-warning"}`}>{calcResult.safety_status}</span></div>
                {calcResult.avoided_zones?.length > 0 && <div>Avoided: {calcResult.avoided_zones.map((z: any) => z.name).join(", ")}</div>}
                {calcResult.warning && <div style={{ color: "#fbbf24", marginTop: 4 }}>{calcResult.warning}</div>}
              </div>
            )}
          </form>

          <form className="card" onSubmit={handleAddRestriction}>
            <div className="card-title"><ShieldAlert size={15} /> {t("markRestriction")}</div>
            <div className="form-grid">
              <input className="input" placeholder="Zone / Road Name" value={zoneForm.name} onChange={(e) => setZoneForm({ ...zoneForm, name: e.target.value })} required />
              <select className="select" value={zoneForm.restriction_type} onChange={(e) => setZoneForm({ ...zoneForm, restriction_type: e.target.value })}>
                <option value="FLOODED_ROAD">FLOODED_ROAD</option>
                <option value="BLOCKED_BRIDGE">BLOCKED_BRIDGE</option>
                <option value="RESTRICTED_AREA">RESTRICTED_AREA</option>
                <option value="UNSAFE_ROAD">UNSAFE_ROAD</option>
                <option value="RELIEF_CORRIDOR">RELIEF_CORRIDOR</option>
              </select>
              <input className="input" type="number" step="0.0001" value={zoneForm.center_lat} onChange={(e) => setZoneForm({ ...zoneForm, center_lat: Number(e.target.value) })} placeholder="Center Lat" />
              <input className="input" type="number" step="0.0001" value={zoneForm.center_lng} onChange={(e) => setZoneForm({ ...zoneForm, center_lng: Number(e.target.value) })} placeholder="Center Lng" />
              <input className="input" type="number" step="0.1" value={zoneForm.radius_km} onChange={(e) => setZoneForm({ ...zoneForm, radius_km: Number(e.target.value) })} placeholder="Radius km" />
              <input className="input" placeholder="Notes" value={zoneForm.notes} onChange={(e) => setZoneForm({ ...zoneForm, notes: e.target.value })} />
            </div>
            <button className="btn btn-primary" type="submit">{t("markRestriction")}</button>
          </form>
        </div>

        <div className="card">
          <div className="card-title">Affected Zones & Road Restrictions ({restrictions.length})</div>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Name</th><th>Type</th><th>Center</th><th>Radius</th><th>Status</th><th>{t("actions")}</th></tr></thead>
              <tbody>
                {restrictions.map((r) => (
                  <tr key={r.id}>
                    <td><strong>{r.name}</strong><div style={{ fontSize: 11, color: "var(--text-secondary)" }}>{r.notes}</div></td>
                    <td><span className="badge badge-info">{r.restriction_type}</span></td>
                    <td className="mono">{r.center_lat.toFixed(4)}, {r.center_lng.toFixed(4)}</td>
                    <td className="mono">{r.radius_km} km</td>
                    <td><span className={`badge ${r.is_active ? "badge-danger" : "badge-muted"}`}>{r.is_active ? "ACTIVE" : "CLEARED"}</span></td>
                    <td>
                      <button className="btn btn-sm" onClick={() => handleToggleRestriction(r)}>
                        {r.is_active ? "Mark Cleared" : "Reactivate"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card">
          <div className="card-title">Calculated Routes ({routes.length})</div>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Code</th><th>Distance</th><th>ETA</th><th>Provider</th><th>Safety Status</th><th>Avoided Zones</th></tr></thead>
              <tbody>
                {routes.slice(0, 10).map((rt) => (
                  <tr key={rt.id}>
                    <td className="mono">{rt.route_code}</td>
                    <td className="mono">{rt.distance_km} km</td>
                    <td className="mono">{rt.duration_minutes} min</td>
                    <td>{rt.provider}</td>
                    <td><span className={`badge ${rt.safety_status === "VERIFIED_SAFE" || rt.safety_status === "RESTRICTED_AVOIDED" ? "badge-ok" : "badge-warning"}`}>{rt.safety_status}</span></td>
                    <td style={{ fontSize: 12 }}>{(rt.avoided_zones || []).map((z: any) => z.name).join(", ") || "None"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {error && <div className="alert-banner alert-error">{error}</div>}

      {mode === "orders" && (
        <form className="card" onSubmit={handleCreateOrder}>
          <div className="card-title"><Truck size={15} /> {t("createOrder")} (Requires Human Approval)</div>
          <div className="form-grid">
            <select className="select" value={orderForm.warehouse_id} onChange={(e) => setOrderForm({ ...orderForm, warehouse_id: Number(e.target.value) })}>
              {warehouses.map((w) => <option key={w.id} value={w.id}>{w.code} — {w.name}</option>)}
            </select>
            <select className="select" value={orderForm.relief_centre_id} onChange={(e) => setOrderForm({ ...orderForm, relief_centre_id: Number(e.target.value) })}>
              {reliefCentres.map((rc) => <option key={rc.id} value={rc.id}>{rc.code} — {rc.name}</option>)}
            </select>
            <select className="select" value={orderForm.vehicle_id} onChange={(e) => setOrderForm({ ...orderForm, vehicle_id: Number(e.target.value) })}>
              {vehicles.map((v) => <option key={v.id} value={v.id}>{v.vehicle_code} ({v.vehicle_type}, {v.max_cargo_kg}kg, {v.status})</option>)}
            </select>
            <select className="select" value={orderForm.inventory_item_id} onChange={(e) => setOrderForm({ ...orderForm, inventory_item_id: Number(e.target.value) })}>
              {inventory.map((i) => <option key={i.id} value={i.id}>{i.item_name} ({i.warehouse_code}: {i.quantity_available} {i.unit})</option>)}
            </select>
            <input className="input" type="number" min="1" value={orderForm.quantity} onChange={(e) => setOrderForm({ ...orderForm, quantity: Number(e.target.value) })} placeholder="Quantity" />
            <select className="select" value={orderForm.priority} onChange={(e) => setOrderForm({ ...orderForm, priority: e.target.value })}>
              <option value="CRITICAL">CRITICAL</option>
              <option value="HIGH">HIGH</option>
              <option value="MODERATE">MODERATE</option>
            </select>
          </div>
          <button className="btn btn-primary" type="submit">{t("createOrder")}</button>
        </form>
      )}

      {mode === "deliveries" && (
        <div className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
          <div>
            <strong>Live GPS Delivery Tracking</strong>
            <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
              Advance simulated GPS vehicles along their safe routes and record Proof of Delivery at Relief Centres.
            </div>
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            {onToggleAutoGps && (
              <button className={`btn ${autoGps ? "btn-success" : ""}`} onClick={onToggleAutoGps}>
                {autoGps ? "Auto-GPS: ON (4s)" : "Auto-GPS: OFF"}
              </button>
            )}
            <button className="btn btn-primary" onClick={handleTickGps}>
              <Navigation size={14} /> {t("tickGps")}
            </button>
          </div>
        </div>
      )}

      <div className="card">
        <div className="card-title">{mode === "orders" ? t("nav_orders") : t("nav_deliveries")} ({deliveries.length})</div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Order #</th>
                <th>From → To</th>
                <th>Vehicle & Cargo</th>
                <th>Route Safety</th>
                <th>Supplies</th>
                <th>Status</th>
                <th>Proof of Delivery / {t("actions")}</th>
              </tr>
            </thead>
            <tbody>
              {deliveries.length === 0 && <tr><td colSpan={7} style={{ color: "var(--text-secondary)" }}>{t("noData")}</td></tr>}
              {deliveries.map((d) => (
                <tr key={d.id}>
                  <td className="mono"><strong>{d.order_number}</strong><div><span className="badge badge-info">{d.priority}</span></div></td>
                  <td>{d.warehouse_name} → <strong>{d.relief_centre_name}</strong></td>
                  <td className="mono">{d.vehicle_code || "Unassigned"}<div style={{ fontSize: 11 }}>{d.total_weight_kg} kg</div></td>
                  <td>
                    {d.route ? (
                      <>
                        <span className={`badge ${d.route.safety_status === "VERIFIED_SAFE" || d.route.safety_status === "RESTRICTED_AVOIDED" ? "badge-ok" : "badge-warning"}`}>
                          {d.route.safety_status}
                        </span>
                        <div style={{ fontSize: 11 }}>{d.route.distance_km} km · {d.route.duration_minutes} min</div>
                      </>
                    ) : "—"}
                  </td>
                  <td style={{ fontSize: 12 }}>
                    {d.items.map((it) => `${it.item_name}: ${it.quantity} ${it.unit}`).join(", ")}
                  </td>
                  <td>
                    <span className={`badge ${d.status === "CONFIRMED" || d.status === "DELIVERED" ? "badge-ok" : d.status === "IN_TRANSIT" || d.status === "DISPATCHED" ? "badge-info" : "badge-warning"}`}>
                      {d.status}
                    </span>
                  </td>
                  <td>
                    {["DISPATCHED", "IN_TRANSIT", "DELIVERED", "APPROVED"].includes(d.status) ? (
                      <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                        <input
                          className="input"
                          style={{ width: 120, padding: "4px 6px" }}
                          placeholder="Receiver Name"
                          value={podReceiver[d.id] || ""}
                          onChange={(e) => setPodReceiver({ ...podReceiver, [d.id]: e.target.value })}
                        />
                        <button className="btn btn-success btn-sm" onClick={() => handleConfirmDelivery(d.id)}>
                          <CheckCircle2 size={12} /> {t("confirmDelivery")}
                        </button>
                      </div>
                    ) : d.proof_of_delivery ? (
                      <span style={{ fontSize: 11, color: "#4ade80" }}>
                        Signed by {d.proof_of_delivery.received_by}
                      </span>
                    ) : d.status === "PENDING_APPROVAL" && d.approval_id ? (
                      <button className="btn btn-success btn-sm" onClick={() => handleApproveDispatch(d.approval_id!)}>
                        <CheckCircle2 size={12} /> Approve & Dispatch
                      </button>
                    ) : (
                      <span style={{ fontSize: 11, color: "var(--text-secondary)" }}>Awaiting Approval</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
