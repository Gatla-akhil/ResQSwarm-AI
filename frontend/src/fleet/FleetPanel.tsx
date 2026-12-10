import React, { useState } from "react";
import { MapPin, Plus, Truck } from "lucide-react";
import { apiRequest } from "../services/api";
import { LanguageCode, Vehicle } from "../types";
import { translate } from "../i18n/translations";

interface Props {
  language: LanguageCode;
  vehicles: Vehicle[];
  onRefresh: () => Promise<void>;
}

export const FleetPanel: React.FC<Props> = ({ language, vehicles, onRefresh }) => {
  const t = (k: string) => translate(language, k);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<any[]>([]);
  const [selectedCode, setSelectedCode] = useState<string>("");
  const [form, setForm] = useState({
    vehicle_code: "",
    vehicle_type: "TRUCK",
    driver_name: "",
    driver_phone: "",
    current_lat: 17.39,
    current_lng: 78.52,
    max_cargo_kg: 3000,
    fuel_level_pct: 90,
  });

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/vehicles", { method: "POST", body: JSON.stringify(form) });
      setForm({ ...form, vehicle_code: "", driver_name: "", driver_phone: "" });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleStatusChange = async (id: number, status: string) => {
    setError(null);
    try {
      await apiRequest(`/api/vehicles/${id}/status`, { method: "PATCH", body: JSON.stringify({ status }) });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleNudgeGps = async (v: Vehicle) => {
    setError(null);
    try {
      await apiRequest(`/api/vehicles/${v.id}/location`, {
        method: "PATCH",
        body: JSON.stringify({
          latitude: Number((v.current_lat + 0.005).toFixed(6)),
          longitude: Number((v.current_lng + 0.005).toFixed(6)),
          speed_kmh: 35,
          source: "SIMULATED",
        }),
      });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const loadHistory = async (v: Vehicle) => {
    const rows = await apiRequest(`/api/vehicles/${v.id}/history`);
    setHistory(rows);
    setSelectedCode(v.vehicle_code);
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {error && <div className="alert-banner alert-error">{error}</div>}

      <form className="card" onSubmit={handleRegister}>
        <div className="card-title"><Plus size={15} /> {t("registerVehicle")}</div>
        <div className="form-grid">
          <input className="input" placeholder="Vehicle Code (e.g. VEH-HYD-09)" value={form.vehicle_code} onChange={(e) => setForm({ ...form, vehicle_code: e.target.value })} required />
          <select className="select" value={form.vehicle_type} onChange={(e) => setForm({ ...form, vehicle_type: e.target.value })}>
            <option value="TRUCK">TRUCK</option>
            <option value="MINI_TRUCK">MINI_TRUCK</option>
            <option value="SUPPLY_VAN">SUPPLY_VAN</option>
            <option value="AMBULANCE">AMBULANCE</option>
            <option value="BOAT">BOAT</option>
            <option value="RESCUE_VEHICLE">RESCUE_VEHICLE</option>
          </select>
          <input className="input" placeholder="Driver Name" value={form.driver_name} onChange={(e) => setForm({ ...form, driver_name: e.target.value })} />
          <input className="input" placeholder="Driver Phone" value={form.driver_phone} onChange={(e) => setForm({ ...form, driver_phone: e.target.value })} />
          <input className="input" type="number" step="0.0001" placeholder="Lat" value={form.current_lat} onChange={(e) => setForm({ ...form, current_lat: Number(e.target.value) })} required />
          <input className="input" type="number" step="0.0001" placeholder="Lng" value={form.current_lng} onChange={(e) => setForm({ ...form, current_lng: Number(e.target.value) })} required />
          <input className="input" type="number" min="100" placeholder="Max Cargo (kg)" value={form.max_cargo_kg} onChange={(e) => setForm({ ...form, max_cargo_kg: Number(e.target.value) })} required />
        </div>
        <button className="btn btn-primary" type="submit">{t("registerVehicle")}</button>
      </form>

      <div className="card">
        <div className="card-title"><Truck size={15} /> {t("nav_fleet")} ({vehicles.length})</div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Vehicle</th><th>Driver</th><th>Cargo</th><th>Fuel</th><th>GPS Coordinates</th><th>Status</th><th>{t("actions")}</th></tr>
            </thead>
            <tbody>
              {vehicles.map((v) => (
                <tr key={v.id}>
                  <td><strong>{v.vehicle_code}</strong><div style={{ fontSize: 11, color: "var(--text-secondary)" }}>{v.vehicle_type}</div></td>
                  <td>{v.driver?.name || "—"}<div style={{ fontSize: 11, color: "var(--text-secondary)" }}>{v.driver?.phone || ""}</div></td>
                  <td className="mono">{v.current_cargo_kg} / {v.max_cargo_kg} kg</td>
                  <td className="mono">{v.fuel_level_pct}%</td>
                  <td className="mono" style={{ fontSize: 12 }}>
                    {v.current_lat.toFixed(4)}, {v.current_lng.toFixed(4)}
                    <div><span className="badge badge-warning">{v.gps_source}</span></div>
                  </td>
                  <td>
                    <span className={`badge ${v.status === "AVAILABLE" ? "badge-ok" : v.status === "IN_TRANSIT" ? "badge-info" : "badge-warning"}`}>
                      {v.status}
                    </span>
                  </td>
                  <td>
                    <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                      <button className="btn btn-sm" onClick={() => handleNudgeGps(v)}><MapPin size={12} /> GPS Step</button>
                      <button className="btn btn-sm" onClick={() => loadHistory(v)}>History</button>
                      {v.status !== "MAINTENANCE" ? (
                        <button className="btn btn-sm" onClick={() => handleStatusChange(v.id, "MAINTENANCE")}>Maintenance</button>
                      ) : (
                        <button className="btn btn-success btn-sm" onClick={() => handleStatusChange(v.id, "AVAILABLE")}>Set Available</button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {history.length > 0 && (
        <div className="card">
          <div className="card-title">GPS Telemetry History: {selectedCode}</div>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Lat</th><th>Lng</th><th>Speed (km/h)</th><th>Source</th><th>Recorded At</th></tr></thead>
              <tbody>
                {history.slice(0, 10).map((h) => (
                  <tr key={h.id}>
                    <td className="mono">{h.latitude}</td>
                    <td className="mono">{h.longitude}</td>
                    <td className="mono">{h.speed_kmh}</td>
                    <td><span className="badge badge-warning">{h.source}</span></td>
                    <td style={{ fontSize: 11 }}>{new Date(h.recorded_at).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
