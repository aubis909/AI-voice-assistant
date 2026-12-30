import React from "react";
import { AlertTriangle, BarChart3, ExternalLink } from "lucide-react";

export default function ManagerDashboard({ dashboard, onOpenCall }) {
  if (!dashboard) {
    return <div className="card muted">Loading dashboard analytics...</div>;
  }

  const maxIntent = Math.max(1, ...(dashboard.top_intents || []).map((i) => i.count));

  return (
    <div>
      {/* KPI Cards */}
      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="muted">Calls Handled</div>
          <div className="kpi-value">{dashboard.total_calls}</div>
          <div className="muted" style={{ fontSize: 12 }}>Total recorded sessions</div>
        </div>
        <div className="kpi-card">
          <div className="muted">Resolution Rate</div>
          <div className="kpi-value">{dashboard.resolution_rate}%</div>
          <div className="muted" style={{ fontSize: 12 }}>
            {dashboard.resolved_calls} resolved autonomously
          </div>
        </div>
        <div className="kpi-card">
          <div className="muted">Human Handoff Rate</div>
          <div className="kpi-value" style={{ color: "var(--terracotta)" }}>
            {dashboard.handoff_rate}%
          </div>
          <div className="muted" style={{ fontSize: 12 }}>
            {dashboard.escalated_calls} escalated to specialist
          </div>
        </div>
        <div className="kpi-card">
          <div className="muted">Avg Response Time</div>
          <div className="kpi-value">
            {dashboard.avg_latency_ms ? `${(dashboard.avg_latency_ms / 1000).toFixed(2)}s` : "—"}
          </div>
          <div className="muted" style={{ fontSize: 12 }}>Target: under 2.0s</div>
        </div>
      </div>

      {/* Breakdown Row */}
      <div className="split-grid" style={{ marginBottom: 20 }}>
        <div className="card">
          <h3 className="card-title" style={{ marginBottom: 14, fontSize: 16 }}>
            <BarChart3 size={16} /> Top Call Reasons (Intents)
          </h3>
          {dashboard.top_intents?.length ? (
            dashboard.top_intents.map((item) => (
              <div key={item.intent} className="bar-row">
                <div style={{ width: 155, fontSize: 12.5, fontWeight: 500 }}>
                  {item.intent.replaceAll("_", " ")}
                </div>
                <div className="bar-track">
                  <div
                    className="bar-fill"
                    style={{ width: `${Math.round((item.count / maxIntent) * 100)}%` }}
                  />
                </div>
                <div style={{ width: 28, textAlign: "right", fontWeight: 600 }}>
                  {item.count}
                </div>
              </div>
            ))
          ) : (
            <p className="muted">Complete a few calls to populate top call reasons.</p>
          )}
        </div>

        <div className="card">
          <h3 className="card-title" style={{ marginBottom: 14, fontSize: 16 }}>
            Languages & Customer Sentiment
          </h3>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
            <div>
              <div className="muted" style={{ fontSize: 12, marginBottom: 8, fontWeight: 600 }}>
                BY LANGUAGE
              </div>
              {dashboard.languages?.length ? (
                dashboard.languages.map((l) => (
                  <div
                    key={l.language}
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      padding: "6px 0",
                      borderBottom: "1px solid var(--border)",
                      fontSize: 13.5,
                    }}
                  >
                    <span>{l.language}</span>
                    <strong>{l.count}</strong>
                  </div>
                ))
              ) : (
                <p className="muted">—</p>
              )}
            </div>
            <div>
              <div className="muted" style={{ fontSize: 12, marginBottom: 8, fontWeight: 600 }}>
                BY SENTIMENT
              </div>
              {dashboard.sentiments?.length ? (
                dashboard.sentiments.map((s) => (
                  <div
                    key={s.sentiment}
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      padding: "6px 0",
                      borderBottom: "1px solid var(--border)",
                      fontSize: 13.5,
                    }}
                  >
                    <span>{s.sentiment}</span>
                    <strong>{s.count}</strong>
                  </div>
                ))
              ) : (
                <p className="muted">—</p>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Calls Needing Follow-Up */}
      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title" style={{ fontSize: 16 }}>
              <AlertTriangle size={16} color="var(--terracotta)" /> Calls Needing Manager Follow-Up
            </h3>
            <p className="muted">
              Escalated handoffs, unresolved inquiries, or frustrated/negative sentiment calls.
            </p>
          </div>
        </div>

        {dashboard.follow_up_calls?.length ? (
          <div className="followup-table-scroll">
            <table className="orders-table">
              <thead>
                <tr>
                  <th>Call ID</th>
                  <th>Intent</th>
                  <th>Order</th>
                  <th>Status</th>
                  <th>Sentiment</th>
                  <th>Summary</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {dashboard.follow_up_calls.map((c) => (
                  <tr key={c.call_id}>
                    <td><strong>{c.call_id}</strong></td>
                    <td>{c.customer_intent.replaceAll("_", " ")}</td>
                    <td>{c.order_id || "—"}</td>
                    <td>
                      <span className="order-status Cancelled">{c.resolution_status}</span>
                    </td>
                    <td>{c.customer_sentiment}</td>
                    <td style={{ maxWidth: 340 }}>{c.call_summary}</td>
                    <td>
                      <button
                        className="btn btn-sm"
                        onClick={() => onOpenCall(c.call_id)}
                      >
                        Inspect <ExternalLink size={12} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="muted">No calls currently flagged for follow-up.</p>
        )}
      </div>
    </div>
  );
}
