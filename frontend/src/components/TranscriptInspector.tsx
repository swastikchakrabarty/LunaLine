import { AlertCircle, BookOpenCheck, Check, RefreshCw, ShieldAlert, Terminal } from "lucide-react";
import type {
  BookingOut,
  CallStateSnapshotResponse,
  FaqQueryResponse,
  RescheduleResultResponse,
  SchedulingDecisionOut,
} from "../types/api";

function classifyIssueCategory(text: string | null | undefined): string | null {
  if (!text) return null;
  const s = ` ${text.toLowerCase()} `;
  if (/(washing machine|washer|dryer|spin cycle|वॉशिंग|वाशिंग)/.test(s)) return "laundry";
  if (/(refrigerator|fridge|freezer|cooling|compressor|air conditioner|\bac\b|फ्रिज)/.test(s)) return "cooling";
  if (/(microwave|dishwasher|induction|cooktop|oven|kitchen|माइक्रोवेव)/.test(s)) return "kitchen";
  return null;
}

interface TranscriptInspectorProps {
  snapshot: CallStateSnapshotResponse | null;
  bookings?: BookingOut[];
  faqResult: FaqQueryResponse | null;
  rescheduleResult: RescheduleResultResponse | null;
  decisions: SchedulingDecisionOut[];
  busy: boolean;
  onRetryMongoSync: (callId: string) => void;
}

function formatIst(iso: string | null | undefined): string {
  if (!iso) return "null";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return (
    new Intl.DateTimeFormat("en-IN", {
      timeZone: "Asia/Kolkata",
      month: "short",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: true,
    }).format(d) + " IST"
  );
}

export function TranscriptInspector({
  snapshot,
  bookings = [],
  faqResult,
  rescheduleResult,
  decisions,
  busy,
  onRetryMongoSync,
}: TranscriptInspectorProps) {
  const cr = snapshot?.call_response;
  const turns = snapshot?.turns ?? [];
  const linkedBooking = cr ? bookings.find((b) => b.id === cr.booking_id) : undefined;
  const originalServiceCat = classifyIssueCategory(linkedBooking?.service_type);
  const issueCat = classifyIssueCategory(cr?.appliance_issue);
  const hasServiceMismatch = Boolean(
    (cr?.handoff_reason === "service_classification_mismatch") ||
      (originalServiceCat && issueCat && originalServiceCat !== issueCat),
  );

  const inDetail =
    cr?.current_stage === "detail_collection" ||
    turns.some((t) => t.route === "detail_agent" || t.route === "clarify");
  const touchedRag =
    Boolean(cr?.faq_question) || cr?.outcome === "faq_handoff" || turns.some((t) => t.route === "faq_rag");
  const touchedDecision =
    Boolean(cr?.requires_human_handoff) ||
    ["confirmed_with_details", "cancelled", "opted_out", "changed_mind", "urgent_escalation", "faq_handoff", "human_handoff", "no_answer", "invalid_input_exhausted", "reschedule_details_collected"].includes(
      cr?.outcome ?? "",
    );

  const extractionView = cr
    ? {
        booking_status: snapshot.booking_status,
        booking_ref: linkedBooking?.booking_ref ?? null,
        original_service_type: linkedBooking?.service_type ?? null,
        call_id: cr.call_id,
        outcome: cr.outcome,
        intent: cr.intent,
        language: cr.language,
        urgency: cr.urgency,
        appliance_issue: cr.appliance_issue,
        service_classification_mismatch: hasServiceMismatch,
        address_landmark: cr.address_landmark,
        preferred_slot_text: cr.preferred_slot_text,
        preferred_window_ist: cr.preferred_window_start
          ? `${formatIst(cr.preferred_window_start)} → ${formatIst(cr.preferred_window_end)}`
          : null,
        preferred_window_utc: cr.preferred_window_start
          ? `${cr.preferred_window_start} -> ${cr.preferred_window_end}`
          : null,
        is_time_uncertain: cr.is_time_uncertain,
        missing_fields: cr.missing_fields,
        uncertain_fields: cr.uncertain_fields,
        opt_out_recorded: cr.opt_out_recorded,
        handoff_reason: cr.handoff_reason,
      }
    : null;

  const relatedDecisions = cr
    ? decisions.filter((d) => d.call_id === cr.call_id || d.booking_id === cr.booking_id).slice(0, 3)
    : decisions.slice(0, 3);

  return (
    <section className="panel" aria-label="Live Call Transcript and LangGraph Inspector">
      <div className="panel-header">
        <h2 className="panel-title">
          <Terminal size={16} aria-hidden="true" />
          <span>Transcript &amp; LangGraph Inspector</span>
        </h2>
        {cr && (
          <span
            className={`pill ${
              cr.requires_human_handoff
                ? "pill-danger"
                : snapshot.booking_status === "confirmed"
                  ? "pill-ok"
                  : snapshot.booking_status === "cancelled"
                    ? "pill"
                    : "pill-warn"
            }`}
          >
            Outcome: {cr.outcome}
          </span>
        )}
      </div>

      <div className="stage-stepper" role="list" aria-label="LangGraph execution stages">
        <span className={`pill ${cr ? "pill-ok" : "pill"}`} role="listitem">
          {cr && <Check size={12} aria-hidden="true" />} Calling Agent
        </span>
        <span className={`pill ${inDetail ? "pill-accent" : "pill"}`} role="listitem">
          {inDetail && <Check size={12} aria-hidden="true" />} Detail Agent
        </span>
        <span className={`pill ${touchedRag || faqResult ? "pill-sky" : "pill"}`} role="listitem">
          RAG FAQ
        </span>
        <span
          className={`pill ${
            cr?.requires_human_handoff ? "pill-danger" : touchedDecision ? "pill-ok" : "pill"
          }`}
          role="listitem"
        >
          Decision Agent
        </span>
      </div>

      {snapshot && (
        <div
          className={`slot-row ${
            snapshot.call_response.mongo_sync_status === "synced" ? "" : "pill-warn"
          }`}
          role="status"
        >
          <span>
            PG Saved &middot; Transcript Source:{" "}
            <strong className="mono">{snapshot.transcript_source}</strong> (Mongo:{" "}
            <strong className="mono">{snapshot.call_response.mongo_sync_status}</strong>)
          </span>
          {snapshot.call_response.mongo_sync_status !== "synced" && (
            <button
              type="button"
              className="btn btn-sm"
              disabled={busy}
              onClick={() => onRetryMongoSync(snapshot.call_response.call_id)}
            >
              <RefreshCw size={12} aria-hidden="true" />
              <span>Retry Mongo Sync</span>
            </button>
          )}
        </div>
      )}

      <div className="transcript-box" aria-live="polite" aria-label="Live call transcript">
        {turns.length === 0 ? (
          <div style={{ fontSize: "0.8rem", color: "var(--text-muted)", padding: 8 }}>
            Start a call or click one of the scenario presets to stream LangGraph agent turns and extraction state.
          </div>
        ) : (
          turns.map((turn) => (
            <div key={turn.turn_index} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              {turn.turn_index > 0 && (
                <div className="turn-bubble caller">
                  <div className="turn-meta">
                    <span>Caller ({turn.input_type})</span>
                    <span>{formatIst(turn.created_at)}</span>
                  </div>
                  <div>{turn.raw_input}</div>
                </div>
              )}
              {turn.response_text && (
                <div className="turn-bubble">
                  <div className="turn-meta">
                    <span>
                      AI / System (route: {turn.route})
                    </span>
                    <span>{formatIst(turn.created_at)}</span>
                  </div>
                  <div>{turn.response_text}</div>
                </div>
              )}
            </div>
          ))
        )}
      </div>

      {rescheduleResult && (
        <div className="handoff-card" role="region" aria-label="Reschedule conflict details">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <strong style={{ fontSize: "0.8rem" }}>
              Atomic Reschedule Check ({rescheduleResult.booking.booking_ref})
            </strong>
            <span className={`pill ${rescheduleResult.moved ? "pill-ok" : "pill-warn"}`}>
              {rescheduleResult.moved ? "Moved" : "Preserved Original"}
            </span>
          </div>
          <div style={{ fontSize: "0.77rem", color: "var(--text-secondary)" }}>
            <strong className="mono">{rescheduleResult.decision.rule_code}:</strong>{" "}
            {rescheduleResult.decision.reason}
          </div>
          {rescheduleResult.alternative_slots.length > 0 && (
            <div style={{ fontSize: "0.74rem", color: "var(--accent-sky)" }}>
              Available alternatives:{" "}
              {rescheduleResult.alternative_slots
                .slice(0, 3)
                .map((s) => `${s.technician_code} ${s.start_time_ist.slice(11, 16)} IST`)
                .join(" · ")}
            </div>
          )}
        </div>
      )}

      {faqResult && (
        <div className="handoff-card" role="region" aria-label="Grounded FAQ citation result">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <strong style={{ fontSize: "0.8rem", display: "flex", gap: 6, alignItems: "center" }}>
              {faqResult.abstained ? (
                <ShieldAlert size={14} aria-hidden="true" />
              ) : (
                <BookOpenCheck size={14} aria-hidden="true" />
              )}
              <span>Grounded FAQ Response (KB {faqResult.kb_version})</span>
            </strong>
            <span className={`pill ${faqResult.answered ? "pill-ok" : "pill-danger"}`}>
              {faqResult.answered ? "Cited Answer" : `Abstained (${faqResult.abstain_reason})`}
            </span>
          </div>
          <div style={{ fontSize: "0.8rem" }}>{faqResult.answer}</div>
          {faqResult.citations.length > 0 && (
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              {faqResult.citations.map((c) => (
                <span key={c.doc_id} className="pill pill-sky mono">
                  {c.doc_id} (score {c.score})
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {cr?.outcome === "reschedule_details_collected" && (
        <div className="handoff-card" role="note" aria-label="Pending reschedule slot selection">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <strong style={{ fontSize: "0.8rem" }}>
              Reschedule Pending Slot Selection
            </strong>
            <span className="pill pill-warn mono">RULE_RESCHEDULE_PENDING_DECISION</span>
          </div>
          <div style={{ fontSize: "0.78rem", color: "var(--text-secondary)" }}>
            Original visit {linkedBooking ? `${linkedBooking.booking_ref} (${linkedBooking.start_time_ist.slice(11, 16)}–${linkedBooking.end_time_ist.slice(11, 16)} IST)` : ""} is retained safely. Use <strong>Move</strong> in Tomorrow Schedule to assign an open IST slot deterministically.
          </div>
        </div>
      )}

      {hasServiceMismatch && linkedBooking && cr?.appliance_issue && (
        <div className="handoff-card" role="alert" aria-label="Service versus issue discrepancy">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <strong style={{ fontSize: "0.8rem", color: "var(--status-warn)" }}>
              Service vs. Caller Issue Discrepancy (Flagged for Review)
            </strong>
            <span className="pill pill-warn mono">service_classification_mismatch</span>
          </div>
          <div style={{ fontSize: "0.78rem", color: "var(--text-primary)" }}>
            Original scheduled service: <strong>{linkedBooking.service_type}</strong> &middot; Extracted issue:{" "}
            <strong>{cr.appliance_issue}</strong>. Original classification and slot are preserved without silent overwrite.
          </div>
        </div>
      )}

      <div>
        <div style={{ fontSize: "0.75rem", color: "var(--text-secondary)", marginBottom: 4 }}>
          Structured Extraction &amp; Authoritative State
        </div>
        <pre className="code-block">
          {extractionView
            ? JSON.stringify(extractionView, null, 2)
            : "{\n  \"status\": \"awaiting_active_call\"\n}"}
        </pre>
      </div>

      {relatedDecisions.length > 0 && (
        <div>
          <div style={{ fontSize: "0.75rem", color: "var(--text-secondary)", marginBottom: 4 }}>
            Latest Deterministic Decisions (PostgreSQL)
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
            {relatedDecisions.map((d) => (
              <div key={d.id} className="slot-row">
                <div>
                  <span className="mono" style={{ color: "var(--accent-violet)", fontWeight: 700 }}>
                    {d.rule_code}
                  </span>{" "}
                  <span style={{ color: "var(--text-secondary)" }}>{d.reason}</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {cr?.requires_human_handoff && (
        <div className="pill pill-danger" role="alert">
          <AlertCircle size={14} aria-hidden="true" />
          <span>Human Handoff Queued: {cr.handoff_reason}</span>
        </div>
      )}
    </section>
  );
}

