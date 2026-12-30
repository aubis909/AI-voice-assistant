import { useCallback, useEffect, useRef, useState } from "react";

// Encode Float32Array chunks into a compact 16kHz mono PCM WAV Blob -> base64
function encodeWavBase64(chunks, inputSampleRate) {
  const totalLen = chunks.reduce((acc, c) => acc + c.length, 0);
  const merged = new Float32Array(totalLen);
  let offset = 0;
  for (const c of chunks) {
    merged.set(c, offset);
    offset += c.length;
  }

  // Downsample to 16kHz for fast Whisper upload
  const targetRate = 16000;
  const ratio = inputSampleRate / targetRate;
  const outLen = Math.max(1, Math.floor(merged.length / ratio));
  const samples = new Int16Array(outLen);
  for (let i = 0; i < outLen; i++) {
    const idx = Math.min(merged.length - 1, Math.floor(i * ratio));
    const s = Math.max(-1, Math.min(1, merged[idx]));
    samples[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }

  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);
  const writeStr = (off, str) => {
    for (let i = 0; i < str.length; i++) view.setUint8(off + i, str.charCodeAt(i));
  };

  writeStr(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  writeStr(8, "WAVE");
  writeStr(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, targetRate, true);
  view.setUint32(28, targetRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, "data");
  view.setUint32(40, samples.length * 2, true);

  let pos = 44;
  for (let i = 0; i < samples.length; i++, pos += 2) {
    view.setInt16(pos, samples[i], true);
  }

  const bytes = new Uint8Array(buffer);
  let binary = "";
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunkSize));
  }
  return btoa(binary);
}

export function useVoiceCall({ onOrdersUpdated, onCallEnded }) {
  const [callActive, setCallActive] = useState(false);
  const [callId, setCallId] = useState(null);
  const [status, setStatus] = useState("idle"); // idle | listening | thinking | speaking
  const [transcript, setTranscript] = useState([]);
  const [toolEvents, setToolEvents] = useState([]);
  const [handoff, setHandoff] = useState(null);
  const [error, setError] = useState(null);
  const [micLevel, setMicLevel] = useState(0);
  const [isMuted, setIsMuted] = useState(false);
  const [lastCallRecord, setLastCallRecord] = useState(null);

  const wsRef = useRef(null);
  const audioCtxRef = useRef(null);
  const streamRef = useRef(null);
  const processorRef = useRef(null);
  const currentAudioRef = useRef(null);
  const revealTimerRef = useRef(null);
  const activeAriaFullTextRef = useRef("");
  const activeAriaVisibleTextRef = useRef("");
  const basePlaybackSpeedRef = useRef(1.0);

  // VAD refs
  const statusRef = useRef("idle");
  const mutedRef = useRef(false);
  const isSpeakingUserRef = useRef(false);
  const speechChunksRef = useRef([]);
  const preRollChunksRef = useRef([]);
  const silenceStartRef = useRef(0);
  const speechStartRef = useRef(0);
  const speechOnsetFramesRef = useRef(0);
  const bargeInFramesRef = useRef(0);
  const noiseFloorRef = useRef(0.012);
  const lastActivityRef = useRef(Date.now());
  const silenceTimerRef = useRef(null);
  const autoEndPendingRef = useRef(false);

  const updateStatus = useCallback((next) => {
    statusRef.current = next;
    setStatus(next);
  }, []);

  const stopRevealTimer = useCallback(() => {
    if (revealTimerRef.current) {
      clearInterval(revealTimerRef.current);
      revealTimerRef.current = null;
    }
  }, []);

  const stopPlayback = useCallback(() => {
    stopRevealTimer();
    if (currentAudioRef.current) {
      const audio = currentAudioRef.current;
      currentAudioRef.current = null;
      try {
        audio.onended = null;
        audio.onerror = null;
        audio.pause();
        audio.removeAttribute("src");
        audio.load();
      } catch (_) {}
    }
  }, [stopRevealTimer]);

  const cleanupMedia = useCallback(() => {
    if (silenceTimerRef.current) {
      clearInterval(silenceTimerRef.current);
      silenceTimerRef.current = null;
    }
    stopPlayback();
    if (processorRef.current) {
      try {
        processorRef.current.disconnect();
      } catch (_) {}
      processorRef.current = null;
    }
    if (audioCtxRef.current) {
      try {
        audioCtxRef.current.close();
      } catch (_) {}
      audioCtxRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    isSpeakingUserRef.current = false;
    speechChunksRef.current = [];
    preRollChunksRef.current = [];
    mutedRef.current = false;
    setIsMuted(false);
    setMicLevel(0);
  }, [stopPlayback]);

  const toggleMute = useCallback(() => {
    const next = !mutedRef.current;
    mutedRef.current = next;
    setIsMuted(next);
    if (streamRef.current) {
      streamRef.current.getAudioTracks().forEach((t) => {
        t.enabled = !next;
      });
    }
    if (next) {
      isSpeakingUserRef.current = false;
      speechChunksRef.current = [];
      silenceStartRef.current = 0;
      bargeInFramesRef.current = 0;
      setMicLevel(0);
    } else {
      lastActivityRef.current = Date.now();
    }
  }, []);

  const playAudioBase64 = useCallback(
    (b64, mimeType, autoEnd = false) => {
      if (!b64) {
        // Reveal full text immediately if no audio
        if (activeAriaFullTextRef.current) {
          const full = activeAriaFullTextRef.current;
          activeAriaVisibleTextRef.current = full;
          setTranscript((prev) => {
            if (!prev.length || prev[prev.length - 1].role !== "aria") return prev;
            const copy = [...prev];
            copy[copy.length - 1] = { ...copy[copy.length - 1], text: full };
            return copy;
          });
        }
        updateStatus("listening");
        return;
      }
      stopPlayback();
      const audio = new Audio(`data:${mimeType};base64,${b64}`);
      currentAudioRef.current = audio;
      updateStatus("speaking");
      bargeInFramesRef.current = 0;

      // Progressively reveal Aria's words in sync with audio playback
      const fullText = activeAriaFullTextRef.current || "";
      const words = fullText ? fullText.split(/\s+/) : [];
      if (words.length > 0) {
        revealTimerRef.current = setInterval(() => {
          if (!audio || audio.paused || !audio.duration || !Number.isFinite(audio.duration)) {
            return;
          }
          const progress = Math.min(1, audio.currentTime / audio.duration);
          const count = Math.max(1, Math.min(words.length, Math.ceil(words.length * progress)));
          const partial = words.slice(0, count).join(" ");
          if (partial !== activeAriaVisibleTextRef.current) {
            activeAriaVisibleTextRef.current = partial;
            setTranscript((prev) => {
              if (!prev.length || prev[prev.length - 1].role !== "aria") return prev;
              const copy = [...prev];
              copy[copy.length - 1] = { ...copy[copy.length - 1], text: partial };
              return copy;
            });
          }
        }, 60);
      }

      audio.onended = () => {
        stopRevealTimer();
        if (fullText) {
          activeAriaVisibleTextRef.current = fullText;
          setTranscript((prev) => {
            if (!prev.length || prev[prev.length - 1].role !== "aria") return prev;
            const copy = [...prev];
            copy[copy.length - 1] = { ...copy[copy.length - 1], text: fullText };
            return copy;
          });
        }
        if (currentAudioRef.current === audio) {
          currentAudioRef.current = null;
        }
        lastActivityRef.current = Date.now();
        if (autoEnd || autoEndPendingRef.current) {
          autoEndPendingRef.current = false;
          cleanupMedia();
          setCallActive(false);
          updateStatus("idle");
        } else if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
          updateStatus("listening");
        }
      };

      audio.onerror = () => {
        if (currentAudioRef.current !== audio) return;
        stopRevealTimer();
        if (fullText) {
          setTranscript((prev) => {
            if (!prev.length || prev[prev.length - 1].role !== "aria") return prev;
            const copy = [...prev];
            copy[copy.length - 1] = { ...copy[copy.length - 1], text: fullText };
            return copy;
          });
        }
        currentAudioRef.current = null;
        setError("Could not play Aria's audio response. Check your browser speaker permissions.");
        updateStatus("listening");
      };

      audio.play().catch(() => {
        stopRevealTimer();
        setError("Browser blocked audio playback. Click anywhere on the page and try again.");
        updateStatus("listening");
      });
    },
    [cleanupMedia, stopPlayback, stopRevealTimer, updateStatus]
  );

  const startCall = useCallback(async () => {
    setError(null);
    setTranscript([]);
    setToolEvents([]);
    setHandoff(null);
    setLastCallRecord(null);
    autoEndPendingRef.current = false;

    // 1. Acquire microphone
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
    } catch (err) {
      setError(
        err.name === "NotAllowedError"
          ? "Microphone access was blocked. Please allow microphone permission in Chrome and click Start Call again."
          : `Could not access microphone: ${err.message}`
      );
      return;
    }

    streamRef.current = stream;

    // 2. Open WebSocket
    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    const wsUrl = `${proto}://${window.location.host}/ws/call`;
    const ws = new WebSocket(wsUrl);
    wsRef.current = ws;

    ws.onopen = () => {
      setCallActive(true);
      updateStatus("thinking");
      lastActivityRef.current = Date.now();

      // 3. Setup Web Audio API VAD
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      const ctx = new AudioCtx();
      audioCtxRef.current = ctx;
      const source = ctx.createMediaStreamSource(stream);
      const processor = ctx.createScriptProcessor(4096, 1, 1);
      processorRef.current = processor;

      const sampleRate = ctx.sampleRate;

      processor.onaudioprocess = (e) => {
        if (mutedRef.current) {
          setMicLevel(0);
          return;
        }
        const input = e.inputBuffer.getChannelData(0);
        let sumSq = 0;
        let zeroCrossings = 0;
        for (let i = 0; i < input.length; i++) {
          sumSq += input[i] * input[i];
          if (i > 0 && ((input[i - 1] >= 0 && input[i] < 0) || (input[i - 1] < 0 && input[i] >= 0))) {
            zeroCrossings += 1;
          }
        }
        const rms = Math.sqrt(sumSq / input.length);
        const zcr = zeroCrossings / input.length;
        // Voiced human speech falls in a characteristic ZCR band (rejects fan/hiss & low thumps)
        const isVoicedSpeechBand = zcr >= 0.012 && zcr <= 0.25;
        setMicLevel(Math.min(1, rms * 9));

        const now = Date.now();
        const currentStatus = statusRef.current;

        // Maintain ~850ms pre-roll buffer so barge-in captures the full start of an interruption
        const frameCopy = new Float32Array(input);
        preRollChunksRef.current.push(frameCopy);
        if (preRollChunksRef.current.length > 10) {
          preRollChunksRef.current.shift();
        }

        // Adapt ambient noise floor (handles steady room/TV background up to 0.08 RMS)
        if (currentStatus === "listening" && !isSpeakingUserRef.current) {
          noiseFloorRef.current = noiseFloorRef.current * 0.94 + Math.min(rms, 0.08) * 0.06;
        }

        const speechThreshold = Math.max(0.025, noiseFloorRef.current * 2.6);
        // AEC-friendly barge-in threshold + voiced-speech ZCR band so real customer speech
        // interrupts reliably (~250ms) while light background noise / taps / hiss do not
        const bargeInThreshold = Math.max(0.032, noiseFloorRef.current * 3.0);

        if (currentStatus === "speaking") {
          if (rms > bargeInThreshold && isVoicedSpeechBand) {
            bargeInFramesRef.current += 1;
            // ~3 frames of 4096 @ 48kHz ~= 250ms sustained voiced speech
            if (bargeInFramesRef.current >= 3) {
              const spokenSoFar = (activeAriaVisibleTextRef.current || "").trim();
              stopPlayback();
              if (spokenSoFar) {
                const interruptedText = `${spokenSoFar} — [interrupted]`;
                activeAriaVisibleTextRef.current = interruptedText;
                setTranscript((prev) => {
                  if (!prev.length || prev[prev.length - 1].role !== "aria") return prev;
                  const copy = [...prev];
                  copy[copy.length - 1] = { ...copy[copy.length - 1], text: interruptedText };
                  return copy;
                });
              }
              if (ws.readyState === WebSocket.OPEN) {
                ws.send(JSON.stringify({ type: "interrupt", spoken_text: spokenSoFar }));
              }
              updateStatus("listening");
              isSpeakingUserRef.current = true;
              speechStartRef.current = now;
              silenceStartRef.current = 0;
              speechChunksRef.current = [...preRollChunksRef.current];
              lastActivityRef.current = now;
              bargeInFramesRef.current = 0;
            }
          } else {
            // Leaky decay so brief inter-syllable dips don't block genuine interruptions
            bargeInFramesRef.current = Math.max(0, bargeInFramesRef.current - 1);
          }
          return;
        }

        if (currentStatus !== "listening") return;

        if (rms > speechThreshold && isVoicedSpeechBand) {
          lastActivityRef.current = now;
          silenceStartRef.current = 0;
          if (!isSpeakingUserRef.current) {
            speechOnsetFramesRef.current += 1;
            // Require 2 consecutive frames (~170ms) above threshold to ignore brief background spikes
            if (speechOnsetFramesRef.current >= 2) {
              isSpeakingUserRef.current = true;
              speechStartRef.current = now;
              speechChunksRef.current = [...preRollChunksRef.current];
              speechOnsetFramesRef.current = 0;
            }
          } else {
            speechChunksRef.current.push(frameCopy);
          }
        } else if (isSpeakingUserRef.current) {
          speechOnsetFramesRef.current = 0;
          speechChunksRef.current.push(frameCopy);
          if (!silenceStartRef.current) {
            silenceStartRef.current = now;
          } else if (now - silenceStartRef.current > 600) {
            // End of customer utterance
            const speechDur = now - speechStartRef.current;
            const chunks = speechChunksRef.current;
            isSpeakingUserRef.current = false;
            speechChunksRef.current = [];
            silenceStartRef.current = 0;

            if (speechDur >= 350 && ws.readyState === WebSocket.OPEN) {
              const wavBase64 = encodeWavBase64(chunks, sampleRate);
              updateStatus("thinking");
              ws.send(
                JSON.stringify({
                  type: "audio",
                  audio_base64: wavBase64,
                  mime_type: "audio/wav",
                })
              );
            }
          }
        } else {
          speechOnsetFramesRef.current = 0;
        }
      };

      source.connect(processor);
      processor.connect(ctx.destination);

      // 4. Silence check-in monitor (every 1s, triggers at 11s idle while listening)
      silenceTimerRef.current = setInterval(() => {
        if (
          !mutedRef.current &&
          statusRef.current === "listening" &&
          !isSpeakingUserRef.current &&
          ws.readyState === WebSocket.OPEN &&
          Date.now() - lastActivityRef.current > 11000
        ) {
          lastActivityRef.current = Date.now();
          ws.send(JSON.stringify({ type: "silence_timeout" }));
        }
      }, 1000);
    };

    ws.onmessage = (evt) => {
      const msg = JSON.parse(evt.data);
      if (msg.type === "session_started") {
        setCallId(msg.call_id);
        if (msg.settings?.speed) {
          basePlaybackSpeedRef.current = Number(msg.settings.speed) || 1.0;
        }
      } else if (msg.type === "status") {
        updateStatus(msg.status);
        if (msg.status === "listening") {
          lastActivityRef.current = Date.now();
        }
      } else if (msg.type === "transcript") {
        if (msg.entry?.role === "aria") {
          activeAriaFullTextRef.current = msg.entry.text || "";
          const firstWord = (msg.entry.text || "").split(/\s+/)[0] || "";
          activeAriaVisibleTextRef.current = firstWord;
          setTranscript((prev) => [...prev, { ...msg.entry, text: firstWord }]);
        } else {
          setTranscript((prev) => [...prev, msg.entry]);
        }
      } else if (msg.type === "tool_event") {
        setToolEvents((prev) => [...prev, msg.event]);
      } else if (msg.type === "orders_updated" && onOrdersUpdated) {
        onOrdersUpdated(msg.orders);
      } else if (msg.type === "handoff") {
        setHandoff(msg.handoff);
      } else if (msg.type === "audio") {
        if (msg.auto_end) autoEndPendingRef.current = true;
        playAudioBase64(msg.audio_base64, msg.mime_type, Boolean(msg.auto_end));
      } else if (msg.type === "error") {
        setError(msg.message);
      } else if (msg.type === "call_ended") {
        if (msg.call) {
          setLastCallRecord(msg.call);
          if (onCallEnded) onCallEnded(msg.call);
        }
        if (!autoEndPendingRef.current) {
          cleanupMedia();
          setCallActive(false);
          updateStatus("idle");
        }
      }
    };

    ws.onerror = () => {
      setError("Lost connection to the voice server. Make sure the backend is running.");
      cleanupMedia();
      setCallActive(false);
      updateStatus("idle");
    };

    ws.onclose = () => {
      if (!autoEndPendingRef.current) {
        cleanupMedia();
        setCallActive(false);
        updateStatus("idle");
      }
    };
  }, [cleanupMedia, onCallEnded, onOrdersUpdated, playAudioBase64, stopPlayback, updateStatus]);

  const endCall = useCallback(() => {
    stopPlayback();
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "end" }));
      updateStatus("thinking");
    } else {
      cleanupMedia();
      setCallActive(false);
      updateStatus("idle");
    }
  }, [cleanupMedia, stopPlayback, updateStatus]);

  const sendLiveSettings = useCallback((settings) => {
    // If speed slider is dragged while Aria is actively speaking, adjust current playback rate live too
    if (settings?.speed && currentAudioRef.current) {
      const targetSpeed = Number(settings.speed) || 1.0;
      const ratio = targetSpeed / (basePlaybackSpeedRef.current || 1.0);
      currentAudioRef.current.playbackRate = Math.max(0.65, Math.min(1.5, ratio));
    }
    if (settings?.speed && !currentAudioRef.current) {
      basePlaybackSpeedRef.current = Number(settings.speed) || 1.0;
    }
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "update_settings", settings }));
    }
  }, []);

  const sendTextTurn = useCallback(
    (text) => {
      if (!text.trim()) return;
      stopPlayback();
      if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
        lastActivityRef.current = Date.now();
        updateStatus("thinking");
        wsRef.current.send(JSON.stringify({ type: "text", text: text.trim() }));
      }
    },
    [stopPlayback, updateStatus]
  );

  useEffect(() => {
    return () => {
      cleanupMedia();
      if (wsRef.current) {
        try {
          wsRef.current.close();
        } catch (_) {}
      }
    };
  }, [cleanupMedia]);

  return {
    callActive,
    callId,
    status,
    transcript,
    toolEvents,
    handoff,
    error,
    setError,
    micLevel,
    isMuted,
    toggleMute,
    lastCallRecord,
    startCall,
    endCall,
    sendLiveSettings,
    sendTextTurn,
  };
}
