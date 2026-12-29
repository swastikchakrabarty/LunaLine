import type {
  AlternativeSlotOut,
  CustomerOut,
  DayScheduleResponse,
  WaitlistAssignResponse,
} from "../types/api";
import { formatIstTime, pluralize } from "../utils/presentation";
import { AppointmentsList } from "./AppointmentsList";

interface ScheduleTableProps {
  schedule: DayScheduleResponse | null;
  customers: CustomerOut[];
  loading: boolean;
  loadFailed: boolean;
  busy: boolean;
  lastWaitlistAssign: WaitlistAssignResponse | null;
  reportedIssuesByBookingId?: Record<number, { issue: string; mismatch: boolean }>;
  onCancelBooking: (bookingId: number) => void;
  onRescheduleBooking: (bookingId: number, slot: AlternativeSlotOut) => void;
  onOpenCallForBooking: (bookingId: number) => void;
  onAssignWaitlist: () => void;
  onRefresh: () => void;
}

export function ScheduleTable({
  schedule,
  customers,
  loading,
  loadFailed,
  busy,
  lastWaitlistAssign,
  reportedIssuesByBookingId = {},
  onCancelBooking,
  onRescheduleBooking,
  onOpenCallForBooking,
  onAssignWaitlist,
  onRefresh,
}: ScheduleTableProps) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <section className="ops-section" aria-label="Technician capacity and waiting list assignment">
        <div className="section-toolbar">
          <div>
            <h2 className="section-title">Technician Capacity ({schedule?.business_timezone ?? "Asia/Kolkata"})</h2>
            <div className="section-subtitle">
              Open time windows available for rescheduling or waiting-list assignment.
            </div>
          </div>
          <button
            type="button"
            className="btn btn-gold"
            disabled={busy || !schedule}
            onClick={onAssignWaitlist}
          >
            Fill freed slots
          </button>
        </div>

        {lastWaitlistAssign && lastWaitlistAssign.new_bookings.length > 0 && (
          <div className="callout-bar" role="status">
            <strong>
              Assigned {lastWaitlistAssign.new_bookings.map((b) => b.customer_name).join(", ")} to open schedule slots.
            </strong>
            <span>
              Newly assigned customers stay awaiting confirmation with no implied consent.
            </span>
          </div>
        )}

        {lastWaitlistAssign &&
          lastWaitlistAssign.new_bookings.length === 0 &&
          lastWaitlistAssign.skipped_reasons.length > 0 && (
            <div className="callout-bar" role="status">
              <span>{lastWaitlistAssign.skipped_reasons[0]}</span>
            </div>
          )}

        {schedule && schedule.technicians.length > 0 && (
          <div className="appointments-card-grid">
            {schedule.technicians.map((group) => (
              <div key={group.technician.id} className="appointment-grid-item">
                <div>
                  <strong style={{ fontSize: "1rem" }}>{group.technician.name}</strong>
                  <div style={{ fontSize: "0.86rem", color: "var(--forest-ink-subtle)" }}>
                    {group.technician.specialty}
                  </div>
                </div>
                <div style={{ fontSize: "0.9rem", fontWeight: 600 }}>
                  {pluralize(group.active_visits.length, "active appointment")}
                </div>
                <div style={{ fontSize: "0.84rem", color: "var(--forest-ink-muted)" }}>
                  Open IST openings:{" "}
                  {group.open_slots.length > 0
                    ? group.open_slots
                        .slice(0, 4)
                        .map((s) => formatIstTime(s.start_time))
                        .join(", ")
                    : "Fully booked"}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <AppointmentsList
        schedule={schedule}
        customers={customers}
        loading={loading}
        loadFailed={loadFailed}
        busy={busy}
        reportedIssuesByBookingId={reportedIssuesByBookingId}
        onOpenCallForBooking={onOpenCallForBooking}
        onCancelBooking={onCancelBooking}
        onRescheduleBooking={onRescheduleBooking}
        onRefresh={onRefresh}
      />
    </div>
  );
}
