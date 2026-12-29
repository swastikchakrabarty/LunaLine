import { CalendarClock, Clock, ListChecks, MoveRight, XCircle } from "lucide-react";
import { useState } from "react";
import type {
  AlternativeSlotOut,
  DayScheduleResponse,
  WaitlistAssignResponse,
  WaitingListOut,
} from "../types/api";

interface ScheduleAndWaitlistProps {
  schedule: DayScheduleResponse | null;
  waitingList: WaitingListOut[];
  lastWaitlistAssign: WaitlistAssignResponse | null;
  busy: boolean;
  onCancelBooking: (bookingId: number) => void;
  onRescheduleBooking: (bookingId: number, slot: AlternativeSlotOut) => void;
  onAssignWaitlist: () => void;
}

function classifyCategory(text: string | null | undefined): string | null {
  if (!text) return null;
  const s = ` ${text.toLowerCase()} `;
  if (/(washing machine|washer|dryer|spin cycle)/.test(s)) return "laundry";
  if (/(refrigerator|fridge|freezer|cooling|compressor|air conditioner|\bac\b)/.test(s)) return "cooling";
  if (/(microwave|dishwasher|induction|cooktop|oven|kitchen)/.test(s)) return "kitchen";
  return null;
}

export function ScheduleAndWaitlist({
  schedule,
  waitingList,
  lastWaitlistAssign,
  busy,
  onCancelBooking,
  onRescheduleBooking,
  onAssignWaitlist,
}: ScheduleAndWaitlistProps) {
  const [rescheduleTargetId, setRescheduleTargetId] = useState<number | null>(null);
  const allOpenSlots: AlternativeSlotOut[] =
    schedule?.technicians.flatMap((t) => t.open_slots.slice(0, 3)) ?? [];

  return (
    <section className="panel" aria-label="Tomorrow IST Schedule and Waiting List">
      <div className="panel-header">
        <h2 className="panel-title">
          <CalendarClock size={16} aria-hidden="true" />
          <span>Tomorrow Schedule ({schedule?.business_timezone ?? "Asia/Kolkata"})</span>
        </h2>
        <span className="pill pill-sky">
          <Clock size={12} aria-hidden="true" />
          <span>IST (+05:30)</span>
        </span>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        {schedule?.technicians.map((group) => (
          <div key={group.technician.id} className="tech-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <div>
                <strong style={{ fontSize: "0.84rem" }}>
                  {group.technician.code} &middot; {group.technician.name}
                </strong>
                <div style={{ fontSize: "0.72rem", color: "var(--text-secondary)" }}>
                  {group.technician.specialty}
                </div>
              </div>
              <span className="pill">{group.active_visits.length} Active</span>
            </div>

            {group.active_visits.map((visit) => (
              <div key={visit.id} className="slot-row">
                <div style={{ minWidth: 0 }}>
                  <div className="mono" style={{ fontSize: "0.74rem", fontWeight: 700 }}>
                    {visit.start_time_ist.slice(11, 16)}–{visit.end_time_ist.slice(11, 16)} IST &middot;{" "}
                    {visit.booking_ref}
                  </div>
                  <div style={{ fontSize: "0.75rem", color: "var(--text-secondary)" }}>
                    {visit.customer_name} &middot; Original service: {visit.service_type}
                  </div>
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 5 }}>
                  <span
                    className={`pill ${
                      visit.status === "confirmed" ? "pill-ok" : "pill-warn"
                    }`}
                  >
                    {visit.status}
                  </span>
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={busy}
                    onClick={() =>
                      setRescheduleTargetId((cur) => (cur === visit.id ? null : visit.id))
                    }
                    title={`Move ${visit.booking_ref} to an open slot`}
                  >
                    <MoveRight size={12} aria-hidden="true" />
                    <span>Move</span>
                  </button>
                  <button
                    type="button"
                    className="btn btn-danger btn-sm"
                    disabled={busy}
                    onClick={() => onCancelBooking(visit.id)}
                    aria-label={`Cancel ${visit.booking_ref}`}
                  >
                    <XCircle size={12} aria-hidden="true" />
                    <span>Cancel</span>
                  </button>
                </div>
              </div>
            ))}

            {group.cancelled_visits.map((visit) => (
              <div key={visit.id} className="slot-row" style={{ opacity: 0.72 }}>
                <span className="mono" style={{ fontSize: "0.73rem" }}>
                  {visit.start_time_ist.slice(11, 16)}–{visit.end_time_ist.slice(11, 16)} IST &middot;{" "}
                  {visit.booking_ref} ({visit.customer_name} · {visit.service_type})
                </span>
                <span className="pill">cancelled (history only · freed)</span>
              </div>
            ))}

            {rescheduleTargetId !== null &&
              group.active_visits.some((v) => v.id === rescheduleTargetId) && (() => {
                const targetVisit = group.active_visits.find((v) => v.id === rescheduleTargetId)!;
                const visitCat = classifyCategory(targetVisit.service_type);
                const techById = new Map(schedule.technicians.map((t) => [t.technician.id, t.technician]));
                return (
                <div
                  style={{
                    padding: 8,
                    borderRadius: 8,
                    border: "1px dashed var(--accent-indigo)",
                    display: "flex",
                    flexDirection: "column",
                    gap: 6,
                  }}
                >
                  <div style={{ fontSize: "0.74rem", color: "var(--accent-violet)" }}>
                    Select a genuinely available IST slot for {targetVisit.booking_ref} ({targetVisit.service_type}):
                  </div>
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
                    {allOpenSlots.slice(0, 8).map((slot) => {
                      const slotTech = techById.get(slot.technician_id);
                      const techCat = classifyCategory(slotTech?.specialty);
                      const crossSpecialty = Boolean(visitCat && techCat && visitCat !== techCat);
                      return (
                        <button
                          key={`${slot.technician_id}-${slot.start_time}`}
                          type="button"
                          className="btn btn-sm"
                          disabled={busy}
                          title={crossSpecialty ? `Specialty mismatch review: ${targetVisit.service_type} vs ${slotTech?.specialty}` : "Specialty compatible"}
                          onClick={() => {
                            onRescheduleBooking(rescheduleTargetId, slot);
                            setRescheduleTargetId(null);
                          }}
                        >
                          {slot.technician_code} {slot.start_time_ist.slice(11, 16)} IST
                          {crossSpecialty ? " (Cross-specialty)" : ""}
                        </button>
                      );
                    })}
                  </div>
                </div>
                );
              })()}

            <div style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>
              Open IST slots:{" "}
              {group.open_slots.length > 0
                ? group.open_slots
                    .slice(0, 4)
                    .map((s) => s.start_time_ist.slice(11, 16))
                    .join(", ") + (group.open_slots.length > 4 ? "..." : "")
                : "Fully booked"}
            </div>
          </div>
        ))}
      </div>

      <div className="panel-header" style={{ paddingTop: 6 }}>
        <h3 className="panel-title" style={{ fontSize: "0.88rem" }}>
          <ListChecks size={15} aria-hidden="true" />
          <span>Waiting List &amp; Backfill</span>
        </h3>
        <button
          type="button"
          className="btn btn-primary btn-sm"
          disabled={busy}
          onClick={onAssignWaitlist}
        >
          Fill Freed Slots (FIFO/Priority)
        </button>
      </div>

      {lastWaitlistAssign && lastWaitlistAssign.new_bookings.length > 0 && (
        <div className="pill pill-accent" role="status">
          Assigned {lastWaitlistAssign.new_bookings.map((b) => `${b.booking_ref} (${b.customer_name})`).join(", ")} as
          pending confirmation (no implied consent).
        </div>
      )}

      {lastWaitlistAssign &&
        lastWaitlistAssign.new_bookings.length === 0 &&
        lastWaitlistAssign.skipped_reasons.length > 0 && (
          <div style={{ fontSize: "0.75rem", color: "var(--text-secondary)" }}>
            Waitlist note: {lastWaitlistAssign.skipped_reasons[0]}
          </div>
        )}

      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        {waitingList.map((w) => (
          <div key={w.id} className="waitlist-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <strong style={{ fontSize: "0.8rem" }}>
                P{w.priority} &middot; {w.customer_name}
              </strong>
              <span className={`pill ${w.status === "booked" ? "pill-accent" : "pill-sky"}`}>
                {w.status === "booked" ? "Assigned (Pending Confirm)" : w.status}
              </span>
            </div>
            <div style={{ fontSize: "0.74rem", color: "var(--text-secondary)" }}>
              {w.preferred_service}
              {w.preferred_technician_id ? ` · Tech #${w.preferred_technician_id}` : " · Any Tech"}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

