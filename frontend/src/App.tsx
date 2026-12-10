import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Cpu,
  Globe,
  LayoutDashboard,
  LogOut,
  Map as MapIcon,
  Navigation,
  Package,
  RefreshCw,
  Route,
  Settings,
  ShieldAlert,
  Store,
  SunMoon,
  Truck,
  Users,
  Wifi,
  WifiOff,
} from "lucide-react";
import { AgentControlCentre } from "./agents/AgentControlCentre";
import { AnalyticsCommsAdminPanel } from "./analytics/AnalyticsCommsAdminPanel";
import { IncidentsPanel } from "./components/IncidentsPanel";
import { LoginView } from "./components/LoginView";
import { OverviewPanel } from "./dashboard/OverviewPanel";
import { DeliveriesAndRoutesPanel } from "./deliveries/DeliveriesAndRoutesPanel";
import { FleetPanel } from "./fleet/FleetPanel";
import { useWebSocket } from "./hooks/useWebSocket";
import { LANGUAGE_NAMES, translate } from "./i18n/translations";
import { InventoryPanel } from "./inventory/InventoryPanel";
import { EmergencyMap } from "./maps/EmergencyMap";
import { apiRequest, getStoredToken, setStoredToken } from "./services/api";
import { SupplierPanel } from "./suppliers/SupplierPanel";
import {
  AgentInfo,
  ApprovalRecord,
  DeliveryOrder,
  Incident,
  InventoryItem,
  LanguageCode,
  NavSection,
  ReliefCentre,
  RoadRestriction,
  Supplier,
  User,
  Vehicle,
  Warehouse,
} from "./types";

const NAV_ITEMS: Array<{ id: NavSection; icon: React.ReactNode }> = [
  { id: "overview", icon: <LayoutDashboard size={16} /> },
  { id: "map", icon: <MapIcon size={16} /> },
  { id: "agents", icon: <Cpu size={16} /> },
  { id: "incidents", icon: <AlertTriangle size={16} /> },
  { id: "inventory", icon: <Package size={16} /> },
  { id: "suppliers", icon: <Store size={16} /> },
  { id: "fleet", icon: <Truck size={16} /> },
  { id: "routes", icon: <Route size={16} /> },
  { id: "orders", icon: <Activity size={16} /> },
  { id: "deliveries", icon: <Navigation size={16} /> },
  { id: "analytics", icon: <BarChart3 size={16} /> },
  { id: "communications", icon: <Globe size={16} /> },
  { id: "users", icon: <Users size={16} /> },
  { id: "settings", icon: <Settings size={16} /> },
];

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [section, setSection] = useState<NavSection>("overview");
  const [language, setLanguage] = useState<LanguageCode>("en");
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [lastLiveEvent, setLastLiveEvent] = useState<string | null>(null);
  const [autoGps, setAutoGps] = useState(false);

  const [overview, setOverview] = useState<any>(null);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [inventory, setInventory] = useState<InventoryItem[]>([]);
  const [transactions, setTransactions] = useState<any[]>([]);
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [purchaseOrders, setPurchaseOrders] = useState<any[]>([]);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [reliefCentres, setReliefCentres] = useState<ReliefCentre[]>([]);
  const [restrictions, setRestrictions] = useState<RoadRestriction[]>([]);
  const [routes, setRoutes] = useState<any[]>([]);
  const [deliveries, setDeliveries] = useState<DeliveryOrder[]>([]);
  const [agents, setAgents] = useState<AgentInfo[]>([]);
  const [latestExecution, setLatestExecution] = useState<any>(null);
  const [executions, setExecutions] = useState<any[]>([]);
  const [approvals, setApprovals] = useState<ApprovalRecord[]>([]);
  const [communications, setCommunications] = useState<any>(null);
  const [usersList, setUsersList] = useState<User[]>([]);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);

  const t = (k: string) => translate(language, k);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setAuthChecked(true);
      return;
    }
    apiRequest<User>("/api/auth/me")
      .then((u) => {
        setUser(u);
        setLanguage((u.preferred_language as LanguageCode) || "en");
      })
      .catch(() => {
        setStoredToken(null);
      })
      .finally(() => setAuthChecked(true));
  }, []);

  const safeFetch = async <T,>(path: string, fallback: T): Promise<T> => {
    try {
      return await apiRequest<T>(path);
    } catch {
      return fallback;
    }
  };

  const canViewAdmin = user?.role?.name === "SUPER_ADMIN" || user?.role?.name === "EMERGENCY_COORDINATOR";

  const refreshAll = useCallback(async () => {
    if (!user) return;
    const [
      ov,
      inc,
      wh,
      inv,
      tx,
      sup,
      pos,
      veh,
      rc,
      rst,
      rts,
      dlv,
      agStatus,
      agExecs,
      aprs,
      comms,
      usrs,
      aud,
    ] = await Promise.all([
      safeFetch("/api/analytics/overview", null),
      safeFetch<Incident[]>("/api/incidents", []),
      safeFetch<Warehouse[]>("/api/inventory/warehouses", []),
      safeFetch<InventoryItem[]>("/api/inventory", []),
      safeFetch<any[]>("/api/inventory/transactions", []),
      safeFetch<Supplier[]>("/api/suppliers", []),
      safeFetch<any[]>("/api/suppliers/purchase-orders", []),
      safeFetch<Vehicle[]>("/api/vehicles", []),
      safeFetch<ReliefCentre[]>("/api/incidents/relief-centres", []),
      safeFetch<RoadRestriction[]>("/api/routes/restrictions", []),
      safeFetch<any[]>("/api/routes", []),
      safeFetch<DeliveryOrder[]>("/api/deliveries", []),
      safeFetch<any>("/api/agents/status", { agents: [], latest_execution: null }),
      safeFetch<any[]>("/api/agents/executions", []),
      safeFetch<ApprovalRecord[]>("/api/agents/approvals", []),
      safeFetch<any>("/api/analytics/communications", null),
      canViewAdmin ? safeFetch<User[]>("/api/auth/users", []) : Promise.resolve([]),
      canViewAdmin ? safeFetch<any[]>("/api/auth/audit-logs", []) : Promise.resolve([]),
    ]);
    setOverview(ov);
    setIncidents(inc);
    setWarehouses(wh);
    setInventory(inv);
    setTransactions(tx);
    setSuppliers(sup);
    setPurchaseOrders(pos);
    setVehicles(veh);
    setReliefCentres(rc);
    setRestrictions(rst);
    setRoutes(rts);
    setDeliveries(dlv);
    setAgents(agStatus.agents || []);
    setLatestExecution(agStatus.latest_execution || null);
    setExecutions(agExecs);
    setApprovals(aprs);
    setCommunications(comms);
    setUsersList(usrs);
    setAuditLogs(aud);
  }, [user, canViewAdmin]);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  const refreshTimerRef = React.useRef<number | null>(null);
  const { connected: wsConnected, pollingMode } = useWebSocket(Boolean(user), (ev) => {
    setLastLiveEvent(`${ev.event} (${new Date(ev.timestamp).toLocaleTimeString()})`);
    if (refreshTimerRef.current) window.clearTimeout(refreshTimerRef.current);
    refreshTimerRef.current = window.setTimeout(() => {
      refreshAll();
    }, 300);
  });

  useEffect(() => {
    if (!autoGps || !user) return;
    const timer = window.setInterval(async () => {
      try {
        await apiRequest("/api/analytics/simulation/control", {
          method: "POST",
          body: JSON.stringify({ action: "TICK_GPS" }),
        });
        refreshAll();
      } catch {
        // ignore if paused or unauthorized
      }
    }, 4000);
    return () => window.clearInterval(timer);
  }, [autoGps, user, refreshAll]);

  const switchToAdminDemo = async () => {
    try {
      const data = await apiRequest<{ access_token: string; user: User }>("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: "admin@resqswarm.local", password: "Admin@123" }),
      });
      setStoredToken(data.access_token);
      setUser(data.user);
      setLanguage((data.user.preferred_language as LanguageCode) || "en");
    } catch {
      // ignore
    }
  };

  const handleLanguageChange = async (lang: LanguageCode) => {
    setLanguage(lang);
    if (user) {
      try {
        await apiRequest("/api/auth/me/language", {
          method: "PATCH",
          body: JSON.stringify({ preferred_language: lang }),
        });
      } catch {
        // ignore
      }
    }
  };

  const handleLogout = () => {
    setStoredToken(null);
    setUser(null);
  };

  if (!authChecked) {
    return <div style={{ padding: 40, textAlign: "center" }}>Initializing ResQSwarm AI...</div>;
  }

  if (!user) {
    return (
      <LoginView
        language={language}
        onLanguageChange={setLanguage}
        onAuthenticated={(u) => {
          setUser(u);
          setLanguage((u.preferred_language as LanguageCode) || "en");
        }}
      />
    );
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand-box">
          <div className="brand-title">
            <ShieldAlert size={20} /> {t("appTitle")}
          </div>
          <div className="brand-sub">{t("appSubtitle")}</div>
        </div>

        {NAV_ITEMS.map((item) => (
          <button
            key={item.id}
            className={`nav-btn ${section === item.id ? "active" : ""}`}
            onClick={() => setSection(item.id)}
          >
            {item.icon}
            <span>{t(`nav_${item.id}`)}</span>
          </button>
        ))}
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-group">
            <strong style={{ fontSize: 16 }}>{t(`nav_${section}`)}</strong>
            <span className={`badge ${overview?.is_demo_mode ? "badge-warning" : "badge-ok"}`}>
              {overview?.is_demo_mode ? t("demoBadge") : t("liveBadge")}
            </span>
            <span className={`badge ${wsConnected || pollingMode ? "badge-ok" : "badge-muted"}`}>
              {wsConnected || pollingMode ? <Wifi size={12} /> : <WifiOff size={12} />}
              {wsConnected ? t("wsLive") : pollingMode ? "Live Sync" : t("wsOffline")}
            </span>
            {lastLiveEvent && (
              <span style={{ fontSize: 11, color: "var(--text-secondary)" }}>Last Event: {lastLiveEvent}</span>
            )}
          </div>

          <div className="topbar-group">
            <select
              className="select"
              style={{ width: 155 }}
              value={language}
              onChange={(e) => handleLanguageChange(e.target.value as LanguageCode)}
              aria-label="Dashboard Language"
            >
              {Object.entries(LANGUAGE_NAMES).map(([code, name]) => (
                <option key={code} value={code}>
                  {name}
                </option>
              ))}
            </select>
            <button className="btn btn-sm" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} title={t("themeToggle")}>
              <SunMoon size={14} />
            </button>
            <button className="btn btn-sm" onClick={refreshAll} title={t("refresh")}>
              <RefreshCw size={14} />
            </button>
            <div style={{ fontSize: 12 }}>
              <strong>{user.full_name}</strong>{" "}
              <span className="badge badge-info">{user.role.name}</span>
            </div>
            <button className="btn btn-sm" onClick={handleLogout}>
              <LogOut size={13} /> {t("logout")}
            </button>
          </div>
        </header>

        <main className="content">
          {overview?.is_demo_mode && (
            <div className="alert-banner alert-demo">
              <span>
                <strong>{t("demoBadge")}</strong> — Active Scenario:{" "}
                <strong className="mono">{overview?.simulation?.active_scenario || "FLOOD_HYDERABAD"}</strong>{" "}
                ({overview?.simulation?.status || "RUNNING"}). Simulated GPS and scenario datasets are explicitly labelled.
              </span>
              <button className="btn btn-sm" onClick={() => setSection("settings")}>
                {t("simControls")}
              </button>
            </div>
          )}

          {user.role.name === "VIEWER" && (
            <div className="alert-banner alert-error">
              <span>
                Signed in as <strong>VIEWER</strong> (Read-Only role). Actions like adding stock, creating incidents, running agents, or approving dispatches require an operational role.
              </span>
              <button className="btn btn-primary btn-sm" onClick={switchToAdminDemo}>
                Switch to Super Admin (Full Access)
              </button>
            </div>
          )}

          {section === "overview" && (
            <OverviewPanel language={language} overview={overview} onNavigate={setSection} />
          )}

          {section === "map" && (
            <div className="card">
              <div className="card-title">{t("nav_map")} (Leaflet + OpenStreetMap)</div>
              <EmergencyMap
                incidents={incidents}
                warehouses={warehouses}
                suppliers={suppliers}
                vehicles={vehicles}
                reliefCentres={reliefCentres}
                restrictions={restrictions}
                deliveries={deliveries}
              />
            </div>
          )}

          {section === "agents" && (
            <AgentControlCentre
              language={language}
              agents={agents}
              latestExecution={latestExecution}
              executions={executions}
              approvals={approvals}
              incidents={incidents}
              onRefresh={refreshAll}
            />
          )}

          {section === "incidents" && (
            <IncidentsPanel language={language} incidents={incidents} onRefresh={refreshAll} />
          )}

          {section === "inventory" && (
            <InventoryPanel
              language={language}
              warehouses={warehouses}
              inventory={inventory}
              transactions={transactions}
              onRefresh={refreshAll}
            />
          )}

          {section === "suppliers" && (
            <SupplierPanel
              language={language}
              suppliers={suppliers}
              purchaseOrders={purchaseOrders}
              onRefresh={refreshAll}
            />
          )}

          {section === "fleet" && (
            <FleetPanel language={language} vehicles={vehicles} onRefresh={refreshAll} />
          )}

          {(section === "routes" || section === "orders" || section === "deliveries") && (
            <DeliveriesAndRoutesPanel
              language={language}
              mode={section}
              warehouses={warehouses}
              reliefCentres={reliefCentres}
              vehicles={vehicles}
              inventory={inventory}
              restrictions={restrictions}
              deliveries={deliveries}
              routes={routes}
              autoGps={autoGps}
              onToggleAutoGps={() => setAutoGps((v) => !v)}
              onRefresh={refreshAll}
            />
          )}

          {(section === "analytics" ||
            section === "communications" ||
            section === "users" ||
            section === "settings") && (
            <AnalyticsCommsAdminPanel
              mode={section}
              language={language}
              theme={theme}
              onToggleTheme={() => setTheme(theme === "dark" ? "light" : "dark")}
              onLanguageChange={handleLanguageChange}
              overview={overview}
              communications={communications}
              incidents={incidents}
              reliefCentres={reliefCentres}
              usersList={usersList}
              auditLogs={auditLogs}
              onRefresh={refreshAll}
            />
          )}
        </main>
      </div>
    </div>
  );
}
