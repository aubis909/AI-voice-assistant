import React, { useRef, useState } from "react";
import { Play, RotateCcw, ShieldCheck, Sliders, Square } from "lucide-react";

const TONES = ["Friendly", "Formal", "Empathetic"];
const LANGUAGES = ["Auto-detect", "English", "Hindi", "Hinglish", "Marathi"];
const LENGTHS = ["Short", "Detailed"];

export default function VoiceControlPanel({
  settings,
  voices,
  callActive,
  onChangeSetting,
  onResetDefaults,
}) {
  const [previewingId, setPreviewingId] = useState(null);
  const [previewError, setPreviewError] = useState(null);
  const previewAudioRef = useRef(null);

  const stopPreview = () => {
    if (previewAudioRef.current) {
      previewAudioRef.current.pause();
      previewAudioRef.current = null;
    }
    setPreviewingId(null);
  };

  const handlePreview = async (e, voiceId) => {
    e.stopPropagation();
    setPreviewError(null);

    if (previewingId === voiceId) {
      stopPreview();
      return;
    }

    stopPreview();
    setPreviewingId(voiceId);

    try {
      const res = await fetch("/api/voices/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ voice_id: voiceId, speed: settings.speed }),
      });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || "Could not generate voice preview.");
      }
      const data = await res.json();
      const audio = new Audio(`data:${data.mime_type};base64,${data.audio_base64}`);
      previewAudioRef.current = audio;
      audio.onended = () => setPreviewingId(null);
      audio.onerror = () => {
        setPreviewingId(null);
        setPreviewError("Audio playback failed for voice preview.");
      };
      await audio.play();
    } catch (err) {
      setPreviewingId(null);
      setPreviewError(err.message);
    }
  };

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <h2 className="card-title">
            <Sliders size={17} /> Voice Control Panel
          </h2>
          <p className="muted">
            {callActive
              ? "Live call active — changes apply immediately on Aria's next reply."
              : "Changes save automatically and persist across page refreshes."}
          </p>
        </div>
        <button className="btn btn-sm" onClick={onResetDefaults} title="Reset to default settings">
          <RotateCcw size={13} /> Reset
        </button>
      </div>

      {/* Speed */}
      <div className="control-group">
        <div className="control-label">
          <span>Speaking Speed: <strong>{Number(settings.speed).toFixed(2)}x</strong></span>
          <span className="live-tag">Applies live</span>
        </div>
        <input
          type="range"
          min="0.7"
          max="1.3"
          step="0.05"
          value={settings.speed}
          onChange={(e) => onChangeSetting("speed", parseFloat(e.target.value))}
          className="slider"
        />
        <div
          className="muted"
          style={{ display: "flex", justifyContent: "space-between", fontSize: 11.5 }}
        >
          <span>0.7x (Slower)</span>
          <span>1.0x (Normal)</span>
          <span>1.3x (Faster)</span>
        </div>
      </div>

      {/* Tone */}
      <div className="control-group">
        <div className="control-label">
          <span>Tone (changes Aria's wording)</span>
          <span className="live-tag">Applies live</span>
        </div>
        <div className="pill-group">
          {TONES.map((t) => (
            <button
              key={t}
              type="button"
              className={`pill-option ${settings.tone === t ? "selected" : ""}`}
              onClick={() => onChangeSetting("tone", t)}
            >
              {t}
            </button>
          ))}
        </div>
      </div>

      {/* Voice */}
      <div className="control-group">
        <div className="control-label">
          <span>Voice</span>
          <span className="live-tag">Applies live</span>
        </div>
        {previewError && (
          <div className="alert alert-error" style={{ padding: "8px 10px", fontSize: 12 }}>
            {previewError}
          </div>
        )}
        <div className="voice-list">
          {voices.map((v) => {
            const selected = settings.voice === v.id;
            const isPlaying = previewingId === v.id;
            return (
              <div
                key={v.id}
                className={`voice-row ${selected ? "selected" : ""}`}
                onClick={() => onChangeSetting("voice", v.id)}
              >
                <div>
                  <div style={{ fontWeight: 600, fontSize: 13.5 }}>{v.name}</div>
                  <div className="muted" style={{ fontSize: 12 }}>{v.description}</div>
                </div>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={(e) => handlePreview(e, v.id)}
                >
                  {isPlaying ? <Square size={12} /> : <Play size={12} />}
                  {isPlaying ? "Stop" : "Preview"}
                </button>
              </div>
            );
          })}
        </div>
      </div>

      {/* Language */}
      <div className="control-group">
        <div className="control-label">
          <span>Language</span>
          <span className="live-tag">Applies live</span>
        </div>
        <div className="pill-group">
          {LANGUAGES.map((lang) => (
            <button
              key={lang}
              type="button"
              className={`pill-option ${settings.language === lang ? "selected" : ""}`}
              onClick={() => onChangeSetting("language", lang)}
            >
              {lang}
            </button>
          ))}
        </div>
      </div>

      {/* Reply Length */}
      <div className="control-group">
        <div className="control-label">
          <span>Reply Length</span>
          <span className="live-tag">Applies live</span>
        </div>
        <div className="pill-group">
          {LENGTHS.map((len) => (
            <button
              key={len}
              type="button"
              className={`pill-option ${settings.reply_length === len ? "selected" : ""}`}
              onClick={() => onChangeSetting("reply_length", len)}
            >
              {len}
            </button>
          ))}
        </div>
      </div>

      {/* Custom Instructions */}
      <div className="control-group" style={{ marginBottom: 10 }}>
        <div className="control-label">
          <span>Custom Instructions</span>
          <span className="live-tag">Applies live</span>
        </div>
        <textarea
          rows={3}
          className="textarea-input"
          placeholder="Example: Tell customers about this week's offer, 10% off orders above ₹999."
          value={settings.custom_instructions || ""}
          onChange={(e) => onChangeSetting("custom_instructions", e.target.value)}
        />
      </div>

      <div className="alert alert-info" style={{ marginBottom: 0, fontSize: 12.5 }}>
        <ShieldCheck size={16} style={{ flexShrink: 0, marginTop: 1 }} />
        <div>
          <strong>Policy always wins:</strong> Brand guardrails and code-level cancellation rules cannot be overridden by custom instructions.
        </div>
      </div>
    </div>
  );
}
