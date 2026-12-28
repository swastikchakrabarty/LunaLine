import { AlertTriangle, CheckCircle2, Clock, Cpu, Database, Moon, RotateCcw, Waypoints } from "lucide-react";
import type { SystemStatusResponse } from "../types/api";

interface StatusHeaderProps {
  status: SystemStatusResponse | null;
  busy: boolean;
  onResetDemo: () => void;
}

export function StatusHeader({ status, busy, onResetDemo }: StatusHeaderProps) {
  const pgOk = status?.postgres.ok ?? false;
  const mongoOk = status?.mongo.ok ?? false;
  const isFake = (status?.llm_provider_mode ?? "fake_offline") === "fake_offline";
  const traceLive = status?.langsmith_live_enabled ?? false;

  return (
    <header className="top-bar" aria-label="Operations console header">
      <div className="brand-group">
        <div className="brand-mark" aria-hidden="true">
          <Moon size={18} />
        </div>
        <div>
          <h1 className="brand-title">Luna Line Operations Console</h1>
          <div className="brand-subtitle">
            Automated Visit Confirmation, Deterministic Scheduling &amp; Grounded FAQ
          </div>
        </div>
      </div>

      <div className="status-pills">
        <span className={`pill ${pgOk ? "pill-ok" : "pill-danger"}`}>
          {pgOk ? <CheckCircle2 size={13} aria-hidden="true" /> : <AlertTriangle size={13} aria-hidden="true" />}
          <span>PostgreSQL: {pgOk ? "Ready" : "Unavailable"}</span>
        </span>

        <span
          className={`pill ${mongoOk ? "pill-ok" : "pill-warn"}`}
          title={status?.mongo.detail ?? "Checking MongoDB"}
        >
          <Database size={13} aria-hidden="true" />
          <span>MongoDB: {mongoOk ? "Live" : "Offline (Fallback)"}</span>
        </span>

        <span className={`pill ${isFake ? "pill-accent" : "pill-sky"}`}>
          <Cpu size={13} aria-hidden="true" />
          <span>
            Model: {isFake ? "Offline Deterministic (Fake)" : `Live (${status?.llm_model})`}
          </span>
        </span>

        <span className={`pill ${traceLive ? "pill-ok" : "pill-warn"}`}>
          <Waypoints size={13} aria-hidden="true" />
          <span>
            Trace: {status?.langsmith_project ?? "lunaline-evaluation"} ({traceLive ? "Live" : "Key Unset"})
          </span>
        </span>

        <span className="pill pill-sky">
          <Clock size={13} aria-hidden="true" />
          <span>TZ: {status?.business_timezone ?? "Asia/Kolkata"} (IST)</span>
        </span>

        {status?.demo_reset_enabled !== false && (
          <button
            type="button"
            className="btn"
            disabled={busy}
            onClick={onResetDemo}
            aria-label="Reset synthetic demo database"
          >
            <RotateCcw size={14} aria-hidden="true" />
            <span>Reset Demo Data</span>
          </button>
        )}
      </div>
    </header>
  );
}

