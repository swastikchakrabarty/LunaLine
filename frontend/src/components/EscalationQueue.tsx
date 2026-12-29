import { AlertTriangle, CheckCircle2, ShieldCheck } from "lucide-react";
import { useState } from "react";
import type { AlternativeSlotOut, DayScheduleResponse, HumanHandoffOut } from "../types/api";

interface EscalationQueueProps {
  handoffs: HumanHandoffOut[];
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

export function EscalationQueue({
  handoffs,
  schedule,
  busy,
  onResolveHandoff,
}: EscalationQueueProps) {
  const [selectedSlotByHandoff, setSelectedSlotByHandoff] = useState<Record<number, string>>({});

  const openSlots: AlternativeSlotOut[] =
    schedule?.technicians.flatMap((t) => t.open_slots.slice(0, 3)) ?? [];

  const openItems = handoffs.filter((h) => h.status === "open");
  const resolvedItems = handoffs.filter((h) => h.status !== "open").slice(0, 4);

  return (
    <section className="panel" aria-label="Human Escalation Queue">
      <div className="panel-header">
        <h2 className="panel-title">
          <AlertTriangle size={16} aria-hidden="true" />
          <span>Human Escalation Queue</span>
        </h2>
        <span className={`pill ${openItems.length > 0 ? "pill-danger" : "pill-ok"}`}>
          {openItems.length} Open
        </span>
      </div>

      {openItems.length === 0 ? (
        <div style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>
          No open human handoffs right now. Escalated scenarios (burning smell, vague time, full slot, invalid retries, unknown repair price) appear here with full DB context.
        </div>
      ) : (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 320px), 1fr))", gap: 10 }}>
          {openItems.map((h) => {
            const slotKey = selectedSlotByHandoff[h.id] ?? "";
            const chosenSlot = openSlots.find(
              (s) => `${s.technician_id}|${s.start_time}` === slotKey,
            );
            return (
              <article key={h.id} className="handoff-card">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                  <strong className="mono" style={{ fontSize: "0.8rem" }}>
                    {h.handoff_ref}
                  </strong>
                  <span className="pill pill-danger mono">{h.reason_code}</span>
                </div>
                <div style={{ fontSize: "0.78rem", color: "var(--text-primary)" }}>
                  {h.reason_detail}
                </div>
                <pre className="code-block" style={{ fontSize: "0.7rem" }}>
                  {JSON.stringify(h.context_json, null, 2)}
                </pre>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                  {h.booking_id && (
                    <>
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        disabled={busy}
                        onClick={() =>
                          onResolveHandoff(h.id, {
                            action: "confirm_visit",
                            resolved_by: "ops-supervisor-1",
                            notes: "Confirmed verbally with customer",
                          })
                        }
                      >
                        Confirm Visit
                      </button>
                      <button
                        type="button"
                        className="btn btn-danger btn-sm"
                        disabled={busy}
                        onClick={() =>
                          onResolveHandoff(h.id, {
                            action: "cancel_visit",
                            resolved_by: "ops-supervisor-1",
                            notes: "Cancelled after operator callback",
                          })
                        }
                      >
                        Cancel Visit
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
                        resolved_by: "ops-supervisor-1",
                        notes: "Reviewed and resolved manually",
                      })
                    }
                  >
                    Follow-Up Done
                  </button>
                  {h.customer_id && (
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={busy}
                      onClick={() =>
                        onResolveHandoff(h.id, {
                          action: "opt_out",
                          resolved_by: "ops-supervisor-1",
                          notes: "Operator marked do_not_call",
                        })
                      }
                    >
                      Mark Opt-Out
                    </button>
                  )}
                </div>
                {h.booking_id && openSlots.length > 0 && (
                  <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                    <select
                      className="select"
                      aria-label={`Select open IST slot to reschedule ${h.handoff_ref}`}
                      value={slotKey}
                      onChange={(e) =>
                        setSelectedSlotByHandoff((prev) => ({ ...prev, [h.id]: e.target.value }))
                      }
                    >
                      <option value="">Choose open IST slot to move visit...</option>
                      {openSlots.map((s) => (
                        <option
                          key={`${s.technician_id}|${s.start_time}`}
                          value={`${s.technician_id}|${s.start_time}`}
                        >
                          {s.technician_code} ({s.technician_name}) &middot; {s.start_time_ist.slice(11, 16)} IST
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={busy || !chosenSlot}
                      onClick={() =>
                        chosenSlot &&
                        onResolveHandoff(h.id, {
                          action: "reschedule_visit",
                          resolved_by: "ops-supervisor-1",
                          notes: "Moved to verified open IST slot",
                          new_technician_id: chosenSlot.technician_id,
                          new_start_time: chosenSlot.start_time,
                          new_end_time: chosenSlot.end_time,
                        })
                      }
                    >
                      Move
                    </button>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}

      {resolvedItems.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
          <div style={{ fontSize: "0.75rem", color: "var(--text-secondary)", display: "flex", gap: 5, alignItems: "center" }}>
            <ShieldCheck size={13} aria-hidden="true" />
            <span>Recently Resolved Handoffs</span>
          </div>
          {resolvedItems.map((h) => (
            <div key={h.id} className="slot-row">
              <span>
                <CheckCircle2 size={12} style={{ verticalAlign: "middle", marginRight: 6 }} aria-hidden="true" />
                <strong className="mono">{h.handoff_ref}</strong> &middot; {h.reason_code} &rarr;{" "}
                <strong>{h.resolution_action}</strong> by {h.resolved_by}
              </span>
              <span className="pill pill-ok">resolved</span>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

