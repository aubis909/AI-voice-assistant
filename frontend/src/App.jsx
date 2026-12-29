import React, { useCallback, useEffect, useRef, useState } from "react";
import { BarChart3, History, PhoneCall } from "lucide-react";

import CallPanel from "./components/CallPanel.jsx";
import VoiceControlPanel from "./components/VoiceControlPanel.jsx";
import CallHistory from "./components/CallHistory.jsx";
import ManagerDashboard from "./components/ManagerDashboard.jsx";
import { useVoiceCall } from "./hooks/useVoiceCall.js";

const DEFAULT_SETTINGS = {
  speed: 1.0,
  tone: "Friendly",
  voice: "aria_warm",
  language: "Auto-detect",
  reply_length: "Short",
  custom_instructions: "",
};

export default function App() {
  const [activeTab, setActiveTab] = useState("live"); // live | history | dashboard
  const [health, setHealth] = useState(null);
  const [orders, setOrders] = useState([]);
  const [voices, setVoices] = useState([]);
  const [settings, setSettings] = useState(DEFAULT_SETTINGS);
  const [calls, setCalls] = useState([]);
  const [selectedCallId, setSelectedCallId] = useState(null);
  const [dashboard, setDashboard] = useState(null);

  const saveTimerRef = useRef(null);

  const fetchAll = useCallback(async () => {
    try {
      const [hRes, oRes, sRes, vRes, cRes, dRes] = await Promise.all([
        fetch("/api/health"),
        fetch("/api/orders"),
        fetch("/api/settings"),
        fetch("/api/voices"),
        fetch("/api/calls"),
        fetch("/api/dashboard"),
      ]);
      if (hRes.ok) setHealth(await hRes.json());
      if (oRes.ok) setOrders((await oRes.json()).orders || []);
      if (sRes.ok) setSettings((await sRes.json()).settings || DEFAULT_SETTINGS);
      if (vRes.ok) setVoices((await vRes.json()).voices || []);
      if (cRes.ok) setCalls((await cRes.json()).calls || []);
      if (dRes.ok) setDashboard(await dRes.json());
    } catch (_) {
      setHealth({ status: "down", groq_configured: false, tts_provider: "offline" });
    }
  }, []);

  useEffect(() => {
    fetchAll();
  }, [fetchAll]);

  const refreshCallsAndDashboard = useCallback(async () => {
    try {
      const [cRes, dRes] = await Promise.all([fetch("/api/calls"), fetch("/api/dashboard")]);
      if (cRes.ok) setCalls((await cRes.json()).calls || []);
      if (dRes.ok) setDashboard(await dRes.json());
    } catch (_) {}
  }, []);

  const voiceCall = useVoiceCall({
    onOrdersUpdated: (updatedOrders) => setOrders(updatedOrders),
    onCallEnded: () => {
      refreshCallsAndDashboard();
    },
  });

  const handleChangeSetting = useCallback(
    (key, value) => {
      setSettings((prev) => {
        const next = { ...prev, [key]: value };
        // Debounce only custom_instructions typing; send sliders/buttons immediately
        if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
        const sendNow = () => {
          if (voiceCall.callActive) {
            voiceCall.sendLiveSettings(next);
          } else {
            fetch("/api/settings", {
              method: "PUT",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(next),
            }).catch(() => {});
          }
        };
        if (key === "custom_instructions") {
          saveTimerRef.current = setTimeout(sendNow, 300);
        } else {
          sendNow();
        }
        return next;
      });
    },
    [voiceCall]
  );

  const handleResetSettings = useCallback(async () => {
    const res = await fetch("/api/settings/reset", { method: "POST" });
    if (res.ok) {
      const data = await res.json();
      setSettings(data.settings);
      if (voiceCall.callActive) {
        voiceCall.sendLiveSettings(data.settings);
      }
    }
  }, [voiceCall]);

  const handleResetOrders = useCallback(async () => {
    const res = await fetch("/api/orders/reset", { method: "POST" });
    if (res.ok) {
      const data = await res.json();
      setOrders(data.orders || []);
    }
  }, []);

  const handleOpenCall = useCallback((cid) => {
    setSelectedCallId(cid);
    setActiveTab("history");
  }, []);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">A</div>
          <div>
            <div className="brand-title serif">Aura Skincare</div>
            <div className="brand-sub">Aria AI Voice Agent & Support Control Panel</div>
          </div>
        </div>

        <nav className="nav-tabs">
          <button
            className={`nav-tab ${activeTab === "live" ? "active" : ""}`}
            onClick={() => setActiveTab("live")}
          >
            <PhoneCall size={15} /> Live Call & Controls
          </button>
          <button
            className={`nav-tab ${activeTab === "history" ? "active" : ""}`}
            onClick={() => {
              setActiveTab("history");
              refreshCallsAndDashboard();
            }}
          >
            <History size={15} /> Call History ({calls.length})
          </button>
          <button
            className={`nav-tab ${activeTab === "dashboard" ? "active" : ""}`}
            onClick={() => {
              setActiveTab("dashboard");
              refreshCallsAndDashboard();
            }}
          >
            <BarChart3 size={15} /> Manager Dashboard
          </button>
        </nav>

        <div>
          {health ? (
            health.status === "down" ? (
              <span className="provider-pill warn">Backend offline</span>
            ) : !health.groq_configured ? (
              <span className="provider-pill warn">Missing GROQ_API_KEY in .env</span>
            ) : (
              <span className="provider-pill">
                Groq + {health.tts_provider === "sarvam" ? "Sarvam TTS" : "Edge Neural TTS"}
              </span>
            )
          ) : null}
        </div>
      </header>

      <main className="main-content">
        {activeTab === "live" && (
          <div className="split-grid">
            <CallPanel
              callActive={voiceCall.callActive}
              callId={voiceCall.callId}
              status={voiceCall.status}
              transcript={voiceCall.transcript}
              toolEvents={voiceCall.toolEvents}
              handoff={voiceCall.handoff}
              error={voiceCall.error}
              micLevel={voiceCall.micLevel}
              isMuted={voiceCall.isMuted}
              lastCallRecord={voiceCall.lastCallRecord}
              orders={orders}
              onStartCall={voiceCall.startCall}
              onEndCall={voiceCall.endCall}
              onToggleMute={voiceCall.toggleMute}
              onSendText={voiceCall.sendTextTurn}
              onResetOrders={handleResetOrders}
              onInspectCall={handleOpenCall}
            />
            <VoiceControlPanel
              settings={settings}
              voices={voices}
              callActive={voiceCall.callActive}
              onChangeSetting={handleChangeSetting}
              onResetDefaults={handleResetSettings}
            />
          </div>
        )}

        {activeTab === "history" && (
          <CallHistory
            calls={calls}
            selectedCallId={selectedCallId}
            onSelectCall={setSelectedCallId}
          />
        )}

        {activeTab === "dashboard" && (
          <ManagerDashboard dashboard={dashboard} onOpenCall={handleOpenCall} />
        )}
      </main>
    </div>
  );
}
