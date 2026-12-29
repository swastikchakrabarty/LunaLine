import type { DayScheduleResponse, WaitlistAssignResponse, WaitingListOut } from "../types/api";
import { formatWaitlistStatus } from "../utils/presentation";

interface WaitingListSectionProps {
  waitingList: WaitingListOut[];
  schedule: DayScheduleResponse | null;
  lastWaitlistAssign: WaitlistAssignResponse | null;
  busy: boolean;
  onAssignWaitlist: () => void;
}

export function WaitingListSection({
  waitingList,
  schedule,
  lastWaitlistAssign,
  busy,
  onAssignWaitlist,
}: WaitingListSectionProps) {
  const techNameById = new Map(
    schedule?.technicians.map((g) => [g.technician.id, g.technician.name]) ?? [],
  );

  return (
    <section className="ops-section" aria-label="Waiting List">
      <div className="section-toolbar">
        <div>
          <h2 className="section-title">Waiting List</h2>
          <div className="section-subtitle">
            Customers moved into open slots stay awaiting confirmation until contacted directly.
          </div>
        </div>
        <button
          type="button"
          className="btn btn-gold"
          disabled={busy}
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
            These newly created appointments stay marked as awaiting customer confirmation with no implied consent.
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

      {waitingList.length === 0 ? (
        <p style={{ margin: 0, color: "var(--forest-ink-subtle)" }}>
          No customers are currently on the waiting list.
        </p>
      ) : (
        <div>
          <table className="data-table" aria-label="Waiting list customers">
            <thead>
              <tr>
                <th scope="col">Priority</th>
                <th scope="col">Customer</th>
                <th scope="col">Requested Service</th>
                <th scope="col">Technician Preference</th>
                <th scope="col">Status</th>
              </tr>
            </thead>
            <tbody>
              {waitingList.map((w) => (
                <tr key={w.id}>
                  <td data-label="Priority">Priority {w.priority}</td>
                  <td data-label="Customer">
                    <strong>{w.customer_name}</strong>
                  </td>
                  <td data-label="Service">{w.preferred_service}</td>
                  <td data-label="Technician">
                    {w.preferred_technician_id
                      ? techNameById.get(w.preferred_technician_id) ?? "Assigned technician"
                      : "Any available technician"}
                  </td>
                  <td data-label="Status">
                    <span
                      className={`status-label ${
                        w.status === "booked" ? "status-confirmed" : "status-pending"
                      }`}
                    >
                      {formatWaitlistStatus(w.status)}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
