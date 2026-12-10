import React, { useState } from "react";
import { Activity, ArrowRight, CheckCircle2, Cpu, Play, XCircle } from "lucide-react";
import { apiRequest } from "../services/api";
import { AgentInfo, ApprovalRecord, Incident, LanguageCode } from "../types";
import { translate } from "../i18n/translations";

interface Props {
  language: LanguageCode;
  agents: AgentInfo[];
  latestExecution: any;
  executions: any[];
  approvals: ApprovalRecord[];
  incidents: Incident[];
  onRefresh: () => Promise<void>;
}

export const AgentControlCentre: React.FC<Props> = ({
  language,
  agents,
  latestExecution,
  executions,
  approvals,
  incidents,
  onRefresh,
}) => {
  const t = (k: string) => translate(language, k);
  const [selectedIncidentId, setSelectedIncidentId] = useState<number>(incidents[0]?.id || 1);
  const [faultAgent, setFaultAgent] = useState<string>("");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reasonMap, setReasonMap] = useState<Record<number, string>>({});

  const triggerWorkflow = async () => {
    const incId = selectedIncidentId || incidents[0]?.id;
    if (!incId) return;
    setRunning(true);
    setError(null);
    try {
      await apiRequest(`/api/agents/run/${incId}`, {
        method: "POST",
        body: JSON.stringify({ simulate_failure_agent: faultAgent || null }),
      });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
      await onRefresh();
    } finally {
      setRunning(false);
    }
  };

  const decideApproval = async (approvalId: number, decision: "APPROVED" | "REJECTED") => {
    setError(null);
    try {
      await apiRequest(`/api/agents/approvals/${approvalId}/decide`, {
        method: "POST",
        body: JSON.stringify({
          decision,
          reason: reasonMap[approvalId] || `Coordinator ${decision.toLowerCase()}`,
        }),
      });
      await onRefresh();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const approveAllPending = async () => {
    setError(null);
    const pending = approvals.filter((a) => a.status === "PENDING");
    for (const a of pending) {
      try {
        await apiRequest(`/api/agents/approvals/${a.id}/decide`, {
          method: "POST",
          body: JSON.stringify({ decision: "APPROVED", reason: "Batch coordinator approval" }),
        });
      } catch (err: any) {
        setError(err.message);
        break;
      }
    }
    await onRefresh();
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {error && <div className="alert-banner alert-error">{error}</div>}

      {/* Trigger Controls */}
      <div className="card">
        <div className="card-title">
          <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Cpu size={17} /> LangGraph 7-Agent Orchestration Pipeline
          </span>
          {latestExecution && (
            <span className="badge badge-info">
              {latestExecution.execution_id} · {latestExecution.orchestrator_status}
            </span>
          )}
        </div>

        <div className="form-grid">
          <div>
            <label style={{ fontSize: 12, color: "var(--text-secondary)" }}>Target Incident</label>
            <select
              className="select"
              value={selectedIncidentId || incidents[0]?.id || ""}
              onChange={(e) => setSelectedIncidentId(Number(e.target.value))}
            >
              {incidents.map((inc) => (
                <option key={inc.id} value={inc.id}>
                  {inc.incident_code} — {inc.title} ({inc.severity})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label style={{ fontSize: 12, color: "var(--text-secondary)" }}>Fault Injection Test (Optional)</label>
            <select className="select" value={faultAgent} onChange={(e) => setFaultAgent(e.target.value)}>
              <option value="">None (Normal Run)</option>
              {agents.map((a) => (
                <option key={a.agent_name} value={a.agent_name}>
                  Simulate Failure: {a.agent_name}
                </option>
              ))}
            </select>
          </div>
          <div style={{ display: "flex", alignItems: "flex-end" }}>
            <button className="btn btn-primary" onClick={triggerWorkflow} disabled={running || incidents.length === 0}>
              <Play size={14} /> {running ? t("running") : t("runSwarm")}
            </button>
          </div>
        </div>

        {/* Visual Collaborative Pipeline */}
        <div className="workflow-pipeline">
          {agents.map((ag, idx) => (
            <React.Fragment key={ag.agent_name}>
              <div className="workflow-node">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                  <strong style={{ fontSize: 12 }}>{ag.agent_name.replace("Agent", "")}</strong>
                  <span
                    className={`badge ${
                      ag.task_status === "COMPLETED"
                        ? "badge-ok"
                        : ag.task_status === "FAILED"
                        ? "badge-danger"
                        : ag.task_status === "RUNNING"
                        ? "badge-warning"
                        : "badge-muted"
                    }`}
                  >
                    {ag.task_status}
                  </span>
                </div>
                <div style={{ fontSize: 11, color: "var(--text-secondary)", marginTop: 4 }}>{ag.role}</div>
              </div>
              {idx < agents.length - 1 && <ArrowRight size={16} color="var(--text-secondary)" />}
            </React.Fragment>
          ))}
        </div>
      </div>

      {/* Individual Agent Cards */}
      <div className="grid-3">
        {agents.map((ag) => (
          <div className="card" key={ag.agent_name}>
            <div className="card-title">
              <span style={{ fontSize: 13 }}>{ag.agent_name}</span>
              <span className={`badge ${ag.online ? "badge-ok" : "badge-danger"}`}>
                {ag.online ? "ONLINE" : "OFFLINE"}
              </span>
            </div>
            <div style={{ fontSize: 12, color: "var(--text-secondary)", marginBottom: 8 }}>{ag.current_task}</div>
            <div style={{ fontSize: 11, display: "flex", justifyContent: "space-between", color: "var(--text-secondary)" }}>
              <span>Retries: {ag.retry_count}</span>
              <span>{ag.last_execution_time ? new Date(ag.last_execution_time).toLocaleTimeString() : "—"}</span>
            </div>
            {ag.error && (
              <div className="alert-banner alert-error" style={{ marginTop: 8, marginBottom: 0, padding: 6, fontSize: 11 }}>
                {ag.error}
              </div>
            )}
          </div>
        ))}
      </div>

      {/* Human Approval Gate */}
      <div className="card">
        <div className="card-title">
          <span>{t("humanApprovalRequired")}</span>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            {approvals.some((a) => a.status === "PENDING") && (
              <button className="btn btn-success btn-sm" onClick={approveAllPending}>
                <CheckCircle2 size={13} /> Approve All Pending
              </button>
            )}
            <span className="badge badge-warning">
              {approvals.filter((a) => a.status === "PENDING").length} PENDING
            </span>
          </div>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Type</th>
                <th>Action Title</th>
                <th>Details</th>
                <th>Status</th>
                <th>Decision Reason / {t("actions")}</th>
              </tr>
            </thead>
            <tbody>
              {approvals.length === 0 && (
                <tr>
                  <td colSpan={5} style={{ color: "var(--text-secondary)" }}>{t("noData")}</td>
                </tr>
              )}
              {approvals.map((a) => (
                <tr key={a.id}>
                  <td><span className="badge badge-info">{a.approval_type}</span></td>
                  <td><strong>{a.title}</strong></td>
                  <td style={{ fontSize: 12, color: "var(--text-secondary)" }}>{a.description}</td>
                  <td>
                    <span
                      className={`badge ${
                        a.status === "APPROVED" ? "badge-ok" : a.status === "REJECTED" ? "badge-danger" : "badge-warning"
                      }`}
                    >
                      {a.status}
                    </span>
                    {a.decided_by_name && <div style={{ fontSize: 11, color: "var(--text-secondary)" }}>{a.decided_by_name}</div>}
                  </td>
                  <td>
                    {a.status === "PENDING" ? (
                      <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                        <input
                          className="input"
                          style={{ width: 150, padding: "4px 8px" }}
                          placeholder="Reason / Note"
                          value={reasonMap[a.id] || ""}
                          onChange={(e) => setReasonMap({ ...reasonMap, [a.id]: e.target.value })}
                        />
                        <button className="btn btn-success btn-sm" onClick={() => decideApproval(a.id, "APPROVED")}>
                          <CheckCircle2 size={13} /> {t("approve")}
                        </button>
                        <button className="btn btn-danger btn-sm" onClick={() => decideApproval(a.id, "REJECTED")}>
                          <XCircle size={13} /> {t("reject")}
                        </button>
                      </div>
                    ) : (
                      <span style={{ fontSize: 12, color: "var(--text-secondary)" }}>{a.decision_reason || "—"}</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Shared State & Execution Logs */}
      {executions.length > 0 && (
        <div className="card">
          <div className="card-title">
            <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Activity size={16} /> Recent LangGraph Execution History ({executions[0].execution_id})
            </span>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Step</th>
                  <th>Agent</th>
                  <th>Status</th>
                  <th>Decision Explanation</th>
                  <th>Tools</th>
                </tr>
              </thead>
              <tbody>
                {executions[0].tasks.map((tk: any) => (
                  <tr key={tk.step_order}>
                    <td className="mono">#{tk.step_order}</td>
                    <td><strong>{tk.agent_name}</strong></td>
                    <td><span className={`badge ${tk.status === "COMPLETED" ? "badge-ok" : "badge-danger"}`}>{tk.status}</span></td>
                    <td style={{ fontSize: 12 }}>{tk.decision_explanation}</td>
                    <td style={{ fontSize: 11, color: "var(--text-secondary)" }}>
                      {(tk.tool_results || []).map((tr: any) => tr.tool_name).join(", ")}
                    </td>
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
