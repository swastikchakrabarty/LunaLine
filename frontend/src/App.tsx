import { useCallback, useEffect, useState } from "react";
import { AlertCircle, RefreshCw } from "lucide-react";
import { ApiError, lunaApi } from "./api/client";
import { EscalationQueue } from "./components/EscalationQueue";
import { KpiSummaryBar } from "./components/KpiSummaryBar";
import { PhoneSimulator } from "./components/PhoneSimulator";
import { ScheduleAndWaitlist } from "./components/ScheduleAndWaitlist";
import { StatusHeader } from "./components/StatusHeader";
import { TranscriptInspector } from "./components/TranscriptInspector";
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

function makeAttemptKey(prefix: string): string {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
}

export function App() {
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

  const [busy, setBusy] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const eligibleBookings: BookingOut[] =
    schedule?.technicians.flatMap((t) => t.active_visits) ?? [];
  const allBookings: BookingOut[] =
    schedule?.technicians.flatMap((t) => [...t.active_visits, ...t.cancelled_visits]) ?? [];

  const refreshDashboard = useCallback(async () => {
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
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        await refreshDashboard();
      } catch (err) {
        if (active) {
          setErrorMsg(err instanceof Error ? err.message : "Failed to load dashboard");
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
      if (err instanceof ApiError) {
        setErrorMsg(`API Error (${err.status}): ${err.message}`);
      } else {
        setErrorMsg(err instanceof Error ? err.message : "Unexpected error");
      }
    } finally {
      setBusy(false);
    }
  };

  const handleStartCall = (noAnswer = false) =>
    runAction(async () => {
      if (selectedBookingId === null) {
        throw new Error(
          "No eligible active booking selected. Use Reset Demo Data or schedule an active visit.",
        );
      }
      const chosen = eligibleBookings.find((b) => b.id === selectedBookingId);
      if (!chosen) {
        throw new Error(
          "Selected booking is no longer active (cancelled/unavailable). Select another active visit.",
        );
      }
      setFaqResult(null);
      setRescheduleResult(null);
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
      const custById = new Map(customers.map((c) => [c.id, c]));

      if (eligibleBookings.length === 0) {
        throw new Error(
          "No eligible active bookings remaining for simulation. Click Reset Demo Data to restore synthetic fixtures.",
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
            "Need at least two active visits in the schedule to demonstrate a full-slot conflict. Click Reset Demo Data.",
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
          `Preset '${preset.label}' already ran on ${executedPresets[preset.id]}. Use Reset Demo Data to restore fixtures cleanly.`,
        );
      }

      const matchingAll = allBookings.find((b) => b.booking_ref === preset.preferredBookingRef);
      if (matchingAll) {
        if (matchingAll.status === "cancelled") {
          throw new Error(
            `Preset '${preset.label}' target ${matchingAll.booking_ref} was cancelled and is ineligible. Select another active visit or Reset Demo Data.`,
          );
        }
        if (custById.get(matchingAll.customer_id)?.do_not_call) {
          throw new Error(
            `Preset '${preset.label}' target ${matchingAll.booking_ref} customer opted out (do_not_call=true). Use Reset Demo Data to replay.`,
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
          "No callable active bookings remain (all remaining active visits are opted out). Click Reset Demo Data.",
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
      await lunaApi.cancelBooking(bookingId, "Cancelled from Luna Line UI");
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

  const callEnded = Boolean(
    callSnapshot &&
      ["ended", "completed", "escalated"].includes(callSnapshot.call_response.current_stage),
  );
  const lastAssistantMsg =
    callSnapshot?.turns
      .slice()
      .reverse()
      .find((t) => t.response_text)?.response_text ?? null;

  return (
    <div className="app-shell">
      <StatusHeader status={systemStatus} busy={busy} onResetDemo={handleResetDemo} />

      {errorMsg && (
        <div className="error-banner" role="alert" aria-label="Action error notification">
          <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <AlertCircle size={16} aria-hidden="true" />
            <span>{errorMsg}</span>
          </span>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => runAction(refreshDashboard)}
          >
            <RefreshCw size={12} aria-hidden="true" />
            <span>Refresh State</span>
          </button>
        </div>
      )}

      <KpiSummaryBar
        schedule={schedule}
        bookings={allBookings}
        waitingList={waitingList}
        handoffs={handoffs}
      />

      <main className="main-grid">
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
          lastAssistantMessage={lastAssistantMsg}
        />

        <TranscriptInspector
          snapshot={callSnapshot}
          bookings={allBookings}
          faqResult={faqResult}
          rescheduleResult={rescheduleResult}
          decisions={decisions}
          busy={busy}
          onRetryMongoSync={handleRetryMongoSync}
        />

        <ScheduleAndWaitlist
          schedule={schedule}
          waitingList={waitingList}
          lastWaitlistAssign={lastWaitlistAssign}
          busy={busy}
          onCancelBooking={handleCancelBooking}
          onRescheduleBooking={handleRescheduleBooking}
          onAssignWaitlist={handleAssignWaitlist}
        />
      </main>

      <EscalationQueue
        handoffs={handoffs}
        schedule={schedule}
        busy={busy}
        onResolveHandoff={handleResolveHandoff}
      />
    </div>
  );
}

export default App;

