export type NavSection =
  | "overview"
  | "schedule"
  | "call-simulation"
  | "waiting-list"
  | "human-review";

interface StatusHeaderProps {
  activeSection: NavSection;
  onSelectSection: (section: NavSection) => void;
  onStartCallAction: () => void;
  onViewScheduleAction: () => void;
  openReviewCount: number;
  waitingCount: number;
  showDevDetails: boolean;
  onToggleDevDetails: () => void;
}

const NAV_ITEMS: Array<{ id: NavSection; label: string }> = [
  { id: "overview", label: "Overview" },
  { id: "schedule", label: "Schedule" },
  { id: "call-simulation", label: "Call Simulation" },
  { id: "waiting-list", label: "Waiting List" },
  { id: "human-review", label: "Human Review" },
];

export function StatusHeader({
  activeSection,
  onSelectSection,
  onStartCallAction,
  onViewScheduleAction,
  openReviewCount,
  waitingCount,
  showDevDetails,
  onToggleDevDetails,
}: StatusHeaderProps) {
  return (
    <header className="site-header" aria-label="Luna Line navigation header">
      <div className="header-inner">
        <div className="header-top">
          <div className="brand-lockup">
            <h1 className="brand-name">Luna Line</h1>
            <span className="brand-descriptor">Field Service Appointment Operations</span>
          </div>

          <div className="header-actions">
            <button
              type="button"
              className="btn btn-header-link btn-sm"
              aria-expanded={showDevDetails}
              onClick={onToggleDevDetails}
            >
              {showDevDetails ? "Hide developer details" : "Developer details"}
            </button>
            <button
              type="button"
              className="btn btn-header-outline btn-sm"
              onClick={onViewScheduleAction}
            >
              View schedule
            </button>
            <button
              type="button"
              className="btn btn-gold btn-sm"
              onClick={onStartCallAction}
            >
              Start call
            </button>
          </div>
        </div>

        <div className="nav-bar">
          <nav className="nav-tabs" role="tablist" aria-label="Dashboard sections">
            {NAV_ITEMS.map((item) => {
              const count =
                item.id === "human-review" && openReviewCount > 0
                  ? openReviewCount
                  : item.id === "waiting-list" && waitingCount > 0
                    ? waitingCount
                    : null;
              return (
                <button
                  key={item.id}
                  type="button"
                  role="tab"
                  className="nav-tab"
                  aria-selected={activeSection === item.id}
                  onClick={() => onSelectSection(item.id)}
                >
                  <span>{item.label}</span>
                  {count !== null && <span className="nav-meta-count">({count})</span>}
                </button>
              );
            })}
          </nav>
        </div>
      </div>
    </header>
  );
}
