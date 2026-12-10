import React, { useState } from "react";
import {
  BarChart,
  Bar,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Globe, Pause, Play, RotateCcw, Send, SunMoon, Users } from "lucide-react";
import { apiRequest } from "../services/api";
import { Incident, LanguageCode, ReliefCentre, User } from "../types";
import { LANGUAGE_NAMES, translate } from "../i18n/translations";

interface Props {
  mode: "analytics" | "communications" | "users" | "settings";
  language: LanguageCode;
  theme: "dark" | "light";
  onToggleTheme: () => void;
  onLanguageChange: (lang: LanguageCode) => void;
  overview: any;
  communications: any;
  incidents: Incident[];
  reliefCentres: ReliefCentre[];
  usersList: User[];
  auditLogs: any[];
  onRefresh: () => Promise<void>;
}

export const AnalyticsCommsAdminPanel: React.FC<Props> = ({
  mode,
  language,
  theme,
  onToggleTheme,
  onLanguageChange,
  overview,
  communications,
  incidents,
  reliefCentres,
  usersList,
  auditLogs,
  onRefresh,
}) => {
  const t = (k: string) => translate(language, k);
  const [error, setError] = useState<string | null>(null);
  const [msgForm, setMsgForm] = useState({
    incident_id: incidents[0]?.id || 1,
    relief_centre_id: reliefCentres[0]?.id || 1,
    target_language: language,
    custom_note: "Boil water for 5 minutes. Pediatric ORS available at camp medical tent.",
  });
  const [translatePreview, setTranslatePreview] = useState<any>(null);
  const [selectedLangView, setSelectedLangView] = useState<LanguageCode>(language);
  const [weatherSim, setWeatherSim] = useState({ rainfall_mm_hr: 55, wind_kmh: 75, temperature_c: 25 });

  const handleSendNotification = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/analytics/communications/send", {
        method: "POST",
        body: JSON.stringify(msgForm),
      });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleTestTranslation = async (simulateFailure: boolean) => {
    const res = await apiRequest("/api/analytics/communications/translate", {
      method: "POST",
      body: JSON.stringify({
        text: "Dispatch 1000 litres water to Amberpet Camp. Helpline: 1070.",
        source_language: "en",
        target_language: selectedLangView,
        simulate_failure: simulateFailure,
      }),
    });
    setTranslatePreview(res);
  };

  const handleSimControl = async (action: string, scenario?: string, weatherOverride?: any) => {
    setError(null);
    try {
      await apiRequest("/api/analytics/simulation/control", {
        method: "POST",
        body: JSON.stringify({ action, scenario, weather_override: weatherOverride }),
      });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleRoleUpdate = async (userId: number, roleName: string) => {
    setError(null);
    try {
      await apiRequest(`/api/auth/users/${userId}/role`, {
        method: "PATCH",
        body: JSON.stringify({ role_name: roleName }),
      });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleModeSwitch = async (nextMode: "demo" | "live") => {
    setError(null);
    try {
      await apiRequest("/api/analytics/mode", {
        method: "POST",
        body: JSON.stringify({ mode: nextMode }),
      });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  if (mode === "analytics") {
    const charts = overview?.charts || {};
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        <div className="grid-kpis">
          <div className="card">
            <div className="kpi-label">Delivery Completion Rate</div>
            <div className="kpi-value">{overview?.kpis?.delivery_completion_rate_pct ?? 0}%</div>
          </div>
          <div className="card">
            <div className="kpi-label">Available Fleet Units</div>
            <div className="kpi-value">{overview?.kpis?.available_vehicles ?? 0}</div>
          </div>
          <div className="card">
            <div className="kpi-label">Critical Stock Alerts</div>
            <div className="kpi-value">{overview?.kpis?.critical_shortages ?? 0}</div>
          </div>
        </div>
        <div className="grid-2">
          <div className="card">
            <div className="card-title">Fleet Status Utilization</div>
            <div style={{ height: 240 }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={charts.vehicle_utilization || []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                  <XAxis dataKey="status" tick={{ fill: "var(--text-secondary)", fontSize: 11 }} />
                  <YAxis tick={{ fill: "var(--text-secondary)", fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="count" fill="#22c55e" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
          <div className="card">
            <div className="card-title">Resource Consumption & Inventory Ledger</div>
            <div style={{ height: 240 }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={charts.transaction_breakdown || []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                  <XAxis dataKey="type" tick={{ fill: "var(--text-secondary)", fontSize: 11 }} />
                  <YAxis tick={{ fill: "var(--text-secondary)", fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="quantity" fill="#6366f1" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (mode === "communications") {
    const notifications = communications?.notifications || [];
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        {error && <div className="alert-banner alert-error">{error}</div>}
        <form className="card" onSubmit={handleSendNotification}>
          <div className="card-title"><Globe size={15} /> {t("sendBulletin")} (8 Languages Preserving Numbers & Helpline)</div>
          <div className="form-grid">
            <select className="select" value={msgForm.incident_id} onChange={(e) => setMsgForm({ ...msgForm, incident_id: Number(e.target.value) })}>
              {incidents.map((i) => <option key={i.id} value={i.id}>{i.incident_code} — {i.title}</option>)}
            </select>
            <select className="select" value={msgForm.relief_centre_id} onChange={(e) => setMsgForm({ ...msgForm, relief_centre_id: Number(e.target.value) })}>
              {reliefCentres.map((rc) => <option key={rc.id} value={rc.id}>{rc.name} ({rc.preferred_language})</option>)}
            </select>
            <select className="select" value={msgForm.target_language} onChange={(e) => setMsgForm({ ...msgForm, target_language: e.target.value as LanguageCode })}>
              {Object.entries(LANGUAGE_NAMES).map(([c, n]) => <option key={c} value={c}>{n}</option>)}
            </select>
          </div>
          <textarea className="textarea" rows={2} value={msgForm.custom_note} onChange={(e) => setMsgForm({ ...msgForm, custom_note: e.target.value })} style={{ marginBottom: 10 }} />
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button className="btn btn-primary" type="submit"><Send size={13} /> {t("sendBulletin")}</button>
            <button className="btn" type="button" onClick={() => handleTestTranslation(false)}>Test Translation Provider</button>
            <button className="btn" type="button" onClick={() => handleTestTranslation(true)}>Test Fallback on Failure</button>
          </div>
          {translatePreview && (
            <div style={{ marginTop: 10, padding: 10, border: "1px solid var(--border)", borderRadius: 8, fontSize: 12 }}>
              <div><strong>Target: {translatePreview.target_language}</strong> · Fallback Used: {String(translatePreview.fallback_used)}</div>
              <div>{translatePreview.translated_text}</div>
              {translatePreview.error && <div style={{ color: "#fbbf24" }}>{translatePreview.error}</div>}
            </div>
          )}
        </form>

        <div className="card">
          <div className="card-title">
            <span>Multilingual Relief Notifications ({notifications.length})</span>
            <select className="select" style={{ width: 180 }} value={selectedLangView} onChange={(e) => setSelectedLangView(e.target.value as LanguageCode)}>
              {Object.entries(LANGUAGE_NAMES).map(([c, n]) => <option key={c} value={c}>View in: {n}</option>)}
            </select>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {notifications.map((n: any) => {
              const tr = n.translations?.[selectedLangView] || n.translations?.en;
              return (
                <div key={n.id} style={{ padding: 12, border: "1px solid var(--border)", borderRadius: 8 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 6 }}>
                    <strong>{n.canonical_message?.incident_code} · {n.canonical_message?.location_name}</strong>
                    <span className="badge badge-info">{tr?.language_name || selectedLangView}</span>
                  </div>
                  <pre style={{ margin: 0, whiteSpace: "pre-wrap", fontFamily: "inherit", fontSize: 13 }}>{tr?.text}</pre>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    );
  }

  if (mode === "users") {
    return (
      <div className="card" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        {error && <div className="alert-banner alert-error">{error}</div>}
        <div className="card-title"><Users size={15} /> {t("nav_users")} & RBAC</div>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Name</th><th>Email</th><th>Organization</th><th>Role</th><th>Language</th></tr></thead>
            <tbody>
              {usersList.map((u) => (
                <tr key={u.id}>
                  <td><strong>{u.full_name}</strong></td>
                  <td className="mono">{u.email}</td>
                  <td>{u.organization || "—"}</td>
                  <td>
                    <select className="select" style={{ width: 200 }} value={u.role.name} onChange={(e) => handleRoleUpdate(u.id, e.target.value)}>
                      {["SUPER_ADMIN", "EMERGENCY_COORDINATOR", "WAREHOUSE_MANAGER", "SUPPLIER", "FLEET_MANAGER", "RELIEF_CENTRE", "VIEWER"].map((r) => (
                        <option key={r} value={r}>{r}</option>
                      ))}
                    </select>
                  </td>
                  <td className="mono">{u.preferred_language}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="card-title" style={{ marginTop: 10 }}>Security & Operations Audit Logs</div>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Time</th><th>User</th><th>Role</th><th>Action</th><th>Resource</th></tr></thead>
            <tbody>
              {auditLogs.slice(0, 20).map((l) => (
                <tr key={l.id}>
                  <td style={{ fontSize: 11 }}>{new Date(l.created_at).toLocaleString()}</td>
                  <td className="mono" style={{ fontSize: 12 }}>{l.user_email}</td>
                  <td><span className="badge badge-muted">{l.user_role}</span></td>
                  <td><strong>{l.action}</strong></td>
                  <td className="mono">{l.resource_type}#{l.resource_id}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  // Settings + Simulation Controls
  const sim = overview?.simulation || {};
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {error && <div className="alert-banner alert-error">{error}</div>}
      <div className="card">
        <div className="card-title">{t("nav_settings")} — Interface, Mode & Language Preferences</div>
        <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
          <button className="btn" onClick={onToggleTheme}>
            <SunMoon size={15} /> {t("themeToggle")} ({theme.toUpperCase()})
          </button>
          <select className="select" style={{ width: 220 }} value={language} onChange={(e) => onLanguageChange(e.target.value as LanguageCode)}>
            {Object.entries(LANGUAGE_NAMES).map(([c, n]) => <option key={c} value={c}>{n}</option>)}
          </select>
          <button
            className={`btn ${overview?.is_demo_mode ? "btn-primary" : ""}`}
            onClick={() => handleModeSwitch("demo")}
          >
            {t("demoBadge")}
          </button>
          <button
            className={`btn ${!overview?.is_demo_mode ? "btn-success" : ""}`}
            onClick={() => handleModeSwitch("live")}
          >
            {t("liveBadge")}
          </button>
        </div>
      </div>

      <div className="card">
        <div className="card-title">
          <span>{t("simControls")}</span>
          <span className="badge badge-warning">
            {sim.active_scenario || "FLOOD_HYDERABAD"} · {sim.status || "RUNNING"} (Tick #{sim.tick ?? 0})
          </span>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 14 }}>
          <button className="btn btn-primary" onClick={() => handleSimControl("START_SCENARIO", "FLOOD_HYDERABAD")}>
            Scenario 1: Hyderabad Flood
          </button>
          <button className="btn btn-primary" onClick={() => handleSimControl("START_SCENARIO", "CYCLONE_COASTAL")}>
            Scenario 2: Coastal Cyclone
          </button>
          <button className="btn btn-primary" onClick={() => handleSimControl("START_SCENARIO", "SUPPLY_CHAIN_DISRUPTION")}>
            Scenario 3: Supply Chain Disruption
          </button>
          <button className="btn" onClick={() => handleSimControl("PAUSE")}><Pause size={13} /> {t("pauseSim")}</button>
          <button className="btn" onClick={() => handleSimControl("RESUME")}><Play size={13} /> {t("resumeSim")}</button>
          <button className="btn" onClick={() => handleSimControl("RESET")}><RotateCcw size={13} /> {t("resetSim")}</button>
          <button className="btn btn-success" onClick={() => handleSimControl("TICK_GPS")}>{t("tickGps")}</button>
        </div>

        <div className="card-title" style={{ fontSize: 13 }}>Simulated Weather Condition Override (Demo Mode)</div>
        <div className="form-grid">
          <input className="input" type="number" value={weatherSim.rainfall_mm_hr} onChange={(e) => setWeatherSim({ ...weatherSim, rainfall_mm_hr: Number(e.target.value) })} placeholder="Rainfall mm/hr" />
          <input className="input" type="number" value={weatherSim.wind_kmh} onChange={(e) => setWeatherSim({ ...weatherSim, wind_kmh: Number(e.target.value) })} placeholder="Wind km/h" />
          <input className="input" type="number" value={weatherSim.temperature_c} onChange={(e) => setWeatherSim({ ...weatherSim, temperature_c: Number(e.target.value) })} placeholder="Temp C" />
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn" onClick={() => handleSimControl("OVERRIDE_WEATHER", undefined, weatherSim)}>Apply Weather Override</button>
          <button className="btn" onClick={() => handleSimControl("OVERRIDE_WEATHER", undefined, null)}>Clear Override (Use Live Open-Meteo)</button>
        </div>
      </div>
    </div>
  );
};
