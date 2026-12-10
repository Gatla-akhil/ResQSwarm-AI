import React, { useState } from "react";
import { ShieldAlert } from "lucide-react";
import { apiRequest, setStoredToken } from "../services/api";
import { LanguageCode, User } from "../types";
import { LANGUAGE_NAMES, translate } from "../i18n/translations";

interface Props {
  language: LanguageCode;
  onLanguageChange: (lang: LanguageCode) => void;
  onAuthenticated: (user: User) => void;
}

const DEMO_ACCOUNTS = [
  { label: "Super Admin", email: "admin@resqswarm.local", pass: "Admin@123" },
  { label: "Coordinator", email: "coordinator@resqswarm.local", pass: "Coord@123" },
  { label: "Warehouse Mgr", email: "warehouse@resqswarm.local", pass: "Ware@123" },
  { label: "Supplier", email: "supplier@resqswarm.local", pass: "Supp@123" },
  { label: "Fleet Mgr", email: "fleet@resqswarm.local", pass: "Fleet@123" },
  { label: "Relief Centre", email: "relief@resqswarm.local", pass: "Relief@123" },
  { label: "Viewer", email: "viewer@resqswarm.local", pass: "View@123" },
];

export const LoginView: React.FC<Props> = ({ language, onLanguageChange, onAuthenticated }) => {
  const [email, setEmail] = useState("admin@resqswarm.local");
  const [password, setPassword] = useState("Admin@123");
  const [fullName, setFullName] = useState("");
  const [roleName, setRoleName] = useState("EMERGENCY_COORDINATOR");
  const [mode, setMode] = useState<"login" | "register">("login");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const t = (k: string) => translate(language, k);

  const performLogin = async (em: string, pw: string) => {
    setError(null);
    setLoading(true);
    try {
      const data = await apiRequest<{ access_token: string; user: User }>("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: em, password: pw }),
      });
      setStoredToken(data.access_token);
      onAuthenticated(data.user);
    } catch (err: any) {
      setError(err.message || "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (mode === "login") {
      await performLogin(email, password);
    } else {
      setError(null);
      setLoading(true);
      try {
        await apiRequest("/api/auth/register", {
          method: "POST",
          body: JSON.stringify({
            email,
            full_name: fullName,
            password,
            role_name: roleName,
            preferred_language: language,
          }),
        });
        await performLogin(email, password);
      } catch (err: any) {
        setError(err.message || "Registration failed");
        setLoading(false);
      }
    }
  };

  return (
    <div style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center", padding: 20 }}>
      <div className="card" style={{ width: "100%", maxWidth: 480 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
          <div className="brand-title">
            <ShieldAlert size={22} /> {t("appTitle")}
          </div>
          <select
            className="select"
            style={{ width: 155 }}
            value={language}
            onChange={(e) => onLanguageChange(e.target.value as LanguageCode)}
            aria-label="Language"
          >
            {Object.entries(LANGUAGE_NAMES).map(([code, name]) => (
              <option key={code} value={code}>
                {name}
              </option>
            ))}
          </select>
        </div>

        <h2 style={{ margin: "0 0 4px", fontSize: 18 }}>{t("loginTitle")}</h2>
        <p style={{ margin: "0 0 16px", color: "var(--text-secondary)", fontSize: 13 }}>{t("loginSubtitle")}</p>

        {error && <div className="alert-banner alert-error">{error}</div>}

        <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {mode === "register" && (
            <>
              <input
                className="input"
                placeholder="Full Name"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                required
              />
              <select className="select" value={roleName} onChange={(e) => setRoleName(e.target.value)}>
                <option value="EMERGENCY_COORDINATOR">EMERGENCY_COORDINATOR (Full Operations)</option>
                <option value="WAREHOUSE_MANAGER">WAREHOUSE_MANAGER (Inventory & Stock)</option>
                <option value="FLEET_MANAGER">FLEET_MANAGER (Vehicles & Routes)</option>
                <option value="RELIEF_CENTRE">RELIEF_CENTRE (Requests & Delivery Confirm)</option>
                <option value="SUPPLIER">SUPPLIER (Catalogue & PO Confirm)</option>
                <option value="VIEWER">VIEWER (Read-Only)</option>
              </select>
            </>
          )}
          <div>
            <label style={{ fontSize: 12, color: "var(--text-secondary)" }}>{t("email")}</label>
            <input
              className="input"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </div>
          <div>
            <label style={{ fontSize: 12, color: "var(--text-secondary)" }}>{t("password")}</label>
            <input
              className="input"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </div>
          <button className="btn btn-primary" type="submit" disabled={loading} style={{ justifyContent: "center", marginTop: 4 }}>
            {loading ? t("running") : mode === "login" ? t("signIn") : "Register & Sign In"}
          </button>
        </form>

        <div style={{ marginTop: 12, textAlign: "center" }}>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setMode(mode === "login" ? "register" : "login")}
          >
            {mode === "login" ? "Need a Relief Centre / Supplier account? Register" : "Back to Sign In"}
          </button>
        </div>

        <div style={{ marginTop: 18, borderTop: "1px solid var(--border)", paddingTop: 14 }}>
          <div style={{ fontSize: 12, fontWeight: 600, color: "var(--text-secondary)", marginBottom: 8 }}>
            {t("quickDemoLogin")} (JWT Authenticated):
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
            {DEMO_ACCOUNTS.map((acc) => (
              <button
                key={acc.email}
                type="button"
                className="btn btn-sm"
                disabled={loading}
                onClick={() => performLogin(acc.email, acc.pass)}
              >
                {acc.label}
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
