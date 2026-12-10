import React from "react";
import {
  BarChart,
  Bar,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AlertTriangle, CheckCircle, Package, ShieldCheck, Truck, Users } from "lucide-react";
import { LanguageCode } from "../types";
import { translate } from "../i18n/translations";

interface Props {
  language: LanguageCode;
  overview: any;
  onNavigate: (sec: any) => void;
}

const SEV_COLORS: Record<string, string> = {
  CRITICAL: "#ef4444",
  HIGH: "#f59e0b",
  MODERATE: "#38bdf8",
  LOW: "#22c55e",
};

export const OverviewPanel: React.FC<Props> = ({ language, overview, onNavigate }) => {
  const t = (k: string) => translate(language, k);
  if (!overview) return <div className="card">Loading overview...</div>;

  const k = overview.kpis || {};
  const charts = overview.charts || {};
  const integ = overview.integrations || {};

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="grid-kpis">
        <div className="card" style={{ cursor: "pointer" }} onClick={() => onNavigate("incidents")}>
          <div className="kpi-label"><AlertTriangle size={14} /> {t("kpi_activeEmergencies")}</div>
          <div className="kpi-value" style={{ color: "#f87171" }}>{k.active_emergencies ?? 0}</div>
        </div>
        <div className="card">
          <div className="kpi-label"><Users size={14} /> {t("kpi_affectedPopulation")}</div>
          <div className="kpi-value">{(k.total_affected_population ?? 0).toLocaleString()}</div>
        </div>
        <div className="card" style={{ cursor: "pointer" }} onClick={() => onNavigate("inventory")}>
          <div className="kpi-label"><Package size={14} /> {t("kpi_availableInventory")}</div>
          <div className="kpi-value">{(k.available_inventory_units ?? 0).toLocaleString()}</div>
        </div>
        <div className="card" style={{ cursor: "pointer" }} onClick={() => onNavigate("inventory")}>
          <div className="kpi-label">{t("kpi_criticalShortages")}</div>
          <div className="kpi-value" style={{ color: k.critical_shortages > 0 ? "#fbbf24" : "#4ade80" }}>
            {k.critical_shortages ?? 0}
          </div>
        </div>
        <div className="card" style={{ cursor: "pointer" }} onClick={() => onNavigate("fleet")}>
          <div className="kpi-label"><Truck size={14} /> {t("kpi_availableVehicles")}</div>
          <div className="kpi-value">{k.available_vehicles ?? 0} / {k.total_vehicles ?? 0}</div>
        </div>
        <div className="card" style={{ cursor: "pointer" }} onClick={() => onNavigate("deliveries")}>
          <div className="kpi-label">{t("kpi_deliveriesInProgress")}</div>
          <div className="kpi-value" style={{ color: "#38bdf8" }}>{k.deliveries_in_progress ?? 0}</div>
        </div>
        <div className="card" style={{ cursor: "pointer" }} onClick={() => onNavigate("deliveries")}>
          <div className="kpi-label"><CheckCircle size={14} /> {t("kpi_completedDeliveries")}</div>
          <div className="kpi-value" style={{ color: "#4ade80" }}>{k.completed_deliveries ?? 0}</div>
        </div>
        <div className="card" style={{ cursor: "pointer" }} onClick={() => onNavigate("agents")}>
          <div className="kpi-label"><ShieldCheck size={14} /> {t("kpi_pendingApprovals")}</div>
          <div className="kpi-value" style={{ color: k.pending_approvals > 0 ? "#fbbf24" : "var(--text-primary)" }}>
            {k.pending_approvals ?? 0}
          </div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-title">Emergency Incidents by Severity</div>
          <div style={{ height: 240 }}>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={charts.incidents_by_severity || []}
                  dataKey="value"
                  nameKey="name"
                  cx="50%"
                  cy="50%"
                  outerRadius={80}
                  label
                >
                  {(charts.incidents_by_severity || []).map((entry: any) => (
                    <Cell key={entry.name} fill={SEV_COLORS[entry.name] || "#6366f1"} />
                  ))}
                </Pie>
                <Tooltip />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card">
          <div className="card-title">Warehouse Stock vs Minimum Threshold</div>
          <div style={{ height: 240 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={charts.inventory_vs_threshold || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                <XAxis dataKey="item" tick={{ fill: "var(--text-secondary)", fontSize: 11 }} />
                <YAxis tick={{ fill: "var(--text-secondary)", fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="available" fill="#38bdf8" name="Available" />
                <Bar dataKey="threshold" fill="#f59e0b" name="Min Threshold" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-title">External API & Adapter Health</div>
        <div className="grid-3">
          {Object.entries(integ).map(([key, info]: [string, any]) => (
            <div key={key} style={{ padding: 10, border: "1px solid var(--border)", borderRadius: 8 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong style={{ textTransform: "uppercase", fontSize: 12 }}>{key}: {info.provider}</strong>
                <span className={`badge ${info.status === "UNAVAILABLE" ? "badge-danger" : info.is_simulated ? "badge-warning" : "badge-info"}`}>
                  {info.is_simulated ? t("simulatedLabel") : info.status || "READY"}
                </span>
              </div>
              <div style={{ fontSize: 11, color: "var(--text-secondary)", marginTop: 4 }}>
                Last Sync: {info.last_success_at ? new Date(info.last_success_at).toLocaleString() : "Not queried yet"}
              </div>
              {info.last_error && (
                <div style={{ fontSize: 11, color: "#f87171", marginTop: 2 }}>{info.last_error}</div>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
