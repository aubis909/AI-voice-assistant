import React, { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Mic,
  MicOff,
  Phone,
  PhoneOff,
  RotateCcw,
  Send,
  UserCheck,
  Volume2,
  Wrench,
  XCircle,
} from "lucide-react";

export default function CallPanel({
  callActive,
  callId,
  status,
  transcript,
  toolEvents,
  handoff,
  error,
  micLevel,
  isMuted,
  lastCallRecord,
  orders,
  onStartCall,
  onEndCall,
  onToggleMute,
  onSendText,
  onResetOrders,
  onInspectCall,
}) {
  const [typedText, setTypedText] = useState("");
  const [resetting, setResetting] = useState(false);
  const transcriptBoxRef = useRef(null);

  useEffect(() => {
    const el = transcriptBoxRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [transcript]);

  const handleSendText = (e) => {
    e.preventDefault();
    if (!typedText.trim() || !callActive) return;
    onSendText(typedText);
    setTypedText("");
  };

  const handleReset = async () => {
    setResetting(true);
    try {
      await onResetOrders();
    } finally {
      setResetting(false);
    }
  };

  const statusLabel = {
    idle: "Ready to Call",
    listening: "Listening",
    thinking: "Thinking",
    speaking: "Speaking",
  }[status] || "Ready";

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      {/* Live Call Card */}
      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Live Support Call — Aria</h2>
            <p className="muted">
              Speak naturally in English, Hindi, Hinglish, or Marathi. You can interrupt Aria mid-sentence.
            </p>
          </div>
          {callId && (
            <span className="status-badge idle" style={{ fontFamily: "monospace" }}>
              {callId}
            </span>
          )}
        </div>

        {error && (
          <div className="alert alert-error">
            <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} />
            <div>{error}</div>
          </div>
        )}

        {/* Call Stage */}
        <div className="call-stage">
          <div className="orb-wrap">
            <div className={`status-orb ${status}`}>
              {isMuted ? <MicOff size={24} /> : status === "speaking" ? <Volume2 size={24} /> : <Mic size={24} />}
            </div>
            <div>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <span className={`status-badge ${status}`}>{isMuted && callActive ? "Muted" : statusLabel}</span>
              </div>
              <div className="mic-meter" title="Live microphone level">
                <div
                  className="mic-meter-fill"
                  style={{ width: `${Math.round(micLevel * 100)}%` }}
                />
              </div>
              <p className="muted" style={{ fontSize: 11.5, marginTop: 4 }}>
                {isMuted && callActive
                  ? "Microphone muted — click Unmute to speak"
                  : status === "speaking"
                  ? "Speak clearly to interrupt Aria"
                  : status === "listening"
                  ? "Mic live — speak when ready"
                  : status === "thinking"
                  ? "Processing your request..."
                  : "Click Start Call to connect"}
              </p>
            </div>
          </div>

          <div style={{ display: "flex", gap: 10 }}>
            {!callActive ? (
              <button className="btn btn-primary" onClick={onStartCall}>
                <Phone size={16} /> Start Call
              </button>
            ) : (
              <>
                <button
                  className={`btn ${isMuted ? "btn-primary" : ""}`}
                  onClick={onToggleMute}
                  title={isMuted ? "Unmute microphone" : "Mute microphone"}
                >
                  {isMuted ? <MicOff size={16} /> : <Mic size={16} />}
                  {isMuted ? "Unmute" : "Mute"}
                </button>
                <button className="btn btn-danger" onClick={onEndCall}>
                  <PhoneOff size={16} /> End Call
                </button>
              </>
            )}
          </div>
        </div>

        {/* Live Transcript */}
        <div className="transcript-box" ref={transcriptBoxRef}>
          {transcript.length === 0 ? (
            <div className="muted" style={{ margin: "auto", textAlign: "center", maxWidth: 340 }}>
              Click <strong>Start Call</strong> to talk to Aria about Aura Skincare orders, cancellations, returns, or policies.
            </div>
          ) : (
            transcript.map((entry, idx) => (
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
            ))
          )}
        </div>

        {/* Optional typed input during active call for quiet testing */}
        {callActive && (
          <form className="text-fallback-row" onSubmit={handleSendText}>
            <input
              className="text-input"
              placeholder="Optional: type a customer message during the call (voice mic is always active)..."
              value={typedText}
              onChange={(e) => setTypedText(e.target.value)}
            />
            <button type="submit" className="btn btn-sm" disabled={!typedText.trim()}>
              <Send size={14} /> Send
            </button>
          </form>
        )}

        {/* Tool Calls Strip */}
        {toolEvents.length > 0 && (
          <div className="tool-strip">
            {toolEvents.map((ev, i) => {
              const ok = ev.result?.ok !== false;
              return (
                <span key={i} className={`tool-pill ${ok ? "ok" : "err"}`}>
                  {ok ? <CheckCircle2 size={13} /> : <XCircle size={13} />}
                  <Wrench size={12} />
                  <strong>{ev.tool}</strong>
                  <span>({ev.timestamp})</span>
                </span>
              );
            })}
          </div>
        )}

        {/* Simulated Human Handoff Card */}
        {handoff && (
          <div className="handoff-card">
            <h4>
              <UserCheck size={16} /> Human Specialist Handoff (Simulated)
            </h4>
            <div className="handoff-grid">
              <div>
                <div className="muted" style={{ fontSize: 11 }}>Customer</div>
                <strong>{handoff.customer_name}</strong>
              </div>
              <div>
                <div className="muted" style={{ fontSize: 11 }}>Order ID</div>
                <strong>{handoff.order_id}</strong>
              </div>
              <div>
                <div className="muted" style={{ fontSize: 11 }}>Reason</div>
                <strong>{handoff.reason}</strong>
              </div>
            </div>
            <div style={{ fontSize: 13 }}>
              <strong>Summary for agent:</strong> {handoff.summary}
            </div>
          </div>
        )}

        {/* Post-Call Structured Record Preview */}
        {!callActive && lastCallRecord && (
          <div style={{ marginTop: 16 }}>
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                marginBottom: 8,
              }}
            >
              <strong style={{ fontSize: 14 }}>
                Structured Call Record ({lastCallRecord.call_id})
              </strong>
              <button
                className="btn btn-sm"
                onClick={() => onInspectCall(lastCallRecord.call_id)}
              >
                Open in Call History
              </button>
            </div>
            <pre className="json-box">
              {JSON.stringify(lastCallRecord.record, null, 2)}
            </pre>
          </div>
        )}
      </div>

      {/* Test Helper Box */}
      <div className="card">
        <div className="card-header" style={{ marginBottom: 10 }}>
          <div>
            <h3 className="card-title" style={{ fontSize: 15.5 }}>
              Test Helper — Sample Aura Skincare Orders
            </h3>
            <p className="muted" style={{ fontSize: 12.5 }}>
              Use any Order ID + last 4 phone digits to test verification, cancellation, and policy guardrails.
            </p>
          </div>
          <button className="btn btn-sm" onClick={handleReset} disabled={resetting}>
            <RotateCcw size={13} /> {resetting ? "Resetting..." : "Reset demo data"}
          </button>
        </div>

        <div style={{ overflowX: "auto" }}>
          <table className="orders-table">
            <thead>
              <tr>
                <th>Order ID</th>
                <th>Customer</th>
                <th>Phone (last 4)</th>
                <th>Item</th>
                <th>Value</th>
                <th>Status</th>
                <th>Notes</th>
              </tr>
            </thead>
            <tbody>
              {orders.map((o) => {
                const statusKey = o.status.split(" ")[0];
                return (
                  <tr key={o.order_id}>
                    <td><strong>{o.order_id}</strong></td>
                    <td>{o.customer_name}</td>
                    <td><code>{o.phone_last4}</code></td>
                    <td>{o.item}</td>
                    <td>{o.value}</td>
                    <td>
                      <span className={`order-status ${statusKey}`}>{o.status}</span>
                    </td>
                    <td className="muted" style={{ fontSize: 12 }}>{o.notes}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
