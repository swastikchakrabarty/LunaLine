import type {
  CallStateSnapshotResponse,
  SchedulingDecisionOut,
  SystemStatusResponse,
} from "../types/api";

interface DeveloperDetailsDrawerProps {
  systemStatus: SystemStatusResponse | null;
  snapshot: CallStateSnapshotResponse | null;
  decisions: SchedulingDecisionOut[];
  busy: boolean;
  onRetryMongoSync: (callId: string) => void;
  onResetDemo: () => void;
}

export function DeveloperDetailsDrawer({
  systemStatus,
  snapshot,
  decisions,
  busy,
  onRetryMongoSync,
  onResetDemo,
}: DeveloperDetailsDrawerProps) {
  const cr = snapshot?.call_response;

  return (
    <section className="dev-section" aria-label="Developer details">
      <div className="section-toolbar">
        <div>
          <h2 className="section-title">Developer details</h2>
          <div className="section-subtitle">
            Health diagnostics, model mode, LangSmith tracing status, and structured extraction payload.
          </div>
        </div>
        {systemStatus?.demo_reset_enabled !== false && (
          <button
            type="button"
            className="btn btn-sm"
            disabled={busy}
            onClick={onResetDemo}
          >
            Reset demo data
          </button>
        )}
      </div>

      <div className="details-summary-grid" style={{ borderTop: "none", paddingTop: 0 }}>
        <div>
          <div className="detail-item-label">PostgreSQL authoritative store</div>
          <div className="detail-item-value">
            {systemStatus ? (systemStatus.postgres.ok ? `Reachable (${systemStatus.postgres.detail})` : `Unavailable (${systemStatus.postgres.detail})`) : "Unavailable"}
          </div>
        </div>
        <div>
          <div className="detail-item-label">MongoDB transcript store</div>
          <div className="detail-item-value">
            {systemStatus ? (systemStatus.mongo.ok ? `Reachable (${systemStatus.mongo.detail})` : `Offline fallback (${systemStatus.mongo.detail})`) : "Unavailable"}
          </div>
        </div>
        <div>
          <div className="detail-item-label">Model provider &amp; adapter</div>
          <div className="detail-item-value">
            {systemStatus ? `${systemStatus.llm_provider_mode} · ${systemStatus.llm_model}` : "Offline / Unknown"}
          </div>
        </div>
        <div>
          <div className="detail-item-label">LangSmith project &amp; telephony</div>
          <div className="detail-item-value">
            {systemStatus
              ? `${systemStatus.langsmith_project} (${systemStatus.langsmith_live_enabled ? "Tracing enabled" : "Local / key unset"}) · ${systemStatus.telephony_provider}`
              : "Unavailable"}
          </div>
        </div>
      </div>

      {snapshot && (
        <div className="callout-bar">
          <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
            <span>
              Call ID: <code>{snapshot.call_response.call_id}</code> · Transcript source:{" "}
              <code>{snapshot.transcript_source}</code> · Mongo sync:{" "}
              <code>{snapshot.call_response.mongo_sync_status}</code>
            </span>
            {snapshot.call_response.mongo_sync_status !== "synced" && (
              <button
                type="button"
                className="btn btn-sm"
                disabled={busy}
                onClick={() => onRetryMongoSync(snapshot.call_response.call_id)}
              >
                Retry Mongo Sync
              </button>
            )}
          </div>
        </div>
      )}

      {cr && (
        <div>
          <div className="detail-item-label" style={{ marginBottom: 6 }}>
            Raw call extraction payload
          </div>
          <pre className="code-block">{JSON.stringify(cr, null, 2)}</pre>
        </div>
      )}

      {decisions.length > 0 && (
        <div>
          <div className="detail-item-label" style={{ marginBottom: 6 }}>
            Recent deterministic scheduler decisions
          </div>
          <pre className="code-block">
            {decisions
              .slice(0, 5)
              .map((d) => `${d.decision_ref} | ${d.rule_code} | ${d.reason}`)
              .join("\n")}
          </pre>
        </div>
      )}
    </section>
  );
}
