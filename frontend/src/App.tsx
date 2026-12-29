import { useCallback, useEffect, useState } from "react";
import { ApiError, lunaApi } from "./api/client";
import { AppointmentsList } from "./components/AppointmentsList";
import { DeveloperDetailsDrawer } from "./components/DeveloperDetailsDrawer";
import { EscalationQueue } from "./components/EscalationQueue";
import { KpiSummaryBar } from "./components/KpiSummaryBar";
import { PhoneSimulator } from "./components/PhoneSimulator";
import { ScheduleTable } from "./components/ScheduleTable";
import { StatusHeader, type NavSection } from "./components/StatusHeader";
import { TranscriptInspector } from "./components/TranscriptInspector";
import { WaitingListSection } from "./components/WaitingListSection";
import type { ScenarioPreset } from "./scenarios/presets";
import type {
  AlternativeSlotOut,
  BookingOut,
  CallStateSnapshotResponse,
  CustomerOut,
  DayScheduleResponse,
  FaqQueryResponse,
  HumanHandoffOut,
  RescheduleResultResponse,
  SchedulingDecisionOut,
  SystemStatusResponse,
  WaitlistAssignResponse,
  WaitingListOut,
} from "./types/api";
import { hasIssueServiceMismatch } from "./utils/presentation";

function makeAttemptKey(prefix: string): string {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
}

function toFriendlyError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status >= 500) {
      return "Unable to reach the scheduling service cleanly. Refresh the page or inspect Developer details.";
    }
    if (err.status === 409 && /opted out/i.test(err.message)) {
      const nameMatch = err.message.match(/\(([^,]+),\s*booking\s*(BK-[^)]+)\)/i);
      if (nameMatch) {
        return `${nameMatch[1]} (${nameMatch[2]}) opted out of automated calls.`;
      }
      return "This customer opted out of automated calls.";
    }
    if (err.status === 409 && /cancelled/i.test(err.message)) {
      return "Cancelled appointments cannot be called again.";
    }
    return err.message;
  }
  return err instanceof Error ? err.message : "An unexpected error occurred. Please refresh.";
}

export function App() {
  const [activeSection, setActiveSection] = useState<NavSection>("overview");
  const [showCallWorkspaceOnOverview, setShowCallWorkspaceOnOverview] = useState<boolean>(false);
  const [showDevDetails, setShowDevDetails] = useState<boolean>(false);

  const [systemStatus, setSystemStatus] = useState<SystemStatusResponse | null>(null);
  const [customers, setCustomers] = useState<CustomerOut[]>([]);
  const [schedule, setSchedule] = useState<DayScheduleResponse | null>(null);
  const [waitingList, setWaitingList] = useState<WaitingListOut[]>([]);
  const [handoffs, setHandoffs] = useState<HumanHandoffOut[]>([]);
  const [decisions, setDecisions] = useState<SchedulingDecisionOut[]>([]);

  const [selectedBookingId, setSelectedBookingId] = useState<number | null>(1);
  const [executedPresets, setExecutedPresets] = useState<Record<string, string>>({});
  const [activeCallId, setActiveCallId] = useState<string | null>(null);
  const [callSnapshot, setCallSnapshot] = useState<CallStateSnapshotResponse | null>(null);
  const [faqResult, setFaqResult] = useState<FaqQueryResponse | null>(null);
  const [rescheduleResult, setRescheduleResult] = useState<RescheduleResultResponse | null>(null);
  const [lastWaitlistAssign, setLastWaitlistAssign] = useState<WaitlistAssignResponse | null>(null);

  const [loading, setLoading] = useState<boolean>(true);
  const [loadFailed, setLoadFailed] = useState<boolean>(false);
  const [busy, setBusy] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const eligibleBookings: BookingOut[] =
    schedule?.technicians.flatMap((t) => t.active_visits) ?? [];
  const allBookings: BookingOut[] =
    schedule?.technicians.flatMap((t) => [...t.active_visits, ...t.cancelled_visits]) ?? [];

  const refreshDashboard = useCallback(async () => {
    try {
      const sys = await lunaApi.getSystemStatus();
      const [custs, sched, wl, hnds, decs] = await Promise.all([
        lunaApi.getCustomers(),
        lunaApi.getTomorrowSchedule(sys.default_target_date),
        lunaApi.getWaitingList(),
        lunaApi.getHandoffs(),
        lunaApi.getDecisions(),
      ]);
      setSystemStatus(sys);
      setCustomers(custs);
      setSchedule(sched);
      setWaitingList(wl);
      setHandoffs(hnds);
      setDecisions(decs);
      setLoadFailed(false);

      const activeFlat = sched.technicians.flatMap((t) => t.active_visits);
      const custById = new Map(custs.map((c) => [c.id, c]));
      setSelectedBookingId((cur) => {
        if (activeFlat.length === 0) {
          return null;
        }
        if (cur !== null && activeFlat.some((b) => b.id === cur)) {
          return cur;
        }
        const preferred = activeFlat.find((b) => !custById.get(b.customer_id)?.do_not_call);
        return (preferred ?? activeFlat[0]).id;
      });
    } catch (err) {
      setLoadFailed(true);
      throw err;
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        await refreshDashboard();
      } catch (err) {
        if (active) {
          setErrorMsg(toFriendlyError(err));
        }
      }
    })();
    return () => {
      active = false;
    };
  }, [refreshDashboard]);

  const runAction = async (fn: () => Promise<void>) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      await fn();
    } catch (err) {
      setErrorMsg(toFriendlyError(err));
    } finally {
      setBusy(false);
    }
  };

  const handleStartCall = (noAnswer = false) =>
    runAction(async () => {
      if (selectedBookingId === null) {
        throw new Error(
          "No active appointments are available to call. Reset demo data or check the schedule.",
        );
      }
      const chosen = eligibleBookings.find((b) => b.id === selectedBookingId);
      if (!chosen) {
        throw new Error(
          "Selected appointment is cancelled or no longer active. Please pick another appointment.",
        );
      }
      setFaqResult(null);
      setRescheduleResult(null);
      if (activeSection === "overview") {
        setShowCallWorkspaceOnOverview(true);
      }
      const attempt = makeAttemptKey(noAnswer ? "noans" : "ui");
      const started = await lunaApi.startCall({
        booking_id: chosen.id,
        run_id: `ui-run-${attempt}`,
        call_attempt_id: attempt,
        simulate_no_answer: noAnswer,
      });
      const cid = started.call_response.call_id;
      setActiveCallId(cid);
      const snap = await lunaApi.getCallState(cid);
      setCallSnapshot(snap);
      await refreshDashboard();
    });

  const handleEndCall = () =>
    runAction(async () => {
      if (!activeCallId) return;
      await lunaApi.endCall(activeCallId, "Operator ended call from UI");
      const snap = await lunaApi.getCallState(activeCallId);
      setCallSnapshot(snap);
      await refreshDashboard();
    });

  const handleSendTurn = (payload: { input_type: "dtmf" | "text"; dtmf_key?: string; text?: string }) =>
    runAction(async () => {
      if (!activeCallId) return;
      await lunaApi.respondCall(activeCallId, {
        ...payload,
        idempotency_key: makeAttemptKey("turn"),
      });
      const snap = await lunaApi.getCallState(activeCallId);
      setCallSnapshot(snap);
      await refreshDashboard();
    });

  const handleQueryFaq = (question: string) =>
    runAction(async () => {
      const res = await lunaApi.queryFaq(question);
      setFaqResult(res);
    });

  const handleRetryMongoSync = (callId: string) =>
    runAction(async () => {
      await lunaApi.syncMongo(callId);
      const snap = await lunaApi.getCallState(callId);
      setCallSnapshot(snap);
      await refreshDashboard();
    });

  const handleRunPreset = (preset: ScenarioPreset) =>
    runAction(async () => {
      setFaqResult(null);
      setRescheduleResult(null);
      if (activeSection === "overview") {
        setShowCallWorkspaceOnOverview(true);
      }
      const custById = new Map(customers.map((c) => [c.id, c]));

      if (eligibleBookings.length === 0) {
        throw new Error(
          "No active appointments remain for simulation. Use Reset demo data to restore fixtures.",
        );
      }

      if (preset.kind === "full_slot_conflict") {
        const sourceBooking =
          (preset.preferredBookingRef
            ? eligibleBookings.find((b) => b.booking_ref === preset.preferredBookingRef)
            : undefined) ?? eligibleBookings[0];
        const tech2Visits = schedule?.technicians[1]?.active_visits ?? [];
        const occupied =
          tech2Visits.find((b) => b.id !== sourceBooking?.id) ??
          eligibleBookings.find((b) => b.id !== sourceBooking?.id && b.booking_ref === "BK-1006") ??
          eligibleBookings.find((b) => b.id !== sourceBooking?.id);

        if (!occupied || !sourceBooking || occupied.id === sourceBooking.id) {
          throw new Error(
            "Need at least two active visits in the schedule to demonstrate a busy-slot conflict.",
          );
        }
        setSelectedBookingId(sourceBooking.id);
        const res = await lunaApi.rescheduleBooking(sourceBooking.id, {
          technician_id: occupied.technician_id,
          new_start_time: occupied.start_time,
          new_end_time: occupied.end_time,
          run_id: makeAttemptKey("preset-full"),
          idempotency_key: makeAttemptKey("resched-full"),
        });
        setRescheduleResult(res);
        await refreshDashboard();
        return;
      }

      if (executedPresets[preset.id]) {
        throw new Error(
          `Scenario '${preset.label}' already ran on ${executedPresets[preset.id]}. Reset demo data to replay.`,
        );
      }

      const matchingAll = allBookings.find((b) => b.booking_ref === preset.preferredBookingRef);
      if (matchingAll) {
        if (matchingAll.status === "cancelled") {
          throw new Error(
            `Appointment ${matchingAll.booking_ref} for '${preset.label}' was cancelled and is ineligible.`,
          );
        }
        if (custById.get(matchingAll.customer_id)?.do_not_call) {
          throw new Error(
            `Customer on ${matchingAll.booking_ref} opted out of automated calls.`,
          );
        }
      }

      const callableEligible = eligibleBookings.filter(
        (b) => !custById.get(b.customer_id)?.do_not_call,
      );
      const targetBooking =
        (matchingAll && !custById.get(matchingAll.customer_id)?.do_not_call ? matchingAll : undefined) ??
        callableEligible[0];

      if (!targetBooking) {
        throw new Error(
          "No callable active appointments remain. Reset demo data to continue testing scenarios.",
        );
      }

      setSelectedBookingId(targetBooking.id);
      const attempt = makeAttemptKey(preset.id);
      const scenarioRes = await lunaApi.simulateScenario({
        booking_id: targetBooking.id,
        run_id: `run-${attempt}`,
        call_attempt_id: attempt,
        simulate_no_answer: Boolean(preset.simulateNoAnswer),
        turns: preset.turns,
      });
      setExecutedPresets((prev) => ({ ...prev, [preset.id]: targetBooking.booking_ref }));
      setActiveCallId(scenarioRes.final_state.call_response.call_id);
      setCallSnapshot(scenarioRes.final_state);
      await refreshDashboard();
    });

  const handleCancelBooking = (bookingId: number) =>
    runAction(async () => {
      await lunaApi.cancelBooking(bookingId, "Cancelled from Luna Line Operations");
      await refreshDashboard();
    });

  const handleRescheduleBooking = (bookingId: number, slot: AlternativeSlotOut) =>
    runAction(async () => {
      const res = await lunaApi.rescheduleBooking(bookingId, {
        technician_id: slot.technician_id,
        new_start_time: slot.start_time,
        new_end_time: slot.end_time,
        run_id: makeAttemptKey("ui-resched"),
        idempotency_key: makeAttemptKey("ui-resched-key"),
      });
      setRescheduleResult(res);
      await refreshDashboard();
    });

  const handleAssignWaitlist = () =>
    runAction(async () => {
      const res = await lunaApi.assignWaitlist(undefined, makeAttemptKey("ui-wl"));
      setLastWaitlistAssign(res);
      await refreshDashboard();
    });

  const handleResolveHandoff = (
    handoffId: number,
    payload: {
      action: "confirm_visit" | "cancel_visit" | "reschedule_visit" | "manual_follow_up" | "opt_out";
      resolved_by: string;
      notes?: string;
      new_technician_id?: number;
      new_start_time?: string;
      new_end_time?: string;
    },
  ) =>
    runAction(async () => {
      await lunaApi.resolveHandoff(handoffId, {
        ...payload,
        idempotency_key: makeAttemptKey(`hnd-${handoffId}`),
      });
      await refreshDashboard();
    });

  const handleResetDemo = () =>
    runAction(async () => {
      await lunaApi.resetDemo();
      setExecutedPresets({});
      setActiveCallId(null);
      setCallSnapshot(null);
      setFaqResult(null);
      setRescheduleResult(null);
      setLastWaitlistAssign(null);
      setSelectedBookingId(1);
      await refreshDashboard();
    });

  const openCallWorkspaceForBooking = (bookingId?: number) => {
    if (bookingId !== undefined) {
      setSelectedBookingId(bookingId);
    }
    if (activeSection === "overview") {
      setShowCallWorkspaceOnOverview(true);
    } else {
      setActiveSection("call-simulation");
    }
  };

  const callEnded = Boolean(
    callSnapshot &&
      ["ended", "completed", "escalated"].includes(callSnapshot.call_response.current_stage),
  );
  const lastAssistantMsg =
    callSnapshot?.turns
      .slice()
      .reverse()
      .find((t) => t.response_text)?.response_text ?? null;

  const reportedIssuesByBookingId: Record<number, { issue: string; mismatch: boolean }> = {};
  const activeIssue = callSnapshot?.call_response.appliance_issue;
  if (callSnapshot && activeIssue) {
    const cr = callSnapshot.call_response;
    const linked = allBookings.find((b) => b.id === cr.booking_id);
    reportedIssuesByBookingId[cr.booking_id] = {
      issue: activeIssue,
      mismatch: hasIssueServiceMismatch(cr, linked),
    };
  }
  for (const h of handoffs) {
    if (h.booking_id && typeof h.context_json.appliance_issue === "string" && !reportedIssuesByBookingId[h.booking_id]) {
      reportedIssuesByBookingId[h.booking_id] = {
        issue: h.context_json.appliance_issue,
        mismatch: h.reason_code === "service_classification_mismatch",
      };
    }
  }

  const openReviewCount = handoffs.filter((h) => h.status === "open").length;
  const waitingCount = waitingList.filter((w) => w.status === "waiting").length;

  const dataReady = Boolean(schedule && !loadFailed);
  const postgresOutage = Boolean(systemStatus && !systemStatus.postgres.ok);
  const mongoOutage = Boolean(systemStatus && systemStatus.postgres.ok && !systemStatus.mongo.ok);

  const renderCallWorkspace = (closableOnOverview: boolean) => (
    <div className="call-workspace">
      <PhoneSimulator
        bookings={eligibleBookings}
        customers={customers}
        selectedBookingId={selectedBookingId}
        onSelectBooking={setSelectedBookingId}
        activeCallId={activeCallId}
        callEnded={callEnded}
        busy={busy}
        onStartCall={() => handleStartCall(false)}
        onSimulateNoAnswer={() => handleStartCall(true)}
        onEndCall={handleEndCall}
        onSendDtmf={(digit) => handleSendTurn({ input_type: "dtmf", dtmf_key: digit })}
        onSendText={(text) => handleSendTurn({ input_type: "text", text })}
        onQueryFaq={handleQueryFaq}
        onRunPreset={handleRunPreset}
        onResetDemo={handleResetDemo}
        demoResetEnabled={systemStatus?.demo_reset_enabled !== false}
        lastAssistantMessage={lastAssistantMsg}
      />

      <TranscriptInspector
        snapshot={callSnapshot}
        bookings={allBookings}
        faqResult={faqResult}
        rescheduleResult={rescheduleResult}
        onCloseWorkspace={closableOnOverview ? () => setShowCallWorkspaceOnOverview(false) : undefined}
      />
    </div>
  );

  return (
    <div>
      <StatusHeader
        activeSection={activeSection}
        onSelectSection={setActiveSection}
        onStartCallAction={() => openCallWorkspaceForBooking()}
        onViewScheduleAction={() => setActiveSection("schedule")}
        openReviewCount={openReviewCount}
        waitingCount={waitingCount}
        showDevDetails={showDevDetails}
        onToggleDevDetails={() => setShowDevDetails((v) => !v)}
      />

      <main className="page-container">
        {errorMsg && (
          <div className="notice-banner" role="alert" aria-label="Action error notification">
            <span>{errorMsg}</span>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => runAction(refreshDashboard)}
            >
              Refresh data
            </button>
          </div>
        )}

        {postgresOutage && (
          <div className="notice-banner" role="alert">
            <span>
              Scheduling storage is currently unavailable. Please verify the database connection and refresh.
            </span>
            <button type="button" className="btn btn-sm" onClick={() => setShowDevDetails(true)}>
              Open developer details
            </button>
          </div>
        )}

        {mongoOutage && (
          <div className="notice-banner notice-banner-soft" role="status">
            <span>
              Call conversation archive storage is temporarily offline. Appointments remain saved cleanly, and pending transcripts can be synced later.
            </span>
            <button type="button" className="btn btn-sm" onClick={() => setShowDevDetails(true)}>
              View sync options
            </button>
          </div>
        )}

        <KpiSummaryBar
          bookings={allBookings}
          handoffs={handoffs}
          dataReady={dataReady}
          onNavigate={setActiveSection}
        />

        {activeSection === "overview" && (
          <>
            {(showCallWorkspaceOnOverview || activeCallId !== null) && renderCallWorkspace(true)}
            <AppointmentsList
              schedule={schedule}
              customers={customers}
              loading={loading}
              loadFailed={loadFailed}
              busy={busy}
              reportedIssuesByBookingId={reportedIssuesByBookingId}
              onOpenCallForBooking={(id) => openCallWorkspaceForBooking(id)}
              onCancelBooking={handleCancelBooking}
              onRescheduleBooking={handleRescheduleBooking}
              onRefresh={() => runAction(refreshDashboard)}
            />
          </>
        )}

        {activeSection === "schedule" && (
          <ScheduleTable
            schedule={schedule}
            customers={customers}
            loading={loading}
            loadFailed={loadFailed}
            busy={busy}
            lastWaitlistAssign={lastWaitlistAssign}
            reportedIssuesByBookingId={reportedIssuesByBookingId}
            onCancelBooking={handleCancelBooking}
            onRescheduleBooking={handleRescheduleBooking}
            onOpenCallForBooking={(id) => {
              setSelectedBookingId(id);
              setActiveSection("call-simulation");
            }}
            onAssignWaitlist={handleAssignWaitlist}
            onRefresh={() => runAction(refreshDashboard)}
          />
        )}

        {activeSection === "call-simulation" && renderCallWorkspace(false)}

        {activeSection === "waiting-list" && (
          <WaitingListSection
            waitingList={waitingList}
            schedule={schedule}
            lastWaitlistAssign={lastWaitlistAssign}
            busy={busy}
            onAssignWaitlist={handleAssignWaitlist}
          />
        )}

        {activeSection === "human-review" && (
          <EscalationQueue
            handoffs={handoffs}
            bookings={allBookings}
            schedule={schedule}
            busy={busy}
            onResolveHandoff={handleResolveHandoff}
          />
        )}

        {showDevDetails && (
          <DeveloperDetailsDrawer
            systemStatus={systemStatus}
            snapshot={callSnapshot}
            decisions={decisions}
            busy={busy}
            onRetryMongoSync={handleRetryMongoSync}
            onResetDemo={handleResetDemo}
          />
        )}
      </main>
    </div>
  );
}

export default App;
