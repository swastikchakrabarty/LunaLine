import { useState } from "react";
import type { AlternativeSlotOut, BookingOut, DayScheduleResponse, HumanHandoffOut } from "../types/api";
import {
  formatHandoffReasonDetail,
  formatHandoffReasonTitle,
  formatIstTime,
  formatIstWindow,
  pluralize,
} from "../utils/presentation";

interface EscalationQueueProps {
  handoffs: HumanHandoffOut[];
  bookings: BookingOut[];
  schedule: DayScheduleResponse | null;
  busy: boolean;
  onResolveHandoff: (
    handoffId: number,
    payload: {
      action: "confirm_visit" | "cancel_visit" | "reschedule_visit" | "manual_follow_up" | "opt_out";
      resolved_by: string;
      notes?: string;
      new_technician_id?: number;
      new_start_time?: string;
      new_end_time?: string;
    },
  ) => void;
}

function formatResolutionAction(action: string | null): string {
  switch (action) {
    case "confirm_visit":
      return "Confirmed appointment";
    case "cancel_visit":
      return "Cancelled appointment";
    case "reschedule_visit":
      return "Moved to new slot";
    case "manual_follow_up":
      return "Completed manual follow-up";
    case "opt_out":
      return "Marked do not call";
    default:
      return "Resolved";
  }
}

export function EscalationQueue({
  handoffs,
  bookings,
  schedule,
  busy,
  onResolveHandoff,
}: EscalationQueueProps) {
  const [selectedSlotByHandoff, setSelectedSlotByHandoff] = useState<Record<number, string>>({});

  const openSlots: AlternativeSlotOut[] =
    schedule?.technicians.flatMap((t) => t.open_slots.slice(0, 4)) ?? [];
  const bookingsById = new Map(bookings.map((b) => [b.id, b]));

  const openItems = handoffs.filter((h) => h.status === "open");
  const resolvedItems = handoffs.filter((h) => h.status !== "open").slice(0, 6);

  return (
    <section className="ops-section" aria-label="Human Review">
      <div className="section-toolbar">
        <div>
          <h2 className="section-title">Human Review</h2>
          <div className="section-subtitle">
            {openItems.length === 0
              ? "No calls need human review right now."
              : `${pluralize(openItems.length, "call")} waiting for coordinator action.`}
          </div>
        </div>
      </div>

      {openItems.length === 0 ? (
        <p style={{ margin: 0, color: "var(--forest-ink-subtle)" }}>
          Calls requiring coordinator attention—such as safety alerts, unclear appointment times, busy-slot conflicts, or service category mismatches—will appear here automatically.
        </p>
      ) : (
        <div>
          {openItems.map((h) => {
            const slotKey = selectedSlotByHandoff[h.id] ?? "";
            const chosenSlot = openSlots.find(
              (s) => `${s.technician_id}|${s.start_time}` === slotKey,
            );
            const linkedBooking = h.booking_id ? bookingsById.get(h.booking_id) : undefined;
            const reportedIssue =
              h.reason_code !== "caller_changed_mind_unavailable" &&
              typeof h.context_json.appliance_issue === "string" &&
              !/^(actually|yes|no)$/i.test(h.context_json.appliance_issue.trim())
                ? h.context_json.appliance_issue
                : null;
            const slotText =
              typeof h.context_json.preferred_slot_text === "string"
                ? h.context_json.preferred_slot_text
                : null;

            return (
              <article key={h.id} className="review-item">
                <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: 8 }}>
                  <div>
                    <strong
                      className={h.reason_code === "urgent_appliance_hazard" ? "status-urgent" : undefined}
                      style={{ fontSize: "1.02rem" }}
                    >
                      {formatHandoffReasonTitle(h.reason_code)}
                    </strong>
                    {linkedBooking && (
                      <div style={{ fontSize: "0.9rem", color: "var(--forest-ink-muted)", marginTop: 2 }}>
                        {linkedBooking.customer_name} · Original service:{" "}
                        <strong>{linkedBooking.service_type}</strong> ·{" "}
                        {formatIstWindow(linkedBooking.start_time, linkedBooking.end_time)}
                      </div>
                    )}
                  </div>
                  <span style={{ fontSize: "0.84rem", color: "var(--forest-ink-subtle)" }}>
                    Reference {h.handoff_ref}
                  </span>
                </div>

                <div style={{ fontSize: "0.94rem", color: "var(--forest)" }}>
                  {formatHandoffReasonDetail(h.reason_code, h.reason_detail)}
                </div>

                {(reportedIssue || slotText) && (
                  <div style={{ fontSize: "0.875rem", color: "var(--forest-ink-muted)" }}>
                    {reportedIssue && (
                      <span>
                        Reported issue: <strong>{reportedIssue}</strong>.{" "}
                      </span>
                    )}
                    {slotText && <span>Customer mentioned: &ldquo;{slotText}&rdquo;.</span>}
                  </div>
                )}

                <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                  {h.booking_id && (
                    <>
                      <button
                        type="button"
                        className="btn btn-gold btn-sm"
                        disabled={busy}
                        onClick={() =>
                          onResolveHandoff(h.id, {
                            action: "confirm_visit",
                            resolved_by: "coordinator-desk",
                            notes: "Confirmed directly with customer",
                          })
                        }
                      >
                        Confirm visit
                      </button>
                      <button
                        type="button"
                        className="btn btn-danger-soft btn-sm"
                        disabled={busy}
                        onClick={() =>
                          onResolveHandoff(h.id, {
                            action: "cancel_visit",
                            resolved_by: "coordinator-desk",
                            notes: "Cancelled after coordinator follow-up",
                          })
                        }
                      >
                        Cancel visit
                      </button>
                    </>
                  )}
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={busy}
                    onClick={() =>
                      onResolveHandoff(h.id, {
                        action: "manual_follow_up",
                        resolved_by: "coordinator-desk",
                        notes: "Reviewed and completed manually",
                      })
                    }
                  >
                    Follow-up done
                  </button>
                  {h.customer_id && (
                    <button
                      type="button"
                      className="btn btn-sm btn-subtle"
                      disabled={busy}
                      onClick={() =>
                        onResolveHandoff(h.id, {
                          action: "opt_out",
                          resolved_by: "coordinator-desk",
                          notes: "Customer requested no future automated calls",
                        })
                      }
                    >
                      Mark do not call
                    </button>
                  )}
                </div>

                {h.booking_id && openSlots.length > 0 && (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center", maxWidth: 560 }}>
                    <select
                      className="select"
                      style={{ flex: "1 1 280px" }}
                      aria-label={`Choose open slot for ${h.handoff_ref}`}
                      value={slotKey}
                      onChange={(e) =>
                        setSelectedSlotByHandoff((prev) => ({ ...prev, [h.id]: e.target.value }))
                      }
                    >
                      <option value="">Choose an open technician time slot...</option>
                      {openSlots.map((s) => (
                        <option
                          key={`${s.technician_id}|${s.start_time}`}
                          value={`${s.technician_id}|${s.start_time}`}
                        >
                          {s.technician_name} · {formatIstTime(s.start_time)} IST
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      className="btn btn-sm btn-forest"
                      disabled={busy || !chosenSlot}
                      onClick={() =>
                        chosenSlot &&
                        onResolveHandoff(h.id, {
                          action: "reschedule_visit",
                          resolved_by: "coordinator-desk",
                          notes: "Moved to verified open slot",
                          new_technician_id: chosenSlot.technician_id,
                          new_start_time: chosenSlot.start_time,
                          new_end_time: chosenSlot.end_time,
                        })
                      }
                    >
                      Move to slot
                    </button>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}

      {resolvedItems.length > 0 && (
        <div style={{ borderTop: "1px solid var(--forest-divider)", paddingTop: 14 }}>
          <h3 style={{ margin: "0 0 8px", fontSize: "0.96rem", color: "var(--forest)" }}>
            Completed Human Reviews
          </h3>
          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            {resolvedItems.map((h) => {
              const linkedBooking = h.booking_id ? bookingsById.get(h.booking_id) : undefined;
              return (
                <div key={h.id} style={{ fontSize: "0.9rem", color: "var(--forest-ink-muted)" }}>
                  <strong style={{ color: "var(--forest)" }}>
                    {linkedBooking?.customer_name ?? h.handoff_ref}
                  </strong>{" "}
                  · {formatHandoffReasonTitle(h.reason_code)} —{" "}
                  <span>{formatResolutionAction(h.resolution_action)}</span>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </section>
  );
}
