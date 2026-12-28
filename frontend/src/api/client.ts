import type {
  BookingOut,
  CallStateSnapshotResponse,
  CallTurnResponse,
  CustomerOut,
  DayScheduleResponse,
  FaqQueryResponse,
  HumanHandoffOut,
  HumanHandoffResolveResponse,
  RescheduleResultResponse,
  ScenarioRunResponse,
  SchedulingDecisionOut,
  SeedSummary,
  SystemStatusResponse,
  WaitlistAssignResponse,
  WaitingListOut,
} from "../types/api";

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, "") ?? "";

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${API_BASE}${path}`;
  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
    });
  } catch (err) {
    const msg = err instanceof Error ? err.message : "Network request failed";
    throw new ApiError(0, `Backend unreachable: ${msg}`);
  }

  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
  }

  if (!response.ok) {
    const detail =
      typeof parsed === "object" && parsed !== null && "detail" in parsed
        ? String((parsed as { detail: unknown }).detail)
        : `HTTP ${response.status} error`;
    throw new ApiError(response.status, detail);
  }

  return parsed as T;
}

export const lunaApi = {
  getSystemStatus: () => requestJson<SystemStatusResponse>("/api/v1/system/status"),
  getCustomers: () => requestJson<CustomerOut[]>("/api/v1/customers"),
  getTomorrowSchedule: (targetDate: string) =>
    requestJson<DayScheduleResponse>(
      `/api/v1/schedule/tomorrow?target_date=${encodeURIComponent(targetDate)}`,
    ),
  getWaitingList: () => requestJson<WaitingListOut[]>("/api/v1/waiting-list"),
  getHandoffs: () => requestJson<HumanHandoffOut[]>("/api/v1/handoffs"),
  getDecisions: () => requestJson<SchedulingDecisionOut[]>("/api/v1/decisions"),

  startCall: (payload: {
    booking_id: number;
    run_id: string;
    call_attempt_id: string;
    simulate_no_answer?: boolean;
  }) =>
    requestJson<CallTurnResponse>("/api/v1/calls/start", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  respondCall: (
    callId: string,
    payload: {
      input_type: "dtmf" | "text" | "no_answer";
      dtmf_key?: string;
      text?: string;
      idempotency_key: string;
    },
  ) =>
    requestJson<CallTurnResponse>(`/api/v1/calls/${encodeURIComponent(callId)}/respond`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  endCall: (callId: string, reason?: string) =>
    requestJson<CallTurnResponse>(`/api/v1/calls/${encodeURIComponent(callId)}/end`, {
      method: "POST",
      body: JSON.stringify({ reason: reason ?? "Operator ended call" }),
    }),

  getCallState: (callId: string) =>
    requestJson<CallStateSnapshotResponse>(`/api/v1/calls/${encodeURIComponent(callId)}`),

  syncMongo: (callId: string) =>
    requestJson<{ postgres_saved: boolean; mongo_synced: boolean; mongo_sync_status: string; mongo_error: string | null }>(
      `/api/v1/calls/${encodeURIComponent(callId)}/sync-mongo`,
      { method: "POST" },
    ),

  simulateScenario: (payload: {
    booking_id: number;
    run_id: string;
    call_attempt_id: string;
    simulate_no_answer?: boolean;
    turns: Array<{ input_type: "dtmf" | "text"; dtmf_key?: string; text?: string }>;
  }) =>
    requestJson<ScenarioRunResponse>("/api/v1/calls/simulate-scenario", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  cancelBooking: (bookingId: number, reason: string) =>
    requestJson<BookingOut>(`/api/v1/bookings/${bookingId}/cancel`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),

  rescheduleBooking: (
    bookingId: number,
    payload: {
      technician_id?: number;
      new_start_time: string;
      new_end_time: string;
      run_id?: string;
      idempotency_key?: string;
    },
  ) =>
    requestJson<RescheduleResultResponse>(`/api/v1/bookings/${bookingId}/reschedule`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  assignWaitlist: (releasedBookingId?: number, runId?: string) =>
    requestJson<WaitlistAssignResponse>("/api/v1/schedule/assign-waitlist", {
      method: "POST",
      body: JSON.stringify({
        released_booking_id: releasedBookingId ?? null,
        run_id: runId ?? null,
      }),
    }),

  resolveHandoff: (
    handoffId: number,
    payload: {
      action: "confirm_visit" | "cancel_visit" | "reschedule_visit" | "manual_follow_up" | "opt_out";
      resolved_by: string;
      notes?: string;
      new_technician_id?: number;
      new_start_time?: string;
      new_end_time?: string;
      idempotency_key: string;
    },
  ) =>
    requestJson<HumanHandoffResolveResponse>(`/api/v1/handoffs/${handoffId}/resolve`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  queryFaq: (question: string) =>
    requestJson<FaqQueryResponse>("/api/v1/rag/query", {
      method: "POST",
      body: JSON.stringify({ question }),
    }),

  resetDemo: () =>
    requestJson<SeedSummary>("/api/v1/demo/reset", {
      method: "POST",
      body: JSON.stringify({ confirm_synthetic_reset: true }),
    }),
};

