import type {
  BookingOut,
  CallResponseOut,
  CallTurnOut,
  WaitingListOut,
} from "../types/api";

export function formatIstTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  }).format(d);
}

export function formatIstWindow(startIso: string | null | undefined, endIso: string | null | undefined): string {
  if (!startIso) return "Not yet confirmed";
  const start = formatIstTime(startIso);
  if (!endIso) return `${start} IST`;
  return `${start} – ${formatIstTime(endIso)} IST`;
}

export function formatIstDayTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  }).format(d);
}

export function formatBookingStatus(status: BookingOut["status"] | string): string {
  switch (status) {
    case "confirmed":
      return "Confirmed";
    case "pending":
      return "Awaiting confirmation";
    case "cancelled":
      return "Cancelled";
    default:
      return "Awaiting review";
  }
}

export function formatWaitlistStatus(status: WaitingListOut["status"] | string): string {
  switch (status) {
    case "waiting":
      return "Waiting for an open slot";
    case "booked":
      return "Assigned, awaiting customer confirmation";
    case "cancelled":
      return "Removed from waiting list";
    default:
      return "Pending";
  }
}

export function formatOutcomeSummary(outcome: string | null | undefined): string {
  switch (outcome) {
    case "confirmed_with_details":
      return "Appointment confirmed with customer details.";
    case "reschedule_details_collected":
      return "New time requested. The original appointment remains reserved until you move it on the schedule.";
    case "cancelled":
      return "Appointment cancelled at the caller's request. This technician slot is now open.";
    case "opted_out":
      return "Customer asked not to receive automated calls.";
    case "changed_mind":
      return "Customer will not be home. Confirmation was cleared and held for follow-up.";
    case "urgent_escalation":
      return "Urgent appliance hazard reported. Escalated immediately for human review without DIY advice.";
    case "faq_handoff":
      return "Customer asked for a repair price estimate. Escalated for a coordinator to quote directly.";
    case "human_handoff":
      return "Time preference remained uncertain. Held for human coordination without guessing a slot.";
    case "no_answer":
      return "Call was not answered. Original appointment stays pending for human follow-up.";
    case "invalid_input_exhausted":
      return "Keypad selection remained unclear after retries. Held for human follow-up.";
    case "in_progress":
      return "Call is currently active.";
    default:
      return "Call update recorded.";
  }
}

export function formatHandoffReasonTitle(reasonCode: string): string {
  switch (reasonCode) {
    case "urgent_appliance_hazard":
      return "Urgent safety concern reported";
    case "ambiguous_preferred_time":
      return "Unclear preferred time window";
    case "reschedule_slot_full":
      return "Requested technician slot already occupied";
    case "faq_unknown_repair_cost":
      return "Repair price estimate requested";
    case "service_classification_mismatch":
      return "Reported issue differs from booked service";
    case "invalid_input_retries_exhausted":
      return "Unrecognized keypad entry";
    case "no_answer_follow_up":
      return "Caller did not answer";
    case "caller_changed_mind_unavailable":
      return "Caller became unavailable after confirming";
    case "malformed_model_output":
    case "model_timeout":
    case "model_unavailable":
      return "Automated assistant could not complete intake";
    default:
      return "Coordinator review requested";
  }
}

export function formatHandoffReasonDetail(reasonCode: string, rawDetail: string): string {
  switch (reasonCode) {
    case "invalid_input_retries_exhausted":
      return "Repeated invalid keypad entries were detected; appointment remains pending for human review.";
    case "no_answer_follow_up":
      return "The call went unanswered; original appointment remains pending without confirmation.";
    case "caller_changed_mind_unavailable":
      return "Caller became unavailable after confirming; confirmation was cleared and held for follow-up.";
    case "ambiguous_preferred_time":
      return "Preferred time remained uncertain; kept open without guessing an appointment slot.";
    case "faq_unknown_repair_cost":
      return "Customer asked for a custom repair price estimate; forwarded directly to a human coordinator.";
    case "service_classification_mismatch":
      return "Reported appliance issue does not match the booked service category; preserved original slot for review.";
    case "urgent_appliance_hazard":
      return "Urgent appliance safety concern reported; forwarded immediately without troubleshooting instructions.";
    default:
      return rawDetail.replace(/\s*\([a-z0-9_]+\)/gi, "").trim();
  }
}

export function formatLanguageName(lang: string | null | undefined): string {
  switch (lang) {
    case "en":
      return "English";
    case "hi":
      return "Hindi";
    case "hinglish":
      return "Hindi / Hinglish";
    default:
      return "Not detected yet";
  }
}

export function formatCallerTurnText(turn: CallTurnOut): string {
  if (turn.input_type === "dtmf") {
    return `Pressed keypad ${turn.raw_input}`;
  }
  return turn.raw_input;
}

export function classifyIssueCategory(text: string | null | undefined): string | null {
  if (!text) return null;
  const s = ` ${text.toLowerCase()} `;
  if (/(washing machine|washer|dryer|spin cycle|वॉशिंग|वाशिंग)/.test(s)) return "laundry";
  if (/(refrigerator|fridge|freezer|cooling|compressor|air conditioner|\bac\b|फ्रिज)/.test(s)) return "cooling";
  if (/(microwave|dishwasher|induction|cooktop|oven|kitchen|माइक्रोवेव)/.test(s)) return "kitchen";
  return null;
}

export function hasIssueServiceMismatch(
  cr: CallResponseOut | null | undefined,
  booking: BookingOut | undefined,
): boolean {
  if (!cr) return false;
  if (cr.handoff_reason === "service_classification_mismatch") return true;
  const orig = classifyIssueCategory(booking?.service_type);
  const issue = classifyIssueCategory(cr.appliance_issue);
  return Boolean(orig && issue && orig !== issue);
}

export function pluralize(count: number, singular: string, plural = `${singular}s`): string {
  return `${count} ${count === 1 ? singular : plural}`;
}

