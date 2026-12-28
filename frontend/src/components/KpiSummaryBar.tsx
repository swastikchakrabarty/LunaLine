import type { BookingOut, DayScheduleResponse, HumanHandoffOut, WaitingListOut } from "../types/api";

interface KpiSummaryBarProps {
  schedule: DayScheduleResponse | null;
  bookings: BookingOut[];
  waitingList: WaitingListOut[];
  handoffs: HumanHandoffOut[];
}

export function KpiSummaryBar({ schedule, bookings, waitingList, handoffs }: KpiSummaryBarProps) {
  const pendingCount = bookings.filter((b) => b.status === "pending").length;
  const confirmedCount = bookings.filter((b) => b.status === "confirmed").length;
  const cancelledCount = bookings.filter((b) => b.status === "cancelled").length;
  const openHandoffs = handoffs.filter((h) => h.status === "open").length;
  const activeWaitlist = waitingList.filter((w) => w.status === "waiting").length;
  const assignedWaitlist = waitingList.filter((w) => w.status === "booked").length;

  return (
    <section className="kpi-grid" aria-label="Schedule and queue summary">
      <article className="kpi-card">
        <div className="kpi-label">Tomorrow Visits ({schedule?.target_date ?? "2026-12-29"})</div>
        <div className="kpi-value">{schedule?.total_active_visits ?? bookings.filter((b) => b.status !== "cancelled").length} Active</div>
        <div className="kpi-sub">
          <span className="pill pill-warn">Pending: {pendingCount}</span>
          <span className="pill pill-ok">Confirmed: {confirmedCount}</span>
          <span className="pill">Cancelled: {cancelledCount}</span>
        </div>
      </article>

      <article className="kpi-card">
        <div className="kpi-label">Technicians Active</div>
        <div className="kpi-value">{schedule?.technicians.length ?? 0} Field Techs</div>
        <div className="kpi-sub">
          <span>Authoritative PostgreSQL IST schedule</span>
        </div>
      </article>

      <article className="kpi-card">
        <div className="kpi-label">Waiting List</div>
        <div className="kpi-value">{waitingList.length} Customers</div>
        <div className="kpi-sub">
          <span className="pill pill-sky">Waiting: {activeWaitlist}</span>
          <span className="pill pill-accent">Assigned (Pending): {assignedWaitlist}</span>
        </div>
      </article>

      <article className="kpi-card">
        <div className="kpi-label">Human Escalation Queue</div>
        <div className="kpi-value">{openHandoffs} Open</div>
        <div className="kpi-sub">
          <span className={`pill ${openHandoffs > 0 ? "pill-danger" : "pill-ok"}`}>
            {openHandoffs > 0 ? "Action Required" : "Queue Clear"}
          </span>
          <span>Total logged: {handoffs.length}</span>
        </div>
      </article>
    </section>
  );
}

