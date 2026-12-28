import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Luna Line Operations Console UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders live KPI metrics from API without hardcoded fake counters and executes DTMF + FAQ", async () => {
    const mockStatus = {
      app_name: "Luna Line",
      app_env: "development",
      business_timezone: "Asia/Kolkata",
      default_target_date: "2026-12-29",
      llm_provider_mode: "fake_offline",
      llm_model: "fake-structured-lunaline",
      langsmith_project: "lunaline-evaluation",
      langsmith_live_enabled: false,
      telephony_provider: "mock",
      demo_reset_enabled: true,
      postgres: { ok: true, detail: "reachable" },
      mongo: { ok: false, detail: "Mongo unreachable" },
    };

    const mockBooking = {
      id: 1,
      booking_ref: "BK-1001",
      customer_id: 1,
      technician_id: 1,
      customer_name: "Alice Mercer",
      customer_phone: "+1-555-0201",
      service_type: "Washing Machine Service",
      start_time: "2026-12-29T03:30:00Z",
      end_time: "2026-12-29T04:30:00Z",
      start_time_ist: "2026-12-29T09:00:00+05:30",
      end_time_ist: "2026-12-29T10:00:00+05:30",
      status: "pending",
      call_id: null,
      notes: null,
    };

    const mockSchedule = {
      target_date: "2026-12-29",
      business_timezone: "Asia/Kolkata",
      total_active_visits: 1,
      total_cancelled_visits: 0,
      technicians: [
        {
          technician: {
            id: 1,
            code: "tech-01",
            name: "Maya Lin",
            specialty: "Washer & Dryer",
            phone: "+1-555-0101",
            is_active: true,
          },
          active_visits: [mockBooking],
          cancelled_visits: [],
          open_slots: [],
        },
      ],
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/system/status")) return jsonResponse(mockStatus);
      if (url.endsWith("/api/v1/customers")) {
        return jsonResponse([
          {
            id: 1,
            customer_ref: "CUST-1001",
            name: "Alice Mercer",
            phone: "+1-555-0201",
            preferred_language: "en",
            address_landmark: null,
            do_not_call: false,
          },
        ]);
      }
      if (url.includes("/api/v1/schedule/tomorrow")) return jsonResponse(mockSchedule);
      if (url.endsWith("/api/v1/waiting-list")) return jsonResponse([]);
      if (url.endsWith("/api/v1/handoffs")) return jsonResponse([]);
      if (url.endsWith("/api/v1/decisions")) return jsonResponse([]);
      if (url.endsWith("/api/v1/calls/start")) {
        return jsonResponse(
          {
            status: "degraded",
            idempotent_replay: false,
            assistant_message: "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.",
            should_hangup: false,
            next_route: "calling_agent",
            booking_status: "pending",
            customer_do_not_call: false,
            call_response: {
              id: 1,
              call_id: "call-ui-1",
              run_id: "ui-run-1",
              call_attempt_id: "ui-1",
              booking_id: 1,
              customer_id: 1,
              provider: "mock",
              language: "en",
              current_stage: "awaiting_dtmf",
              outcome: "in_progress",
              dtmf_key: null,
              retry_count: 0,
              intent: "unknown",
              appliance_issue: null,
              address_landmark: null,
              preferred_slot_text: null,
              preferred_window_start: null,
              preferred_window_end: null,
              is_time_uncertain: false,
              urgency: "normal",
              missing_fields: ["appliance_issue", "address_landmark", "preferred_time"],
              uncertain_fields: [],
              faq_question: null,
              requires_human_handoff: false,
              handoff_reason: null,
              opt_out_recorded: false,
              mongo_sync_status: "failed",
              mongo_sync_error: "Mongo unreachable",
              last_turn_index: 0,
            },
            persistence: {
              postgres_saved: true,
              mongo_synced: false,
              mongo_sync_status: "failed",
              mongo_error: "Mongo unreachable",
            },
          },
          201,
        );
      }
      if (url.endsWith("/api/v1/calls/call-ui-1")) {
        return jsonResponse({
          status: "degraded",
          call_response: {
            id: 1,
            call_id: "call-ui-1",
            run_id: "ui-run-1",
            call_attempt_id: "ui-1",
            booking_id: 1,
            customer_id: 1,
            provider: "mock",
            language: "en",
            current_stage: "awaiting_dtmf",
            outcome: "in_progress",
            dtmf_key: null,
            retry_count: 0,
            intent: "unknown",
            appliance_issue: null,
            address_landmark: null,
            preferred_slot_text: null,
            preferred_window_start: null,
            preferred_window_end: null,
            is_time_uncertain: false,
            urgency: "normal",
            missing_fields: ["appliance_issue", "address_landmark", "preferred_time"],
            uncertain_fields: [],
            faq_question: null,
            requires_human_handoff: false,
            handoff_reason: null,
            opt_out_recorded: false,
            mongo_sync_status: "failed",
            mongo_sync_error: "Mongo unreachable",
            last_turn_index: 0,
          },
          booking_status: "pending",
          customer_do_not_call: false,
          transcript_source: "postgres_fallback",
          mongo_available: false,
          mongo_error: "Mongo unreachable",
          turns: [
            {
              turn_index: 0,
              speaker: "assistant",
              input_type: "prompt",
              raw_input: "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.",
              response_text: "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.",
              route: "calling_agent",
              extracted_json: null,
              mongo_synced: false,
              created_at: "2026-12-28T17:50:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/api/v1/rag/query") && init?.method === "POST") {
        return jsonResponse({
          answered: true,
          answer: "Standard inspection charge is Rs 299 (synthetic demo pricing).",
          citations: [{ doc_id: "faq-inspection-01", title: "Inspection Fee", score: 0.88, excerpt: "299" }],
          abstained: false,
          abstain_reason: null,
          requires_human_handoff: false,
          kb_version: "2026.1-synthetic",
        });
      }
      return jsonResponse({ detail: `Unhandled mock URL: ${url}` }, 404);
    });

    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    expect(await screen.findByText(/1 Field Techs/)).toBeInTheDocument();
    expect(screen.getAllByText("1 Active").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/PostgreSQL: Ready/)).toBeInTheDocument();
    expect(screen.getByText(/MongoDB: Offline/)).toBeInTheDocument();
    expect(screen.getByText(/Offline Deterministic \(Fake\)/)).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Start Call/i }));

    await waitFor(() => {
      expect(screen.getByText(/Press 1 to confirm tomorrow's visit/i)).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: "Press key 1" })).toBeEnabled();

    await user.type(screen.getByLabelText(/Direct Grounded FAQ Check/i), "What is the inspection fee?");
    await user.click(screen.getByRole("button", { name: /Ask FAQ/i }));

    await waitFor(() => {
      expect(screen.getByText(/faq-inspection-01/i)).toBeInTheDocument();
    });
  });

  it("supports 3D frame toggle, cancel/waitlist backfill, preset escalation resolution, and demo reset", async () => {
    let handoffResolved = false;
    const mockStatus = {
      app_name: "Luna Line",
      app_env: "development",
      business_timezone: "Asia/Kolkata",
      default_target_date: "2026-12-29",
      llm_provider_mode: "fake_offline",
      llm_model: "fake-structured-lunaline",
      langsmith_project: "lunaline-evaluation",
      langsmith_live_enabled: false,
      telephony_provider: "mock",
      demo_reset_enabled: true,
      postgres: { ok: true, detail: "reachable" },
      mongo: { ok: false, detail: "Mongo unreachable" },
    };
    const activeVisit = {
      id: 1,
      booking_ref: "BK-1001",
      customer_id: 1,
      technician_id: 1,
      customer_name: "Alice Mercer",
      customer_phone: "+1-555-0201",
      service_type: "Washing Machine Service",
      start_time: "2026-12-29T03:30:00Z",
      end_time: "2026-12-29T04:30:00Z",
      start_time_ist: "2026-12-29T09:00:00+05:30",
      end_time_ist: "2026-12-29T10:00:00+05:30",
      status: "pending",
      call_id: null,
      notes: null,
    };
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/system/status")) return jsonResponse(mockStatus);
      if (url.endsWith("/api/v1/customers")) return jsonResponse([]);
      if (url.includes("/api/v1/schedule/tomorrow")) {
        return jsonResponse({
          target_date: "2026-12-29",
          business_timezone: "Asia/Kolkata",
          total_active_visits: 1,
          total_cancelled_visits: 0,
          technicians: [
            {
              technician: {
                id: 1,
                code: "tech-01",
                name: "Maya Lin",
                specialty: "Washer & Dryer",
                phone: "+1-555-0101",
                is_active: true,
              },
              active_visits: [activeVisit],
              cancelled_visits: [],
              open_slots: [],
            },
          ],
        });
      }
      if (url.endsWith("/api/v1/waiting-list")) return jsonResponse([]);
      if (url.endsWith("/api/v1/decisions")) return jsonResponse([]);
      if (url.endsWith("/api/v1/handoffs")) {
        return jsonResponse([
          {
            id: 10,
            handoff_ref: "HND-TEST01",
            call_id: "call-haz-1",
            run_id: "run-haz-1",
            booking_id: 1,
            customer_id: 1,
            reason_code: "urgent_appliance_hazard",
            reason_detail: "Urgent burning smell reported",
            context_json: { intent: "urgent_hazard" },
            status: handoffResolved ? "resolved" : "open",
            resolution_action: handoffResolved ? "manual_follow_up" : null,
            resolution_notes: null,
            resolved_by: handoffResolved ? "ops-supervisor-1" : null,
            created_at: "2026-12-28T18:00:00Z",
            resolved_at: handoffResolved ? "2026-12-28T18:01:00Z" : null,
          },
        ]);
      }
      if (url.endsWith("/api/v1/handoffs/10/resolve") && init?.method === "POST") {
        handoffResolved = true;
        return jsonResponse({
          idempotent_replay: false,
          handoff: {
            id: 10,
            handoff_ref: "HND-TEST01",
            status: "resolved",
            resolution_action: "manual_follow_up",
            resolved_by: "ops-supervisor-1",
          },
          booking: activeVisit,
          decision: { id: 1, rule_code: "RULE_HUMAN_MANUAL_FOLLOW_UP" },
        });
      }
      if (url.endsWith("/api/v1/schedule/assign-waitlist") && init?.method === "POST") {
        return jsonResponse({
          assigned: [],
          decisions: [],
          new_bookings: [{ ...activeVisit, id: 99, booking_ref: "BK-WL-TEST", customer_name: "Kendra Morales" }],
          skipped_reasons: [],
        });
      }
      if (url.endsWith("/api/v1/demo/reset") && init?.method === "POST") {
        return jsonResponse({ customers: 14, technicians: 3, bookings: 10, waiting_list_customers: 4 });
      }
      return jsonResponse({ detail: `Unhandled mock URL: ${url}` }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);
    const user = userEvent.setup();

    expect(await screen.findByText("HND-TEST01")).toBeInTheDocument();

    // Toggle Blender 3D Handset preview cleanly
    await user.click(screen.getByRole("button", { name: /3D Model/i }));
    expect(await screen.findByText(/Original Blender Handset Asset/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Press key 1" })).toBeDisabled();

    // Resolve open human handoff
    await user.click(screen.getByRole("button", { name: /Follow-Up Done/i }));
    await waitFor(() => {
      expect(screen.getByText(/Recently Resolved Handoffs/i)).toBeInTheDocument();
    });

    // Waitlist backfill renders pending confirmation banner cleanly
    await user.click(screen.getByRole("button", { name: /Fill Freed Slots/i }));
    expect(await screen.findByText(/BK-WL-TEST.*pending confirmation/i)).toBeInTheDocument();

    // Scoped synthetic demo reset
    await user.click(screen.getByRole("button", { name: /Reset synthetic demo database/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/v1/demo/reset"),
        expect.objectContaining({ method: "POST" }),
      );
    });
  });

  it("displays an explicit error banner when backend API returns an error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => jsonResponse({ detail: "Simulated DB failure" }, 503)),
    );

    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Simulated DB failure");
  });
});

