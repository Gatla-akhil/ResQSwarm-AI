import React, { useState } from "react";
import { AlertTriangle, CloudRain, Plus } from "lucide-react";
import { apiRequest } from "../services/api";
import { Incident, LanguageCode } from "../types";
import { LANGUAGE_NAMES, translate } from "../i18n/translations";

interface Props {
  language: LanguageCode;
  incidents: Incident[];
  onRefresh: () => Promise<void>;
}

export const IncidentsPanel: React.FC<Props> = ({ language, incidents, onRefresh }) => {
  const t = (k: string) => translate(language, k);
  const [error, setError] = useState<string | null>(null);
  const [weatherInfo, setWeatherInfo] = useState<any>(null);
  const [form, setForm] = useState({
    title: "",
    description: "",
    disaster_type: "FLOOD",
    severity: "HIGH",
    latitude: 17.405,
    longitude: 78.51,
    affected_population: 350,
    language: language,
  });

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/incidents", {
        method: "POST",
        body: JSON.stringify({
          ...form,
          required_resources: [
            { item: "Drinking Water", quantity: form.affected_population * 2, unit: "litres", priority: "CRITICAL" },
            { item: "Food Packets", quantity: form.affected_population, unit: "packets", priority: "HIGH" },
          ],
        }),
      });
      setForm({ ...form, title: "", description: "" });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const checkLiveWeather = async (lat: number, lng: number) => {
    setError(null);
    try {
      const res = await apiRequest(`/api/incidents/weather/live?lat=${lat}&lng=${lng}`);
      setWeatherInfo(res);
    } catch (err: any) {
      setError(err.message);
    }
  };

  const syncLiveFeeds = async () => {
    setError(null);
    try {
      const res = await apiRequest("/api/incidents/sync-live?ingest_usgs=true", { method: "POST" });
      setWeatherInfo({
        weather: {
          provider: "OPEN_METEO + USGS_LIVE_FEED",
          api_status: res.weather_status,
          temperature_c: "Synced",
          rainfall_mm_hr: `${res.weather_updated_count} updated`,
          wind_kmh: `${(res.ingested_usgs_incidents || []).length} USGS alerts`,
          is_simulated: false,
        },
      });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {error && <div className="alert-banner alert-error">{error}</div>}

      <form className="card" onSubmit={handleCreate}>
        <div className="card-title"><Plus size={15} /> {t("reportEmergency")}</div>
        <div className="form-grid">
          <input className="input" placeholder="Incident Title" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} required />
          <select className="select" value={form.disaster_type} onChange={(e) => setForm({ ...form, disaster_type: e.target.value })}>
            <option value="FLOOD">FLOOD</option>
            <option value="CYCLONE">CYCLONE</option>
            <option value="EARTHQUAKE">EARTHQUAKE</option>
            <option value="LANDSLIDE">LANDSLIDE</option>
            <option value="SEVERE_STORM">SEVERE_STORM</option>
            <option value="TRANSPORT_DISRUPTION">TRANSPORT_DISRUPTION</option>
            <option value="SUPPLY_CHAIN_EMERGENCY">SUPPLY_CHAIN_EMERGENCY</option>
          </select>
          <select className="select" value={form.severity} onChange={(e) => setForm({ ...form, severity: e.target.value })}>
            <option value="CRITICAL">CRITICAL</option>
            <option value="HIGH">HIGH</option>
            <option value="MODERATE">MODERATE</option>
            <option value="LOW">LOW</option>
          </select>
          <input className="input" type="number" step="0.0001" value={form.latitude} onChange={(e) => setForm({ ...form, latitude: Number(e.target.value) })} placeholder="Latitude" required />
          <input className="input" type="number" step="0.0001" value={form.longitude} onChange={(e) => setForm({ ...form, longitude: Number(e.target.value) })} placeholder="Longitude" required />
          <input className="input" type="number" min="0" value={form.affected_population} onChange={(e) => setForm({ ...form, affected_population: Number(e.target.value) })} placeholder="Affected Population" required />
          <select className="select" value={form.language} onChange={(e) => setForm({ ...form, language: e.target.value as LanguageCode })}>
            {Object.entries(LANGUAGE_NAMES).map(([c, n]) => <option key={c} value={c}>{n}</option>)}
          </select>
        </div>
        <textarea className="textarea" rows={2} placeholder="Situation details / emergency request in selected language" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} style={{ marginBottom: 10 }} />
        <button className="btn btn-primary" type="submit">{t("reportEmergency")}</button>
      </form>

      {weatherInfo && (
        <div className="card">
          <div className="card-title"><CloudRain size={15} /> Open-Meteo Weather Telemetry</div>
          <div style={{ fontSize: 13 }}>
            Provider: <strong>{weatherInfo.weather.provider}</strong> ({weatherInfo.weather.api_status}) ·
            Temp: {weatherInfo.weather.temperature_c ?? "—"}°C ·
            Rain: {weatherInfo.weather.rainfall_mm_hr ?? "—"} mm/h ·
            Wind: {weatherInfo.weather.wind_kmh ?? "—"} km/h
            {weatherInfo.weather.is_simulated && <span className="badge badge-warning" style={{ marginLeft: 8 }}>{t("simulatedLabel")}</span>}
            {weatherInfo.weather.warning && <div style={{ color: "#fbbf24", marginTop: 4 }}>{weatherInfo.weather.warning}</div>}
          </div>
        </div>
      )}

      <div className="card">
        <div className="card-title">
          <span style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <AlertTriangle size={15} /> {t("nav_incidents")} ({incidents.length})
          </span>
          <button className="btn btn-primary btn-sm" onClick={syncLiveFeeds}>
            <CloudRain size={13} /> Sync Live Weather & USGS Alerts
          </button>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Code</th><th>Incident</th><th>Type</th><th>{t("severity")}</th><th>Verification</th><th>Pop.</th><th>{t("status")}</th><th>Weather</th></tr>
            </thead>
            <tbody>
              {incidents.map((inc) => (
                <tr key={inc.id}>
                  <td className="mono"><strong>{inc.incident_code}</strong></td>
                  <td>
                    <strong>{inc.title}</strong>
                    <div style={{ fontSize: 11, color: "var(--text-secondary)" }}>{inc.description}</div>
                  </td>
                  <td>{inc.disaster_type}</td>
                  <td><span className={`badge ${inc.severity === "CRITICAL" ? "badge-danger" : inc.severity === "HIGH" ? "badge-warning" : "badge-info"}`}>{inc.severity}</span></td>
                  <td><span className={`badge ${inc.verification_status === "VERIFIED_OFFICIAL" ? "badge-ok" : "badge-warning"}`}>{inc.verification_status}</span></td>
                  <td className="mono">{inc.affected_population}</td>
                  <td><span className="badge badge-info">{inc.status}</span></td>
                  <td>
                    <button className="btn btn-sm" onClick={() => checkLiveWeather(inc.latitude, inc.longitude)}>
                      <CloudRain size={12} /> Check Open-Meteo
                    </button>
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
