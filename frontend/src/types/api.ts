export type BookingStatus = "confirmed" | "pending" | "cancelled";
export type PreferredLanguage = "en" | "hi" | "hinglish";

export interface DependencyStatus {
  ok: boolean;
  detail: string;
}

export interface SystemStatusResponse {
  app_name: string;
  app_env: string;
  business_timezone: string;
  default_target_date: string;
  llm_provider_mode: string;
  llm_model: string;
  langsmith_project: string;
  langsmith_live_enabled: boolean;
  telephony_provider: string;
  demo_reset_enabled: boolean;
  postgres: DependencyStatus;
  mongo: DependencyStatus;
}

export interface CustomerOut {
  id: number;
  customer_ref: string;
  name: string;
  phone: string;
  preferred_language: PreferredLanguage;
  address_landmark: string | null;
  do_not_call: boolean;
}

export interface TechnicianOut {
  id: number;
  code: string;
  name: string;
  specialty: string;
  phone: string;
  is_active: boolean;
}

export interface BookingOut {
  id: number;
  booking_ref: string;
  customer_id: number;
  technician_id: number;
  customer_name: string;
  customer_phone: string;
  service_type: string;
  start_time: string;
  end_time: string;
  start_time_ist: string;
  end_time_ist: string;
  status: BookingStatus;
  call_id: string | null;
  notes: string | null;
}

export interface AlternativeSlotOut {
  technician_id: number;
  technician_code: string;
  technician_name: string;
  start_time: string;
  end_time: string;
  start_time_ist: string;
  end_time_ist: string;
}

export interface TechnicianDayScheduleOut {
  technician: TechnicianOut;
  active_visits: BookingOut[];
  cancelled_visits: BookingOut[];
  open_slots: AlternativeSlotOut[];
}

export interface DayScheduleResponse {
  target_date: string;
  business_timezone: string;
  total_active_visits: number;
  total_cancelled_visits: number;
  technicians: TechnicianDayScheduleOut[];
}

export interface WaitingListOut {
  id: number;
  customer_id: number;
  customer_name: string;
  customer_phone: string;
  preferred_service: string;
  preferred_technician_id: number | null;
  preferred_window_start: string | null;
  preferred_window_end: string | null;
  priority: number;
  status: "waiting" | "notified" | "booked" | "cancelled";
  notes: string | null;
}

export interface WaitlistAssignmentOut {
  id: number;
  waitlist_id: number;
  released_booking_id: number;
  assigned_booking_id: number;
  decision_id: number;
  assigned_status: string;
  created_at: string;
}

export interface SchedulingDecisionOut {
  id: number;
  decision_ref: string;
  run_id: string | null;
  call_id: string | null;
  booking_id: number | null;
  decision_type: string;
  rule_code: string;
  reason: string;
  previous_status: string | null;
  new_status: string | null;
  new_start_time_ist: string | null;
  new_end_time_ist: string | null;
  created_at: string;
}

export interface HumanHandoffOut {
  id: number;
  handoff_ref: string;
  call_id: string | null;
  run_id: string | null;
  booking_id: number | null;
  customer_id: number | null;
  reason_code: string;
  reason_detail: string;
  context_json: Record<string, unknown>;
  status: "open" | "resolved" | "dismissed";
  resolution_action: string | null;
  resolution_notes: string | null;
  resolved_by: string | null;
  created_at: string;
  resolved_at: string | null;
}

export interface PersistenceStatus {
  postgres_saved: boolean;
  mongo_synced: boolean;
  mongo_sync_status: "pending" | "synced" | "failed";
  mongo_error: string | null;
}

export interface CallResponseOut {
  id: number;
  call_id: string;
  run_id: string;
  call_attempt_id: string;
  booking_id: number;
  customer_id: number;
  provider: string;
  language: string;
  current_stage: string;
  outcome: string;
  dtmf_key: string | null;
  retry_count: number;
  intent: string;
  appliance_issue: string | null;
  address_landmark: string | null;
  preferred_slot_text: string | null;
  preferred_window_start: string | null;
  preferred_window_end: string | null;
  is_time_uncertain: boolean;
  urgency: string;
  missing_fields: string[];
  uncertain_fields: string[];
  faq_question: string | null;
  requires_human_handoff: boolean;
  handoff_reason: string | null;
  opt_out_recorded: boolean;
  mongo_sync_status: string;
  mongo_sync_error: string | null;
  last_turn_index: number;
}

export interface CallTurnOut {
  turn_index: number;
  speaker: string;
  input_type: string;
  raw_input: string;
  response_text: string | null;
  route: string;
  extracted_json: Record<string, unknown> | null;
  mongo_synced: boolean;
  created_at: string;
}

export interface CallTurnResponse {
  status: "ok" | "degraded";
  idempotent_replay: boolean;
  assistant_message: string;
  should_hangup: boolean;
  next_route: string;
  booking_status: BookingStatus;
  customer_do_not_call: boolean;
  call_response: CallResponseOut;
  persistence: PersistenceStatus;
}

export interface CallStateSnapshotResponse {
  status: "ok" | "degraded";
  call_response: CallResponseOut;
  booking_status: BookingStatus;
  customer_do_not_call: boolean;
  transcript_source: "mongodb" | "postgres_fallback";
  mongo_available: boolean;
  mongo_error: string | null;
  turns: CallTurnOut[];
}

export interface ScenarioRunResponse {
  status: "ok" | "degraded";
  steps: CallTurnResponse[];
  final_state: CallStateSnapshotResponse;
}

export interface RescheduleResultResponse {
  moved: boolean;
  idempotent_replay: boolean;
  booking: BookingOut;
  decision: SchedulingDecisionOut;
  alternative_slots: AlternativeSlotOut[];
  handoff: HumanHandoffOut | null;
}

export interface WaitlistAssignResponse {
  assigned: WaitlistAssignmentOut[];
  decisions: SchedulingDecisionOut[];
  new_bookings: BookingOut[];
  skipped_reasons: string[];
}

export interface FaqCitation {
  doc_id: string;
  title: string;
  score: number;
  excerpt: string;
}

export interface FaqQueryResponse {
  answered: boolean;
  answer: string;
  citations: FaqCitation[];
  abstained: boolean;
  abstain_reason: string | null;
  requires_human_handoff: boolean;
  kb_version: string;
}

export interface HumanHandoffResolveResponse {
  idempotent_replay: boolean;
  handoff: HumanHandoffOut;
  booking: BookingOut | null;
  decision: SchedulingDecisionOut;
}

export interface SeedSummary {
  customers: number;
  technicians: number;
  bookings: number;
  waiting_list_customers: number;
}

