import { useEffect, useState } from "react";
import type { AlternativeSlotOut, BookingOut, CustomerOut, DayScheduleResponse } from "../types/api";
import { classifyIssueCategory, formatBookingStatus, formatIstTime, formatIstWindow } from "../utils/presentation";

interface AppointmentsListProps {
  schedule: DayScheduleResponse | null;
  customers: CustomerOut[];
  loading: boolean;
  loadFailed: boolean;
  busy: boolean;
  reportedIssuesByBookingId?: Record<number, { issue: string; mismatch: boolean }>;
  onOpenCallForBooking: (bookingId: number) => void;
  onCancelBooking: (bookingId: number) => void;
  onRescheduleBooking: (bookingId: number, slot: AlternativeSlotOut) => void;
  onRefresh: () => void;
}

interface AppointmentRow {
  visit: BookingOut;
  technicianName: string;
  technicianSpecialty: string;
}

export function AppointmentsList({
  schedule,
  customers,
  loading,
  loadFailed,
  busy,
  reportedIssuesByBookingId = {},
  onOpenCallForBooking,
  onCancelBooking,
  onRescheduleBooking,
  onRefresh,
}: AppointmentsListProps) {
  const [filterMode, setFilterMode] = useState<"all" | "pending" | "confirmed" | "cancelled">("all");
  const [viewMode, setViewMode] = useState<"table" | "grid">("table");
  const [openMenuId, setOpenMenuId] = useState<number | null>(null);
  const [rescheduleTargetId, setRescheduleTargetId] = useState<number | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpenMenuId(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const custById = new Map(customers.map((c) => [c.id, c]));
  const rows: AppointmentRow[] =
    schedule?.technicians.flatMap((g) =>
      [...g.active_visits, ...g.cancelled_visits].map((visit) => ({
        visit,
        technicianName: g.technician.name,
        technicianSpecialty: g.technician.specialty,
      })),
    ) ?? [];
  rows.sort((a, b) => a.visit.start_time.localeCompare(b.visit.start_time));

  const visibleRows = rows.filter((r) => {
    if (filterMode === "all") return true;
    return r.visit.status === filterMode;
  });

  const allOpenSlots: AlternativeSlotOut[] =
    schedule?.technicians.flatMap((t) => t.open_slots.slice(0, 4)) ?? [];
  const techById = new Map(
    schedule?.technicians.map((g) => [g.technician.id, g.technician]) ?? [],
  );

  const renderActionsMenu = (visit: BookingOut, isCancelled: boolean, optedOut: boolean) => {
    if (isCancelled) {
      return <span style={{ color: "var(--forest-ink-subtle)", fontSize: "0.86rem" }}>Cancelled</span>;
    }
    const menuOpen = openMenuId === visit.id;
    return (
      <div className="actions-menu-anchor">
        <button
          type="button"
          className="btn btn-sm"
          aria-haspopup="menu"
          aria-expanded={menuOpen}
          aria-label={`Actions for ${visit.customer_name}`}
          disabled={busy}
          onClick={() => setOpenMenuId((cur) => (cur === visit.id ? null : visit.id))}
        >
          Actions
        </button>

        {menuOpen && (
          <div className="actions-menu-popover" role="menu" aria-label={`Appointment options for ${visit.customer_name}`}>
            <button
              type="button"
              role="menuitem"
              className="btn btn-sm btn-subtle"
              style={{ justifyContent: "flex-start" }}
              disabled={optedOut}
              onClick={() => {
                setOpenMenuId(null);
                onOpenCallForBooking(visit.id);
              }}
            >
              {optedOut ? "Opted out of calls" : "Start call simulation"}
            </button>
            <button
              type="button"
              role="menuitem"
              className="btn btn-sm btn-subtle"
              style={{ justifyContent: "flex-start" }}
              onClick={() => {
                setOpenMenuId(null);
                setRescheduleTargetId((cur) => (cur === visit.id ? null : visit.id));
              }}
            >
              Move time slot
            </button>
            <button
              type="button"
              role="menuitem"
              className="btn btn-sm btn-danger-soft"
              style={{ justifyContent: "flex-start" }}
              onClick={() => {
                setOpenMenuId(null);
                onCancelBooking(visit.id);
              }}
            >
              Cancel appointment
            </button>
          </div>
        )}
      </div>
    );
  };

  const renderSlotPicker = (visit: BookingOut) => {
    if (rescheduleTargetId !== visit.id || visit.status === "cancelled") return null;
    const visitCat = classifyIssueCategory(visit.service_type);
    return (
      <div className="slot-picker-drawer" role="region" aria-label={`Available slots for ${visit.customer_name}`}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
          <strong style={{ fontSize: "0.875rem" }}>
            Select an open slot for {visit.customer_name}
          </strong>
          <button
            type="button"
            className="btn btn-sm btn-subtle"
            onClick={() => setRescheduleTargetId(null)}
          >
            Close
          </button>
        </div>
        <div className="slot-buttons-row">
          {allOpenSlots.slice(0, 8).map((slot) => {
            const slotTech = techById.get(slot.technician_id);
            const techCat = classifyIssueCategory(slotTech?.specialty);
            const crossSpecialty = Boolean(visitCat && techCat && visitCat !== techCat);
            return (
              <button
                key={`${slot.technician_id}-${slot.start_time}`}
                type="button"
                className="btn btn-sm"
                disabled={busy}
                onClick={() => {
                  onRescheduleBooking(visit.id, slot);
                  setRescheduleTargetId(null);
                }}
              >
                {slot.technician_name} · {formatIstTime(slot.start_time)} IST
                {crossSpecialty ? " (Specialty review)" : ""}
              </button>
            );
          })}
        </div>
      </div>
    );
  };

  return (
    <section className="ops-section" aria-label="Appointments directory">
      <div className="section-toolbar">
        <div>
          <h2 className="section-title">
            Tomorrow&apos;s Appointments ({schedule?.target_date ?? "2026-12-29"})
          </h2>
          <div className="section-subtitle">
            All times displayed in India Standard Time ({schedule?.business_timezone ?? "Asia/Kolkata"}).
          </div>
        </div>

        <div className="toolbar-controls">
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }} role="group" aria-label="Filter appointments by status">
            {(
              [
                { id: "all", label: `All (${rows.length})` },
                { id: "pending", label: "Pending" },
                { id: "confirmed", label: "Confirmed" },
                { id: "cancelled", label: "Cancelled" },
              ] as const
            ).map((f) => (
              <button
                key={f.id}
                type="button"
                className={`btn btn-sm ${filterMode === f.id ? "btn-forest" : "btn-subtle"}`}
                onClick={() => setFilterMode(f.id)}
              >
                {f.label}
              </button>
            ))}
          </div>

          <div style={{ display: "flex", gap: 4 }} role="group" aria-label="Appointment layout toggle">
            <button
              type="button"
              className={`btn btn-sm ${viewMode === "table" ? "btn-gold" : "btn-subtle"}`}
              onClick={() => setViewMode("table")}
            >
              Table
            </button>
            <button
              type="button"
              className={`btn btn-sm ${viewMode === "grid" ? "btn-gold" : "btn-subtle"}`}
              onClick={() => setViewMode("grid")}
            >
              Grid
            </button>
          </div>
        </div>
      </div>

      {loading && !schedule ? (
        <p style={{ margin: 0, color: "var(--forest-ink-subtle)" }}>
          Loading tomorrow&apos;s appointments...
        </p>
      ) : loadFailed && !schedule ? (
        <div className="notice-banner" role="alert">
          <span>
            Unable to load appointments from the scheduling server. Check the service connection and refresh.
          </span>
          <button type="button" className="btn btn-sm" onClick={onRefresh}>
            Refresh data
          </button>
        </div>
      ) : visibleRows.length === 0 ? (
        <p style={{ margin: 0, color: "var(--forest-ink-subtle)" }}>
          No appointments match the selected filter.
        </p>
      ) : viewMode === "grid" ? (
        <div className="appointments-card-grid">
          {visibleRows.map(({ visit, technicianName, technicianSpecialty }) => {
            const cust = custById.get(visit.customer_id);
            const isCancelled = visit.status === "cancelled";
            const optedOut = Boolean(cust?.do_not_call);
            const reported = reportedIssuesByBookingId[visit.id];

            return (
              <article key={visit.id} className={`appointment-grid-item ${isCancelled ? "row-cancelled" : ""}`}>
                <div>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 8 }}>
                    <strong style={{ fontSize: "1rem" }}>{visit.customer_name}</strong>
                    <span style={{ fontSize: "0.82rem", color: "var(--forest-ink-subtle)" }}>{visit.booking_ref}</span>
                  </div>
                  <div style={{ marginTop: 4, fontSize: "0.9rem" }}>
                    Original service: <strong>{visit.service_type}</strong>
                  </div>
                  {reported && (
                    <div style={{ fontSize: "0.84rem", marginTop: 2, color: reported.mismatch ? "var(--terracotta)" : "var(--forest-ink-muted)" }}>
                      Reported issue: {reported.issue}
                    </div>
                  )}
                  <div style={{ fontSize: "0.86rem", color: "var(--forest-ink-muted)", marginTop: 6 }}>
                    {technicianName} ({technicianSpecialty})
                  </div>
                  <div style={{ fontSize: "0.86rem", color: "var(--forest)", fontWeight: 600, marginTop: 2 }}>
                    {formatIstWindow(visit.start_time, visit.end_time)}
                  </div>
                  {optedOut && (
                    <div style={{ fontSize: "0.82rem", color: "var(--terracotta)", marginTop: 4 }}>
                      Customer opted out of automated calls
                    </div>
                  )}
                </div>

                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, paddingTop: 6, borderTop: "1px solid var(--forest-divider)" }}>
                  <span
                    className={`status-label ${
                      visit.status === "confirmed"
                        ? "status-confirmed"
                        : isCancelled
                          ? "status-cancelled"
                          : "status-pending"
                    }`}
                  >
                    {formatBookingStatus(visit.status)}
                  </span>
                  {renderActionsMenu(visit, isCancelled, optedOut)}
                </div>
                {renderSlotPicker(visit)}
              </article>
            );
          })}
        </div>
      ) : (
        <div>
          <table className="data-table" aria-label="Appointments operations table">
            <thead>
              <tr>
                <th scope="col">Customer</th>
                <th scope="col">Booked Service</th>
                <th scope="col">Technician</th>
                <th scope="col">Time</th>
                <th scope="col">Status</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {visibleRows.map(({ visit, technicianName, technicianSpecialty }) => {
                const cust = custById.get(visit.customer_id);
                const isCancelled = visit.status === "cancelled";
                const optedOut = Boolean(cust?.do_not_call);
                const reported = reportedIssuesByBookingId[visit.id];

                return (
                  <tr key={visit.id} className={isCancelled ? "row-cancelled" : undefined}>
                    <td data-label="Customer">
                      <strong>{visit.customer_name}</strong>
                      <div style={{ fontSize: "0.8125rem", color: "var(--forest-ink-subtle)" }}>
                        {visit.booking_ref}
                        {optedOut ? " · Opted out" : ""}
                      </div>
                    </td>
                    <td data-label="Booked Service">
                      <div>
                        Original service: <strong>{visit.service_type}</strong>
                      </div>
                      {reported && (
                        <div
                          style={{
                            fontSize: "0.84rem",
                            marginTop: 2,
                            color: reported.mismatch ? "var(--terracotta)" : "var(--forest-ink-muted)",
                          }}
                        >
                          Reported issue: {reported.issue}
                          {reported.mismatch ? " (needs category review)" : ""}
                        </div>
                      )}
                      {renderSlotPicker(visit)}
                    </td>
                    <td data-label="Technician">
                      <div>{technicianName}</div>
                      <div style={{ fontSize: "0.8125rem", color: "var(--forest-ink-subtle)" }}>
                        {technicianSpecialty}
                      </div>
                    </td>
                    <td data-label="Time" style={{ whiteSpace: "nowrap" }}>
                      {formatIstWindow(visit.start_time, visit.end_time)}
                    </td>
                    <td data-label="Status">
                      <span
                        className={`status-label ${
                          visit.status === "confirmed"
                            ? "status-confirmed"
                            : isCancelled
                              ? "status-cancelled"
                              : "status-pending"
                        }`}
                      >
                        {formatBookingStatus(visit.status)}
                      </span>
                      {isCancelled && (
                        <div style={{ fontSize: "0.8125rem", color: "var(--forest-ink-subtle)" }}>
                          Slot released
                        </div>
                      )}
                    </td>
                    <td className="actions-cell">
                      {renderActionsMenu(visit, isCancelled, optedOut)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
