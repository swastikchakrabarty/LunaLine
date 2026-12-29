import { useState, type FormEvent } from "react";
import { Box, HelpCircle, Mic, Phone, PhoneMissed, PhoneOff, Send, Volume2 } from "lucide-react";
import type { ScenarioPreset } from "../scenarios/presets";
import { SCENARIO_PRESETS } from "../scenarios/presets";
import type { BookingOut, CustomerOut } from "../types/api";

interface PhoneSimulatorProps {
  bookings: BookingOut[];
  customers: CustomerOut[];
  selectedBookingId: number | null;
  onSelectBooking: (bookingId: number | null) => void;
  activeCallId: string | null;
  callEnded: boolean;
  busy: boolean;
  onStartCall: () => void;
  onSimulateNoAnswer: () => void;
  onEndCall: () => void;
  onSendDtmf: (digit: string) => void;
  onSendText: (text: string) => void;
  onQueryFaq: (question: string) => void;
  onRunPreset: (preset: ScenarioPreset) => void;
  lastAssistantMessage: string | null;
}

const KEYPAD_KEYS = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "*", "0", "#"];

interface SpeechRecognitionInstance {
  lang: string;
  onresult: ((ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  start: () => void;
}

export function PhoneSimulator({
  bookings,
  customers,
  selectedBookingId,
  onSelectBooking,
  activeCallId,
  callEnded,
  busy,
  onStartCall,
  onSimulateNoAnswer,
  onEndCall,
  onSendDtmf,
  onSendText,
  onQueryFaq,
  onRunPreset,
  lastAssistantMessage,
}: PhoneSimulatorProps) {
  const [replyText, setReplyText] = useState("");
  const [faqInput, setFaqInput] = useState("");
  const [voiceConsent, setVoiceConsent] = useState(false);
  const [show3dModel, setShow3dModel] = useState(false);

  const customersById = new Map(customers.map((c) => [c.id, c]));
  const eligibleBookings = bookings.filter((b) => b.status !== "cancelled");
  const selectedBooking =
    selectedBookingId !== null
      ? eligibleBookings.find((b) => b.id === selectedBookingId)
      : undefined;
  const selectedCustomer = selectedBooking ? customersById.get(selectedBooking.customer_id) : undefined;
  const callActive = Boolean(activeCallId) && !callEnded;
  const canStartCall = Boolean(selectedBooking && selectedBooking.status !== "cancelled" && !busy);

  const speakMessage = (text: string) => {
    if (!voiceConsent || typeof window === "undefined" || !("speechSynthesis" in window)) {
      return;
    }
    const utter = new SpeechSynthesisUtterance(text);
    window.speechSynthesis.speak(utter);
  };

  const handleStartMic = () => {
    if (!voiceConsent || typeof window === "undefined") {
      return;
    }
    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionInstance;
      webkitSpeechRecognition?: new () => SpeechRecognitionInstance;
    };
    const Ctor = win.SpeechRecognition ?? win.webkitSpeechRecognition;
    if (!Ctor) {
      return;
    }
    const rec = new Ctor();
    rec.lang = selectedCustomer?.preferred_language === "hi" ? "hi-IN" : "en-IN";
    rec.onresult = (ev) => {
      const spoken = ev.results[0]?.[0]?.transcript;
      if (spoken) {
        setReplyText(spoken);
      }
    };
    rec.start();
  };

  const handleTextSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!replyText.trim() || !callActive || busy) {
      return;
    }
    onSendText(replyText.trim());
    setReplyText("");
  };

  const handleFaqSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!faqInput.trim() || busy) {
      return;
    }
    onQueryFaq(faqInput.trim());
    setFaqInput("");
  };

  return (
    <section className="panel" aria-label="Simulated Phone Console">
      <div className="panel-header">
        <h2 className="panel-title">
          <Phone size={16} aria-hidden="true" />
          <span>Phone Simulator</span>
        </h2>
        <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
          <span className={`pill ${callActive ? "pill-ok" : "pill"}`}>
            {callActive ? "Connected" : callEnded ? "Ended" : "Idle"}
          </span>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setShow3dModel((v) => !v)}
            aria-expanded={show3dModel}
            title="Toggle Blender 3D Low-Poly Handset Reference"
          >
            <Box size={13} aria-hidden="true" />
            <span>{show3dModel ? "Hide 3D" : "3D Model"}</span>
          </button>
        </div>
      </div>

      {show3dModel && (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 10,
            padding: 10,
            borderRadius: 10,
            border: "1px solid var(--border-subtle)",
            background: "var(--bg-input)",
          }}
        >
          <img
            src="/assets/lunaline-phone-render.png"
            alt="Original low-poly 3D smartphone chassis modeled in Blender"
            style={{ width: 64, height: 96, objectFit: "contain" }}
          />
          <div style={{ fontSize: "0.75rem", color: "var(--text-secondary)" }}>
            <div style={{ color: "var(--text-primary)", fontWeight: 600 }}>
              Original Blender Handset Asset
            </div>
            <div>267 polygons · unbranded slate chassis</div>
            <a
              href="/assets/lunaline-phone.glb"
              download
              style={{ color: "var(--accent-sky)", textDecoration: "underline" }}
            >
              Download GLB (41 KB)
            </a>
          </div>
        </div>
      )}

      <div className="phone-bezel">
        <div className="phone-notch" aria-hidden="true" />

        <label htmlFor="visit-select" style={{ fontSize: "0.75rem", color: "var(--text-secondary)" }}>
          Active Eligible Visit / Customer
        </label>
        <select
          id="visit-select"
          className="select"
          value={selectedBooking ? String(selectedBooking.id) : ""}
          onChange={(e) => onSelectBooking(e.target.value ? Number(e.target.value) : null)}
          disabled={busy || eligibleBookings.length === 0}
        >
          {eligibleBookings.length === 0 ? (
            <option value="">No active eligible bookings available</option>
          ) : (
            eligibleBookings.map((b) => {
              const cust = customersById.get(b.customer_id);
              const dncTag = cust?.do_not_call ? " [OPTED-OUT]" : "";
              const istHour = b.start_time_ist.slice(11, 16);
              return (
                <option key={b.id} value={b.id}>
                  {b.booking_ref} · {b.customer_name} ({istHour} IST · {b.status}){dncTag}
                </option>
              );
            })
          )}
        </select>

        {eligibleBookings.length === 0 && (
          <div className="pill pill-warn" role="status">
            No active pending/confirmed bookings eligible for automated calls. Cancelled visits appear in schedule history.
          </div>
        )}

        {selectedCustomer?.do_not_call && (
          <div className="pill pill-danger" role="status">
            Customer marked do_not_call=true (automated calls blocked)
          </div>
        )}

        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 6 }}>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={onStartCall}
            disabled={!canStartCall}
          >
            <Phone size={13} aria-hidden="true" />
            <span>Start Call</span>
          </button>
          <button
            type="button"
            className="btn btn-sm"
            onClick={onSimulateNoAnswer}
            disabled={!canStartCall}
          >
            <PhoneMissed size={13} aria-hidden="true" />
            <span>No Answer</span>
          </button>
          <button
            type="button"
            className="btn btn-danger btn-sm"
            onClick={onEndCall}
            disabled={busy || !callActive}
          >
            <PhoneOff size={13} aria-hidden="true" />
            <span>End Call</span>
          </button>
        </div>

        <div className="dtmf-banner" role="note">
          <strong>Press 1</strong> to Confirm &middot; <strong>2</strong> to Cancel &middot;{" "}
          <strong>3</strong> to Reschedule
        </div>

        <div className="keypad-grid" role="group" aria-label="Telephone keypad 0 to 9">
          {KEYPAD_KEYS.map((digit) => (
            <button
              key={digit}
              type="button"
              className="key-btn"
              disabled={busy || !callActive}
              aria-label={`Press key ${digit}`}
              onClick={() => onSendDtmf(digit)}
            >
              {digit}
            </button>
          ))}
        </div>

        <form onSubmit={handleTextSubmit} style={{ display: "flex", gap: 6 }}>
          <input
            type="text"
            className="input"
            aria-label="Bilingual caller reply in English or Hindi"
            placeholder="Reply in English, Hindi, or Hinglish..."
            value={replyText}
            onChange={(e) => setReplyText(e.target.value)}
            disabled={busy || !callActive}
          />
          <button
            type="submit"
            className="btn btn-primary"
            disabled={busy || !callActive || !replyText.trim()}
            aria-label="Send caller reply"
          >
            <Send size={14} aria-hidden="true" />
            <span>Send</span>
          </button>
        </form>

        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 8,
            fontSize: "0.73rem",
            color: "var(--text-secondary)",
          }}
        >
          <label style={{ display: "flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
            <input
              type="checkbox"
              checked={voiceConsent}
              onChange={(e) => setVoiceConsent(e.target.checked)}
            />
            <span>Browser Voice Consent (Optional)</span>
          </label>
          {voiceConsent && (
            <div style={{ display: "flex", gap: 4 }}>
              <button
                type="button"
                className="btn btn-sm"
                onClick={handleStartMic}
                aria-label="Dictate caller message using browser microphone"
                title="Browser voice input"
              >
                <Mic size={12} aria-hidden="true" />
              </button>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => lastAssistantMessage && speakMessage(lastAssistantMessage)}
                disabled={!lastAssistantMessage}
                aria-label="Read latest agent message aloud"
                title="Play latest agent reply"
              >
                <Volume2 size={12} aria-hidden="true" />
              </button>
            </div>
          )}
        </div>
      </div>

      <form onSubmit={handleFaqSubmit} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <label htmlFor="faq-quick-input" style={{ fontSize: "0.75rem", color: "var(--text-secondary)" }}>
          Direct Grounded FAQ Check (RAG)
        </label>
        <div style={{ display: "flex", gap: 6 }}>
          <input
            id="faq-quick-input"
            type="text"
            className="input"
            placeholder="e.g. What is the inspection fee? or repair cost?"
            value={faqInput}
            onChange={(e) => setFaqInput(e.target.value)}
            disabled={busy}
          />
          <button
            type="submit"
            className="btn"
            disabled={busy || !faqInput.trim()}
            aria-label="Ask FAQ"
          >
            <HelpCircle size={14} aria-hidden="true" />
            <span>Ask FAQ</span>
          </button>
        </div>
      </form>

      <div>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            fontSize: "0.75rem",
            color: "var(--text-secondary)",
            marginBottom: 6,
          }}
        >
          <strong>Live Backend Scenario Presets</strong>
          <span>Real PG + Graph</span>
        </div>
        <div className="scenario-grid">
          {SCENARIO_PRESETS.map((preset) => (
            <button
              key={preset.id}
              type="button"
              className="btn btn-sm"
              style={{ justifyContent: "flex-start", textAlign: "left" }}
              title={preset.description}
              disabled={busy}
              onClick={() => onRunPreset(preset)}
            >
              {preset.label}
            </button>
          ))}
        </div>
      </div>
    </section>
  );
}

