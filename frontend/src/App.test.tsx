import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Luna Line Field Service Operations Console", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders full-width overview metrics, prominent appointments table, collapsed developer details, and compact call workspace", async () => {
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
            status: "ok",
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
              mongo_sync_status: "synced",
              mongo_sync_error: null,
              last_turn_index: 0,
            },
            persistence: { postgres_saved: true, mongo_synced: true, mongo_sync_status: "synced", mongo_error: null },
          },
          201,
        );
      }
      if (url.endsWith("/api/v1/calls/call-ui-1")) {
        return jsonResponse({
          status: "ok",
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
            mongo_sync_status: "synced",
            mongo_sync_error: null,
            last_turn_index: 0,
          },
          booking_status: "pending",
          customer_do_not_call: false,
          transcript_source: "mongodb",
          mongo_available: true,
          mongo_error: null,
          turns: [
            {
              turn_index: 0,
              speaker: "assistant",
              input_type: "prompt",
              raw_input: "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.",
              response_text: "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.",
              route: "calling_agent",
              extracted_json: null,
              mongo_synced: true,
              created_at: "2026-12-28T17:50:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/api/v1/rag/query") && init?.method === "POST") {
        return jsonResponse({
          answered: true,
          answer: "Standard inspection charge is Rs 299 (synthetic demo pricing).",
          citations: [{ doc_id: "faq-inspection-01", title: "Inspection Fee Policy", score: 0.88, excerpt: "299" }],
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

    // 4-metric overview strip & prominent appointments table appear together cleanly
    const kpiStrip = await screen.findByLabelText("Appointment confirmation overview");
    expect(within(kpiStrip).getByText("Pending Confirmations")).toBeInTheDocument();
    expect(within(kpiStrip).getByText("1")).toBeInTheDocument();

    const table = await screen.findByRole("table", { name: "Appointments operations table" });
    expect(within(table).getByText("Alice Mercer")).toBeInTheDocument();
    expect(within(table).getByText("Maya Lin")).toBeInTheDocument();

    // No developer telemetry on main dashboard when healthy
    expect(screen.queryByText(/PostgreSQL:/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/MongoDB:/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/fake_offline/i)).not.toBeInTheDocument();

    const user = userEvent.setup();
    // Toggle Grid layout cleanly
    await user.click(screen.getByRole("button", { name: "Grid" }));
    expect(screen.queryByRole("table", { name: "Appointments operations table" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Table" }));

    // Open two-column Call Workspace via header Start call button
    await user.click(screen.getByRole("button", { name: "Start call" }));
    expect(screen.getByText("Select an appointment to start a call.")).toBeInTheDocument();
    expect(screen.queryByText(/awaiting_active_call/i)).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Place call" }));
    await waitFor(() => {
      expect(screen.getByText(/Press 1 to confirm tomorrow's visit/i)).toBeInTheDocument();
    });
    expect(screen.getByText("Luna Line Assistant")).toBeInTheDocument();
    expect(screen.queryByText(/route:/i)).not.toBeInTheDocument();

    await user.type(screen.getByLabelText(/Common Customer Questions/i), "What is the inspection fee?");
    await user.click(screen.getByRole("button", { name: "Ask FAQ" }));
    expect(await screen.findByText(/Inspection Fee Policy/i)).toBeInTheDocument();

    // Developer details drawer opens on request
    await user.click(screen.getByRole("button", { name: /Developer details/i }));
    expect(await screen.findByText(/PostgreSQL authoritative store/i)).toBeInTheDocument();
    expect(screen.getByText(/Raw call extraction payload/i)).toBeInTheDocument();
  });

  it("supports View schedule, Waiting List backfill, Human Review resolution, 3D model, and demo reset", async () => {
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
      mongo: { ok: true, detail: "reachable" },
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
              open_slots: [
                {
                  technician_id: 1,
                  technician_code: "tech-01",
                  technician_name: "Maya Lin",
                  start_time: "2026-12-29T06:00:00Z",
                  end_time: "2026-12-29T07:00:00Z",
                  start_time_ist: "2026-12-29T11:30:00+05:30",
                  end_time_ist: "2026-12-29T12:30:00+05:30",
                },
              ],
            },
          ],
        });
      }
      if (url.endsWith("/api/v1/waiting-list")) {
        return jsonResponse([
          {
            id: 1,
            customer_name: "Kendra Morales",
            customer_phone: "+1-555-0301",
            preferred_service: "Washing Machine Service",
            priority: 1,
            status: "waiting",
            preferred_technician_id: 1,
            created_at: "2026-12-28T10:00:00Z",
          },
        ]);
      }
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
            resolved_by: handoffResolved ? "coordinator-desk" : null,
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
            resolved_by: "coordinator-desk",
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

    await screen.findByText("Alice Mercer");

    // Click top-right View schedule -> Technician Capacity + Schedule Table + Fill freed slots
    await user.click(screen.getByRole("button", { name: "View schedule" }));
    expect(await screen.findByText(/Technician Capacity/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Fill freed slots" }));
    expect(await screen.findByText(/Assigned Kendra Morales/i)).toBeInTheDocument();

    // Open Waiting List tab cleanly
    await user.click(screen.getByRole("tab", { name: /Waiting List/i }));
    expect(screen.getByRole("table", { name: "Waiting list customers" })).toBeInTheDocument();

    // Open Human Review tab and resolve open request
    await user.click(screen.getByRole("tab", { name: /Human Review/i }));
    expect(screen.getByText(/Urgent safety concern reported/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Follow-up done" }));
    expect(await screen.findByText(/Completed Human Reviews/i)).toBeInTheDocument();

    // Switch to Call Simulation tab, check 3D handset preview + Reset demo data
    await user.click(screen.getByRole("tab", { name: "Call Simulation" }));
    await user.click(screen.getByRole("button", { name: /3D handset model/i }));
    expect(await screen.findByText(/Luna Line 3D Handset Model/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Reset synthetic demo database/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/v1/demo/reset"),
        expect.objectContaining({ method: "POST" }),
      );
    });
  });

  it("shows connection warning and dash placeholders instead of misleading zero counts when backend fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => jsonResponse({ detail: "Database offline" }, 503)),
    );

    render(<App />);
    expect(await screen.findByText(/Unable to reach the scheduling service cleanly\./i)).toBeInTheDocument();
    const kpiStrip = screen.getByLabelText("Appointment confirmation overview");
    expect(within(kpiStrip).getAllByText("—").length).toBe(4);
    expect(screen.getByText(/Unable to load appointments from the scheduling server\./i)).toBeInTheDocument();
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
              technician: { id: 1, code: "tech-01", name: "Maya Lin", specialty: "Washer & Dryer", phone: "+1-555-0101", is_active: true },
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
      if (url.endsWith("/api/v1/waiting-list") || url.endsWith("/api/v1/handoffs") || url.endsWith("/api/v1/decisions")) {
        return jsonResponse([]);
      }
      if (url.endsWith("/api/v1/calls/simulate-scenario") && init?.method === "POST") {
        return jsonResponse({
          scenario_id: "scen-1",
          turn_results: [],
          final_state: {
            status: "ok",
            call_response: {
              id: 3,
              call_id: "call-clara-1",
              run_id: "run-1",
              call_attempt_id: "att-1",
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
              missing_fields: ["appliance_issue", "address_landmark", "preferred_time"],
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
            assistant_message: "Kal ki visit confirm karne ke liye 1 dabaiye...",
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
      if (url.endsWith("/api/v1/calls/call-neha-9/respond") && init?.method === "POST") {
        return jsonResponse({ status: "ok", idempotent_replay: false });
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
            intent: "reschedule",
            appliance_issue: "Washing machine leaking from drum",
            address_landmark: "near Lotus Square",
            preferred_slot_text: "3 pm to 4 pm",
            preferred_window_start: "2026-12-29T09:30:00Z",
            preferred_window_end: "2026-12-29T10:30:00Z",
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

    await screen.findByText("Clara Osei");
    await user.click(screen.getByRole("tab", { name: "Call Simulation" }));

    const visitSelect = (await screen.findByLabelText(/Active Appointment/i)) as HTMLSelectElement;
    const optionTexts = Array.from(visitSelect.options).map((o) => o.text);
    expect(optionTexts.some((t) => t.includes("Aarav Sharma"))).toBe(false);

    await user.click(screen.getByRole("button", { name: "Unanswered call" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/BK-1002.*was cancelled and is ineligible/i);

    await user.click(screen.getByRole("button", { name: "Do not call request" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/BK-1008 opted out/i);

    await user.click(screen.getByRole("button", { name: "Confirm then change mind" }));
    expect(await screen.findByText(/Customer will not be home/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Confirm then change mind" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/already ran on BK-1003/i);

    await user.selectOptions(visitSelect, "9");
    await user.click(screen.getByRole("button", { name: "Place call" }));
    await user.click(await screen.findByRole("button", { name: "Press key 3" }));
    await waitFor(() => {
      expect(screen.getByText(/New time selection pending/i)).toBeInTheDocument();
      expect(screen.getByText(/Reported issue differs from original booked service/i)).toBeInTheDocument();
    });
    expect(screen.getAllByText(/Microwave Heating Check/i).length).toBeGreaterThanOrEqual(1);
  });

  it("disables Place call and No Answer when zero active appointments remain", async () => {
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
    await user.click(await screen.findByRole("button", { name: "Start call" }));

    expect(screen.getByText(/No active appointments are available to call\./i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Place call" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "No Answer" })).toBeDisabled();

    await user.click(screen.getByRole("button", { name: "Confirm visit with details" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/No active appointments remain for simulation/i);
  });
});
