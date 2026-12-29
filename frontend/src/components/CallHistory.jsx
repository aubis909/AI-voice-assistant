import React from "react";
import { Clock, FileJson, History, UserCheck, Wrench } from "lucide-react";

export default function CallHistory({ calls, selectedCallId, onSelectCall }) {
  const selectedCall = calls.find((c) => c.call_id === selectedCallId) || calls[0] || null;

  if (calls.length === 0) {
    return (
      <div className="card" style={{ textAlign: "center", padding: 48 }}>
        <History size={34} style={{ color: "var(--text-muted)", marginBottom: 10 }} />
        <h3>No calls recorded yet</h3>
        <p className="muted" style={{ marginTop: 6 }}>
          Complete a call with Aria on the Live Call tab and the full transcript, tools used, and structured JSON record will appear here.
        </p>
      </div>
    );
  }

  return (
    <div className="history-grid">
      {/* Left List */}
      <div className="card history-list-card">
        <h3 className="card-title history-list-header" style={{ fontSize: 16 }}>
          Past Calls ({calls.length})
        </h3>
        <div className="history-list-scroll">
          {calls.map((c) => {
          const rec = c.record || {};
          const active = selectedCall && selectedCall.call_id === c.call_id;
          return (
            <div
              key={c.call_id}
              className={`history-item ${active ? "selected" : ""}`}
              onClick={() => onSelectCall(c.call_id)}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong>{c.call_id}</strong>
                <span className={`order-status ${rec.resolution_status === "RESOLVED" ? "Delivered" : "Cancelled"}`}>
                  {rec.resolution_status || "RECORDED"}
                </span>
              </div>
              <div className="muted" style={{ fontSize: 12, marginTop: 3 }}>
                {rec.customer_intent || "GENERAL_INQUIRY"} {rec.order_id ? `• ${rec.order_id}` : ""} • {rec.language || "English"}
              </div>
              <div className="muted" style={{ fontSize: 11.5, marginTop: 4, display: "flex", gap: 10 }}>
                <span>{new Date(c.started_at).toLocaleString()}</span>
                <span>{c.duration_sec}s</span>
              </div>
            </div>
          );
        })}
        </div>
      </div>

      {/* Right Detail */}
      {selectedCall && (
        <div className="history-detail-scroll">
          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">{selectedCall.call_id} — Call Record</h2>
                <p className="muted">
                  <Clock size={12} style={{ verticalAlign: "middle" }} />{" "}
                  {new Date(selectedCall.started_at).toLocaleString()} • Duration: {selectedCall.duration_sec}s
                  {selectedCall.avg_latency_ms ? ` • Avg reply: ${(selectedCall.avg_latency_ms / 1000).toFixed(2)}s` : ""}
                </p>
              </div>
            </div>

            {selectedCall.handoff && (
              <div className="handoff-card" style={{ marginTop: 0, marginBottom: 14 }}>
                <h4>
                  <UserCheck size={15} /> Human Handoff Summary
                </h4>
                <div className="handoff-grid">
                  <div>
                    <div className="muted" style={{ fontSize: 11 }}>Customer</div>
                    <strong>{selectedCall.handoff.customer_name}</strong>
                  </div>
                  <div>
                    <div className="muted" style={{ fontSize: 11 }}>Order</div>
                    <strong>{selectedCall.handoff.order_id}</strong>
                  </div>
                  <div>
                    <div className="muted" style={{ fontSize: 11 }}>Reason</div>
                    <strong>{selectedCall.handoff.reason}</strong>
                  </div>
                </div>
                <div style={{ fontSize: 13 }}>{selectedCall.handoff.summary}</div>
              </div>
            )}

            <h4 style={{ fontSize: 14, marginBottom: 8, display: "flex", alignItems: "center", gap: 6 }}>
              <FileJson size={15} /> Structured Call Record
            </h4>
            <pre className="json-box">{JSON.stringify(selectedCall.record, null, 2)}</pre>

            {selectedCall.tool_events?.length > 0 && (
              <div style={{ marginTop: 16 }}>
                <h4 style={{ fontSize: 14, marginBottom: 8, display: "flex", alignItems: "center", gap: 6 }}>
                  <Wrench size={15} /> Tools Executed ({selectedCall.tool_events.length})
                </h4>
                <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  {selectedCall.tool_events.map((ev, i) => (
                    <div
                      key={i}
                      style={{
                        padding: "9px 12px",
                        borderRadius: 8,
                        border: "1px solid var(--border)",
                        background: "var(--bg)",
                        fontSize: 12.5,
                      }}
                    >
                      <div>
                        <strong>{ev.tool}</strong> <span className="muted">at {ev.timestamp}</span>
                      </div>
                      <div className="muted" style={{ marginTop: 2 }}>
                        Args: <code>{JSON.stringify(ev.args)}</code>
                      </div>
                      <div style={{ marginTop: 2 }}>
                        Outcome: <code>{ev.result?.ok ? "OK" : ev.result?.error || "REFUSED"}</code>{" "}
                        {ev.result?.message ? `— ${ev.result.message}` : ""}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div className="card">
            <h4 style={{ fontSize: 14.5, marginBottom: 10 }}>Full Transcript</h4>
            <div className="transcript-box" style={{ height: "auto", maxHeight: 380 }}>
              {(selectedCall.transcript || []).map((entry, idx) => (
                <div key={idx} className={`msg ${entry.role}`}>
                  <div>{entry.text}</div>
                  <div className="msg-meta">
                    <span>{entry.role === "aria" ? "Aria" : "Customer"}</span>
                    <span>{entry.timestamp}</span>
                    {entry.latency_ms != null && (
                      <span className="latency-chip">
                        {(entry.latency_ms / 1000).toFixed(2)}s
                      </span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
