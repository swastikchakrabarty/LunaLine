import type {
  BookingOut,
  CallStateSnapshotResponse,
  FaqQueryResponse,
  RescheduleResultResponse,
} from "../types/api";
import {
  formatCallerTurnText,
  formatHandoffReasonTitle,
  formatIstDayTime,
  formatIstTime,
  formatIstWindow,
  formatLanguageName,
  formatOutcomeSummary,
  hasIssueServiceMismatch,
} from "../utils/presentation";

interface TranscriptInspectorProps {
  snapshot: CallStateSnapshotResponse | null;
  bookings?: BookingOut[];
  faqResult: FaqQueryResponse | null;
  rescheduleResult: RescheduleResultResponse | null;
  onCloseWorkspace?: () => void;
}

export function TranscriptInspector({
  snapshot,
  bookings = [],
  faqResult,
  rescheduleResult,
  onCloseWorkspace,
}: TranscriptInspectorProps) {
  const cr = snapshot?.call_response;
  const turns = snapshot?.turns ?? [];
  const linkedBooking = cr ? bookings.find((b) => b.id === cr.booking_id) : undefined;
  const hasServiceMismatch = hasIssueServiceMismatch(cr, linkedBooking);

  return (
    <section className="ops-section" aria-label="Call conversation">
      <div className="section-toolbar">
        <div>
          <h2 className="section-title">Call conversation</h2>
          <div className="section-subtitle">
            {linkedBooking
              ? `${linkedBooking.customer_name} · Original service: ${linkedBooking.service_type} (${formatIstWindow(linkedBooking.start_time, linkedBooking.end_time)})`
              : "Live bilingual turns, extracted appointment details, and policy answers"}
          </div>
        </div>
        {onCloseWorkspace && (
          <button type="button" className="btn btn-subtle btn-sm" onClick={onCloseWorkspace}>
            Hide call panel
          </button>
        )}
      </div>

      {cr && (
        <div
          className={`callout-bar ${cr.requires_human_handoff ? "callout-bar-urgent" : ""}`}
          role="status"
        >
          <strong>{formatOutcomeSummary(cr.outcome)}</strong>
          {cr.requires_human_handoff && cr.handoff_reason && (
            <span>Next step: {formatHandoffReasonTitle(cr.handoff_reason)}</span>
          )}
        </div>
      )}

      <div className="conversation-stream" aria-live="polite" aria-label="Call turns">
        {turns.length === 0 ? (
          <div
            style={{
              fontSize: "0.96rem",
              color: "var(--forest-ink-subtle)",
              padding: "36px 12px",
              textAlign: "center",
            }}
          >
            Select an appointment to start a call.
          </div>
        ) : (
          turns.map((turn) => (
            <div key={turn.turn_index} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {turn.turn_index > 0 && (
                <div className="turn-entry caller">
                  <div className="turn-speaker">
                    <span>Caller</span>
                    <span>{formatIstDayTime(turn.created_at)}</span>
                  </div>
                  <div className="turn-text">{formatCallerTurnText(turn)}</div>
                </div>
              )}
              {turn.response_text && (
                <div className="turn-entry assistant">
                  <div className="turn-speaker">
                    <span>Luna Line Assistant</span>
                    <span>{formatIstDayTime(turn.created_at)}</span>
                  </div>
                  <div className="turn-text">{turn.response_text}</div>
                </div>
              )}
            </div>
          ))
        )}
      </div>

      {rescheduleResult && (
        <div className="callout-bar" role="region" aria-label="Schedule change summary">
          <strong>
            {rescheduleResult.moved
              ? `Appointment moved for ${rescheduleResult.booking.customer_name}`
              : `Original time kept for ${rescheduleResult.booking.customer_name}`}
          </strong>
          <span>{rescheduleResult.decision.reason}</span>
          {rescheduleResult.alternative_slots.length > 0 && (
            <span>
              Available openings:{" "}
              {rescheduleResult.alternative_slots
                .slice(0, 3)
                .map((s) => `${s.technician_name} at ${formatIstTime(s.start_time)} IST`)
                .join(", ")}
            </span>
          )}
        </div>
      )}

      {faqResult && (
        <div
          className={`callout-bar ${faqResult.abstained ? "callout-bar-urgent" : ""}`}
          role="region"
          aria-label="Customer question answer"
        >
          <strong>
            {faqResult.answered
              ? "Answer from service policy"
              : "Needs coordinator follow-up"}
          </strong>
          <span>{faqResult.answer}</span>
          {faqResult.citations.length > 0 && (
            <span style={{ fontSize: "0.84rem", color: "var(--forest-ink-subtle)" }}>
              Source: {faqResult.citations.map((c) => c.title).join(", ")}
            </span>
          )}
        </div>
      )}

      {cr?.outcome === "reschedule_details_collected" && (
        <div className="callout-bar" role="note" aria-label="Pending reschedule notice">
          <strong>New time selection pending</strong>
          <span>
            Original appointment{" "}
            {linkedBooking
              ? `(${formatIstWindow(linkedBooking.start_time, linkedBooking.end_time)}) `
              : ""}
            stays reserved until you choose an open slot from Actions on the appointment list or Schedule tab.
          </span>
        </div>
      )}

      {hasServiceMismatch && linkedBooking && cr?.appliance_issue && (
        <div className="callout-bar callout-bar-urgent" role="alert" aria-label="Service versus reported issue notice">
          <strong>Reported issue differs from original booked service</strong>
          <span>
            Original service: <strong>{linkedBooking.service_type}</strong> · Reported issue:{" "}
            <strong>{cr.appliance_issue}</strong>. Both the original appointment and technician remain unchanged for human review.
          </span>
        </div>
      )}

      {cr && (
        <div className="details-summary-grid" aria-label="Collected appointment details">
          <div>
            <div className="detail-item-label">Original service</div>
            <div className="detail-item-value">
              {linkedBooking?.service_type ?? "Not linked"}
            </div>
          </div>
          <div>
            <div className="detail-item-label">Reported issue</div>
            <div className="detail-item-value">
              {cr.appliance_issue ?? "Not yet provided"}
            </div>
          </div>
          <div>
            <div className="detail-item-label">Address landmark</div>
            <div className="detail-item-value">
              {cr.address_landmark ?? "Not yet provided"}
            </div>
          </div>
          <div>
            <div className="detail-item-label">Preferred window</div>
            <div className="detail-item-value">
              {cr.preferred_window_start
                ? formatIstWindow(cr.preferred_window_start, cr.preferred_window_end)
                : cr.is_time_uncertain
                  ? `Uncertain (${cr.preferred_slot_text ?? "needs clarification"})`
                  : cr.preferred_slot_text ?? "Not yet specified"}
            </div>
          </div>
          <div>
            <div className="detail-item-label">Language</div>
            <div className="detail-item-value">{formatLanguageName(cr.language)}</div>
          </div>
          <div>
            <div className="detail-item-label">Urgency</div>
            <div className="detail-item-value">
              {cr.urgency === "urgent" ? "Urgent attention requested" : "Standard"}
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
