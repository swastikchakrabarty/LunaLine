import type { BookingOut, HumanHandoffOut } from "../types/api";
import type { NavSection } from "./StatusHeader";

interface KpiSummaryBarProps {
  bookings: BookingOut[];
  handoffs: HumanHandoffOut[];
  dataReady: boolean;
  onNavigate: (section: NavSection) => void;
}

export function KpiSummaryBar({
  bookings,
  handoffs,
  dataReady,
  onNavigate,
}: KpiSummaryBarProps) {
  const pendingCount = bookings.filter((b) => b.status === "pending").length;
  const confirmedCount = bookings.filter((b) => b.status === "confirmed").length;
  const cancelledCount = bookings.filter((b) => b.status === "cancelled").length;
  const openReviewCount = handoffs.filter((h) => h.status === "open").length;

  return (
    <section className="kpi-strip" aria-label="Appointment confirmation overview">
      <div className="kpi-tile kpi-tile-pending">
        <div className="kpi-number">{dataReady ? pendingCount : "—"}</div>
        <div className="kpi-label">Pending Confirmations</div>
        <div className="kpi-sub">Awaiting customer response</div>
      </div>

      <div className="kpi-tile kpi-tile-confirmed">
        <div className="kpi-number">{dataReady ? confirmedCount : "—"}</div>
        <div className="kpi-label">Confirmed Appointments</div>
        <div className="kpi-sub">Ready for technician dispatch</div>
      </div>

      <div className="kpi-tile kpi-tile-cancelled">
        <div className="kpi-number">{dataReady ? cancelledCount : "—"}</div>
        <div className="kpi-label">Cancelled Appointments</div>
        <div className="kpi-sub">Released back to open capacity</div>
      </div>

      <button
        type="button"
        className="kpi-tile kpi-tile-btn kpi-tile-review"
        onClick={() => onNavigate("human-review")}
      >
        <span className="kpi-number">{dataReady ? openReviewCount : "—"}</span>
        <span className="kpi-label">Human Review</span>
        <span className="kpi-sub">
          {!dataReady
            ? "Connecting to review queue"
            : openReviewCount === 0
              ? "No calls needing review"
              : "Requires coordinator action"}
        </span>
      </button>
    </section>
  );
}
