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

  it("blocks cancelled bookings, handles non-repeatable presets, and flags Neha Kapoor service mismatch", async () => {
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
      mongo: { ok: true, detail: "reachable" },
    };

    const customers = [
      { id: 2, customer_ref: "CUST-1002", name: "Aarav Sharma", phone: "+1-555-0202", preferred_language: "hi", address_landmark: null, do_not_call: false },
      { id: 3, customer_ref: "CUST-1003", name: "Clara Osei", phone: "+1-555-0203", preferred_language: "en", address_landmark: null, do_not_call: false },
      { id: 8, customer_ref: "CUST-1008", name: "Henry Walsh", phone: "+1-555-0208", preferred_language: "en", address_landmark: null, do_not_call: true },
      { id: 9, customer_ref: "CUST-1009", name: "Neha Kapoor", phone: "+1-555-0209", preferred_language: "hinglish", address_landmark: null, do_not_call: false },
    ];

    const bk2Cancelled = {
      id: 2,
      booking_ref: "BK-1002",
      customer_id: 2,
      technician_id: 1,
      customer_name: "Aarav Sharma",
      customer_phone: "+1-555-0202",
      service_type: "Dryer Diagnostic",
      start_time: "2026-12-29T05:00:00Z",
      end_time: "2026-12-29T06:00:00Z",
      start_time_ist: "2026-12-29T10:30:00+05:30",
      end_time_ist: "2026-12-29T11:30:00+05:30",
      status: "cancelled",
      call_id: null,
      notes: null,
    };
    const bk3Pending = {
      id: 3,
      booking_ref: "BK-1003",
      customer_id: 3,
      technician_id: 1,
      customer_name: "Clara Osei",
      customer_phone: "+1-555-0203",
      service_type: "Washer Drain Inspection",
      start_time: "2026-12-29T07:30:00Z",
      end_time: "2026-12-29T08:30:00Z",
      start_time_ist: "2026-12-29T13:00:00+05:30",
      end_time_ist: "2026-12-29T14:00:00+05:30",
      status: "pending",
      call_id: null,
      notes: null,
    };
    const bk8OptOut = {
      id: 8,
      booking_ref: "BK-1008",
      customer_id: 8,
      technician_id: 3,
      customer_name: "Henry Walsh",
      customer_phone: "+1-555-0208",
      service_type: "Dishwasher Leak Inspection",
      start_time: "2026-12-29T03:30:00Z",
      end_time: "2026-12-29T04:30:00Z",
      start_time_ist: "2026-12-29T09:00:00+05:30",
      end_time_ist: "2026-12-29T10:00:00+05:30",
      status: "pending",
      call_id: null,
      notes: null,
    };
    const bk9Neha = {
      id: 9,
      booking_ref: "BK-1009",
      customer_id: 9,
      technician_id: 3,
      customer_name: "Neha Kapoor",
      customer_phone: "+1-555-0209",
      service_type: "Microwave Heating Check",
      start_time: "2026-12-29T06:00:00Z",
      end_time: "2026-12-29T07:00:00Z",
      start_time_ist: "2026-12-29T11:30:00+05:30",
      end_time_ist: "2026-12-29T12:30:00+05:30",
      status: "pending",
      call_id: null,
      notes: null,
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/system/status")) return jsonResponse(mockStatus);
      if (url.endsWith("/api/v1/customers")) return jsonResponse(customers);
      if (url.includes("/api/v1/schedule/tomorrow")) {
        return jsonResponse({
          target_date: "2026-12-29",
          business_timezone: "Asia/Kolkata",
          total_active_visits: 3,
          total_cancelled_visits: 1,
          technicians: [
            {
              technician: { id: 1, code: "tech-01", name: "Maya Lin", specialty: "Washer & Dryer Repair", phone: "+1-555-0101", is_active: true },
              active_visits: [bk3Pending],
              cancelled_visits: [bk2Cancelled],
              open_slots: [],
            },
            {
              technician: { id: 3, code: "tech-03", name: "Priya Nair", specialty: "Kitchen & Electrical Appliances", phone: "+1-555-0103", is_active: true },
              active_visits: [bk8OptOut, bk9Neha],
              cancelled_visits: [],
              open_slots: [],
            },
          ],
        });
      }
      if (url.endsWith("/api/v1/waiting-list")) return jsonResponse([]);
      if (url.endsWith("/api/v1/handoffs")) return jsonResponse([]);
      if (url.endsWith("/api/v1/decisions")) return jsonResponse([]);
      if (url.endsWith("/api/v1/calls/simulate-scenario") && init?.method === "POST") {
        return jsonResponse({
          status: "ok",
          steps: [],
          final_state: {
            status: "ok",
            call_response: {
              id: 3,
              call_id: "call-c3",
              run_id: "run-c3",
              call_attempt_id: "att-c3",
              booking_id: 3,
              customer_id: 3,
              provider: "mock",
              language: "en",
              current_stage: "ended",
              outcome: "changed_mind",
              dtmf_key: "1",
              retry_count: 0,
              intent: "changed_mind",
              appliance_issue: null,
              address_landmark: null,
              preferred_slot_text: null,
              preferred_window_start: null,
              preferred_window_end: null,
              is_time_uncertain: false,
              urgency: "normal",
              missing_fields: [],
              uncertain_fields: [],
              faq_question: null,
              requires_human_handoff: true,
              handoff_reason: "caller_changed_mind_unavailable",
              opt_out_recorded: false,
              mongo_sync_status: "synced",
              mongo_sync_error: null,
              last_turn_index: 2,
            },
            booking_status: "pending",
            customer_do_not_call: false,
            transcript_source: "mongodb",
            mongo_available: true,
            mongo_error: null,
            turns: [],
          },
        });
      }
      if (url.endsWith("/api/v1/calls/start") && init?.method === "POST") {
        return jsonResponse(
          {
            status: "ok",
            idempotent_replay: false,
            assistant_message: "Prompt",
            should_hangup: false,
            next_route: "calling_agent",
            booking_status: "pending",
            customer_do_not_call: false,
            call_response: {
              id: 9,
              call_id: "call-neha-9",
              run_id: "run-neha-9",
              call_attempt_id: "att-neha-9",
              booking_id: 9,
              customer_id: 9,
              provider: "mock",
              language: "hinglish",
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
              mongo_sync_status: "synced",
              mongo_sync_error: null,
              last_turn_index: 0,
            },
            persistence: { postgres_saved: true, mongo_synced: true, mongo_sync_status: "synced", mongo_error: null },
          },
          201,
        );
      }
      if (url.endsWith("/api/v1/calls/call-neha-9/respond")) {
        return jsonResponse({
          status: "ok",
          idempotent_replay: false,
          assistant_message: "Reschedule details noted",
          should_hangup: true,
          next_route: "end",
          booking_status: "pending",
          customer_do_not_call: false,
          call_response: {
            id: 9,
            call_id: "call-neha-9",
            run_id: "run-neha-9",
            call_attempt_id: "att-neha-9",
            booking_id: 9,
            customer_id: 9,
            provider: "mock",
            language: "hinglish",
            current_stage: "ended",
            outcome: "reschedule_details_collected",
            dtmf_key: "3",
            retry_count: 0,
            intent: "reschedule_booking",
            appliance_issue: "washing machine leakage",
            address_landmark: "Metro Gate",
            preferred_slot_text: "4 pm to 5 pm",
            preferred_window_start: "2026-12-29T10:30:00Z",
            preferred_window_end: "2026-12-29T11:30:00Z",
            is_time_uncertain: false,
            urgency: "normal",
            missing_fields: [],
            uncertain_fields: [],
            faq_question: null,
            requires_human_handoff: true,
            handoff_reason: "service_classification_mismatch",
            opt_out_recorded: false,
            mongo_sync_status: "synced",
            mongo_sync_error: null,
            last_turn_index: 2,
          },
          persistence: { postgres_saved: true, mongo_synced: true, mongo_sync_status: "synced", mongo_error: null },
        });
      }
      if (url.endsWith("/api/v1/calls/call-neha-9")) {
        return jsonResponse({
          status: "ok",
          call_response: {
            id: 9,
            call_id: "call-neha-9",
            run_id: "run-neha-9",
            call_attempt_id: "att-neha-9",
            booking_id: 9,
            customer_id: 9,
            provider: "mock",
            language: "hinglish",
            current_stage: "ended",
            outcome: "reschedule_details_collected",
            dtmf_key: "3",
            retry_count: 0,
            intent: "reschedule_booking",
            appliance_issue: "washing machine leakage",
            address_landmark: "Metro Gate",
            preferred_slot_text: "4 pm to 5 pm",
            preferred_window_start: "2026-12-29T10:30:00Z",
            preferred_window_end: "2026-12-29T11:30:00Z",
            is_time_uncertain: false,
            urgency: "normal",
            missing_fields: [],
            uncertain_fields: [],
            faq_question: null,
            requires_human_handoff: true,
            handoff_reason: "service_classification_mismatch",
            opt_out_recorded: false,
            mongo_sync_status: "synced",
            mongo_sync_error: null,
            last_turn_index: 2,
          },
          booking_status: "pending",
          customer_do_not_call: false,
          transcript_source: "mongodb",
          mongo_available: true,
          mongo_error: null,
          turns: [],
        });
      }
      return jsonResponse({ detail: `Unhandled mock URL: ${url}` }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);
    const user = userEvent.setup();

    // Cancelled BK-1002 is NOT selectable in PhoneSimulator dropdown, stays in cancelled schedule history
    const visitSelect = (await screen.findByLabelText(/Active Eligible Visit/i)) as HTMLSelectElement;
    const optionTexts = Array.from(visitSelect.options).map((o) => o.text);
    expect(optionTexts.some((t) => t.includes("BK-1002"))).toBe(false);
    expect(screen.getByText(/cancelled \(history only/i)).toBeInTheDocument();

    // Preset targeting cancelled BK-1002 refuses cleanly instead of masking cancelled fixture
    await user.click(screen.getByRole("button", { name: "2. No Answer" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/BK-1002 was cancelled and is ineligible/i);

    // Preset targeting opted-out BK-1008 refuses cleanly
    await user.click(screen.getByRole("button", { name: "8. Do Not Call Again" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/BK-1008 customer opted out/i);

    // Another active preset (BK-1003) runs cleanly, and repeating it warns cleanly
    await user.click(screen.getByRole("button", { name: "3. Changed Mind" }));
    expect(await screen.findByText(/Outcome: changed_mind/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "3. Changed Mind" }));
    expect(await screen.findByText(/already ran on BK-1003/i)).toBeInTheDocument();

    // Neha Kapoor reschedule with washing machine issue preserves Original service: Microwave Heating Check and flags discrepancy
    await user.selectOptions(visitSelect, "9");
    await user.click(screen.getByRole("button", { name: /^Start Call$/i }));
    await user.click(await screen.findByRole("button", { name: "Press key 3" }));
    await waitFor(() => {
      expect(screen.getByText(/Reschedule Pending Slot Selection/i)).toBeInTheDocument();
      expect(screen.getByText(/Service vs\. Caller Issue Discrepancy/i)).toBeInTheDocument();
    });
    expect(screen.getAllByText(/Original service: Microwave Heating Check/i).length).toBeGreaterThanOrEqual(1);
  });

  it("disables Start Call and No Answer and shows clear preset message when zero active eligible bookings remain", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/system/status")) {
        return jsonResponse({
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
          mongo: { ok: true, detail: "reachable" },
        });
      }
      if (url.includes("/api/v1/schedule/tomorrow")) {
        return jsonResponse({
          target_date: "2026-12-29",
          business_timezone: "Asia/Kolkata",
          total_active_visits: 0,
          total_cancelled_visits: 1,
          technicians: [
            {
              technician: { id: 1, code: "tech-01", name: "Maya Lin", specialty: "Washer & Dryer", phone: "+1-555-0101", is_active: true },
              active_visits: [],
              cancelled_visits: [
                {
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
                  status: "cancelled",
                  call_id: null,
                  notes: null,
                },
              ],
              open_slots: [],
            },
          ],
        });
      }
      if (url.endsWith("/api/v1/customers") || url.endsWith("/api/v1/waiting-list") || url.endsWith("/api/v1/handoffs") || url.endsWith("/api/v1/decisions")) {
        return jsonResponse([]);
      }
      return jsonResponse({ detail: "not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);
    const user = userEvent.setup();

    expect(await screen.findByText(/No active pending\/confirmed bookings eligible/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Start Call$/i })).toBeDisabled();
    expect(screen.getByRole("button", { name: /^No Answer$/i })).toBeDisabled();

    await user.click(screen.getByRole("button", { name: "0. Confirm + 3 Details (IST)" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/No eligible active bookings remaining/i);
  });
});

