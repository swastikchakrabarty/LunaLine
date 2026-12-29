import { useState, type FormEvent } from "react";
import type { ScenarioPreset } from "../scenarios/presets";
import { SCENARIO_PRESETS } from "../scenarios/presets";
import type { BookingOut, CustomerOut } from "../types/api";
import { formatBookingStatus } from "../utils/presentation";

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
  onResetDemo?: () => void;
  demoResetEnabled?: boolean;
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
  onResetDemo,
  demoResetEnabled = false,
  lastAssistantMessage,
}: PhoneSimulatorProps) {
  const [replyText, setReplyText] = useState("");
  const [faqInput, setFaqInput] = useState("");
  const [voiceConsent, setVoiceConsent] = useState(false);
  const [show3dModel, setShow3dModel] = useState(false);
  const [showScenarios, setShowScenarios] = useState(true);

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
    <section className="ops-section" aria-label="Phone Simulator">
      <div className="section-toolbar">
        <div>
          <h2 className="section-title">Phone Simulator</h2>
          <div className="section-subtitle">
            {callActive ? "Connected" : callEnded ? "Call ended" : "Select an appointment to dial"}
          </div>
        </div>
        <button
          type="button"
          className="btn btn-subtle btn-sm"
          onClick={() => setShow3dModel((v) => !v)}
          aria-expanded={show3dModel}
        >
          {show3dModel ? "Hide 3D handset" : "3D handset model"}
        </button>
      </div>

      {show3dModel && (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 12,
            padding: "10px 12px",
            borderRadius: 8,
            background: "var(--ivory)",
          }}
        >
          <img
            src="/assets/lunaline-phone-render.png"
            alt="Original 3D smartphone handset model"
            style={{ width: 52, height: 78, objectFit: "contain" }}
          />
          <div style={{ fontSize: "0.875rem", color: "var(--forest-ink-muted)" }}>
            <div style={{ color: "var(--forest)", fontWeight: 600 }}>
              Luna Line 3D Handset Model
            </div>
            <a
              href="/assets/lunaline-phone.glb"
              download
              style={{ color: "var(--gold-text)", fontWeight: 600 }}
            >
              Download GLB asset (41 KB)
            </a>
          </div>
        </div>
      )}

      <div className="handset-surface">
        <div>
          <label htmlFor="visit-select" className="handset-label">
            Active Appointment
          </label>
          <select
            id="visit-select"
            className="select"
            value={selectedBooking ? String(selectedBooking.id) : ""}
            onChange={(e) => onSelectBooking(e.target.value ? Number(e.target.value) : null)}
            disabled={busy || eligibleBookings.length === 0}
          >
            {eligibleBookings.length === 0 ? (
              <option value="">No active appointments available</option>
            ) : (
              eligibleBookings.map((b) => {
                const cust = customersById.get(b.customer_id);
                const optOutLabel = cust?.do_not_call ? " · Opted out" : "";
                const istHour = b.start_time_ist.slice(11, 16);
                return (
                  <option key={b.id} value={b.id}>
                    {b.customer_name} · {istHour} IST ({formatBookingStatus(b.status)}){optOutLabel}
                  </option>
                );
              })
            )}
          </select>
        </div>

        {eligibleBookings.length === 0 && (
          <div className="handset-prompt" role="status">
            No active appointments are available to call. Cancelled appointments stay on the Schedule.
          </div>
        )}

        {selectedCustomer?.do_not_call && (
          <div className="handset-prompt" role="status">
            This customer asked not to receive automated calls.
          </div>
        )}

        <div className="handset-action-row">
          <button
            type="button"
            className="btn btn-gold btn-sm"
            onClick={onStartCall}
            disabled={!canStartCall}
          >
            Place call
          </button>
          <button
            type="button"
            className="btn btn-handset-secondary btn-sm"
            onClick={onSimulateNoAnswer}
            disabled={!canStartCall}
          >
            No Answer
          </button>
          <button
            type="button"
            className="btn btn-handset-end btn-sm"
            onClick={onEndCall}
            disabled={busy || !callActive}
          >
            End Call
          </button>
        </div>

        <div className="handset-prompt" role="note">
          Prompt: Press <strong>1</strong> to confirm, <strong>2</strong> to cancel, or{" "}
          <strong>3</strong> to reschedule.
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

        <form onSubmit={handleTextSubmit} style={{ display: "flex", gap: 8 }}>
          <input
            type="text"
            className="input"
            aria-label="Caller message in English or Hindi"
            placeholder="Caller reply in English or Hindi..."
            value={replyText}
            onChange={(e) => setReplyText(e.target.value)}
            disabled={busy || !callActive}
          />
          <button
            type="submit"
            className="btn btn-gold"
            disabled={busy || !callActive || !replyText.trim()}
            aria-label="Send caller reply"
          >
            Send
          </button>
        </form>

        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 8,
            fontSize: "0.8125rem",
            color: "rgba(250, 249, 244, 0.85)",
          }}
        >
          <label style={{ display: "flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
            <input
              type="checkbox"
              checked={voiceConsent}
              onChange={(e) => setVoiceConsent(e.target.checked)}
            />
            <span>Browser voice input/speech</span>
          </label>
          {voiceConsent && (
            <div style={{ display: "flex", gap: 6 }}>
              <button
                type="button"
                className="btn btn-handset-secondary btn-sm"
                onClick={handleStartMic}
                aria-label="Dictate caller message using browser microphone"
              >
                Speak
              </button>
              <button
                type="button"
                className="btn btn-handset-secondary btn-sm"
                onClick={() => lastAssistantMessage && speakMessage(lastAssistantMessage)}
                disabled={!lastAssistantMessage}
                aria-label="Read latest assistant message aloud"
              >
                Listen
              </button>
            </div>
          )}
        </div>
      </div>

      <form onSubmit={handleFaqSubmit} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <label htmlFor="faq-quick-input" style={{ fontSize: "0.875rem", fontWeight: 600, color: "var(--forest)" }}>
          Common Customer Questions
        </label>
        <div style={{ display: "flex", gap: 8 }}>
          <input
            id="faq-quick-input"
            type="text"
            className="input"
            placeholder="Ask about fees, hours, or cancellation..."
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
            Ask
          </button>
        </div>
      </form>

      <div>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            gap: 8,
            marginBottom: showScenarios ? 8 : 0,
          }}
        >
          <button
            type="button"
            className="btn btn-subtle btn-sm"
            aria-expanded={showScenarios}
            onClick={() => setShowScenarios((v) => !v)}
          >
            {showScenarios ? "Hide scenarios" : "Scenario demonstrations"}
          </button>
          {demoResetEnabled && onResetDemo && (
            <button
              type="button"
              className="btn btn-subtle btn-sm"
              disabled={busy}
              onClick={onResetDemo}
              aria-label="Reset synthetic demo database"
            >
              Reset demo data
            </button>
          )}
        </div>

        {showScenarios && (
          <div className="presets-grid">
            {SCENARIO_PRESETS.map((preset) => (
              <button
                key={preset.id}
                type="button"
                className="btn btn-subtle preset-btn"
                title={preset.description}
                disabled={busy}
                onClick={() => onRunPreset(preset)}
              >
                {preset.label}
              </button>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
