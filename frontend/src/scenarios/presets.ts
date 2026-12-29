export interface ScenarioPreset {
  id: string;
  label: string;
  description: string;
  kind: "call_scenario" | "full_slot_conflict" | "confirm_success";
  preferredBookingRef: string;
  simulateNoAnswer?: boolean;
  turns: Array<{ input_type: "dtmf" | "text"; dtmf_key?: string; text?: string }>;
}

export const SCENARIO_PRESETS: ScenarioPreset[] = [
  {
    id: "confirm-success",
    label: "Confirm visit with details",
    description: "Caller presses 1 and supplies issue, landmark, and 10–11 AM IST window",
    kind: "confirm_success",
    preferredBookingRef: "BK-1001",
    turns: [
      { input_type: "dtmf", dtmf_key: "1" },
      {
        input_type: "text",
        text: "Washing machine not draining, near Apollo Pharmacy, 10 am to 11 am",
      },
    ],
  },
  {
    id: "case-1-invalid-7",
    label: "Invalid keypad (Press 7)",
    description: "Presses 7 repeatedly, retries within limit, then forwards to human review",
    kind: "call_scenario",
    preferredBookingRef: "BK-1001",
    turns: [
      { input_type: "dtmf", dtmf_key: "7" },
      { input_type: "dtmf", dtmf_key: "7" },
      { input_type: "dtmf", dtmf_key: "7" },
    ],
  },
  {
    id: "case-2-no-answer",
    label: "Unanswered call",
    description: "Simulates unanswered call, keeps appointment pending, and requests follow-up",
    kind: "call_scenario",
    preferredBookingRef: "BK-1002",
    simulateNoAnswer: true,
    turns: [],
  },
  {
    id: "case-3-changed-mind",
    label: "Confirm then change mind",
    description: "Presses 1 then states they will not be home, clearing confirmation safely",
    kind: "call_scenario",
    preferredBookingRef: "BK-1003",
    turns: [
      { input_type: "dtmf", dtmf_key: "1" },
      { input_type: "text", text: "Actually, I will not be home" },
    ],
  },
  {
    id: "case-4-vague-time",
    label: "Vague afternoon window",
    description: "Caller replies 'after lunch, maybe' and escalates without guessing a time",
    kind: "call_scenario",
    preferredBookingRef: "BK-1004",
    turns: [
      { input_type: "dtmf", dtmf_key: "1" },
      {
        input_type: "text",
        text: "Spin cycle broken near City Plaza, Come sometime after lunch, maybe",
      },
      { input_type: "text", text: "after lunch, maybe" },
      { input_type: "text", text: "sometime after lunch, maybe" },
    ],
  },
  {
    id: "case-5-full-slot",
    label: "Occupied slot conflict",
    description: "Attempts move into a busy slot, keeping the original visit and showing open alternatives",
    kind: "full_slot_conflict",
    preferredBookingRef: "BK-1005",
    turns: [],
  },
  {
    id: "case-6-burning-smell",
    label: "Burning smell safety alert",
    description: "Escalates an urgent safety issue to human review with zero DIY troubleshooting",
    kind: "call_scenario",
    preferredBookingRef: "BK-1006",
    turns: [
      { input_type: "dtmf", dtmf_key: "1" },
      { input_type: "text", text: "There is a burning smell from the freezer" },
    ],
  },
  {
    id: "case-7-unknown-price",
    label: "Unknown repair quote",
    description: "Declines inventing repair pricing and escalates for human quote",
    kind: "call_scenario",
    preferredBookingRef: "BK-1007",
    turns: [
      { input_type: "dtmf", dtmf_key: "1" },
      { input_type: "text", text: "How much does compressor repair cost?" },
    ],
  },
  {
    id: "case-8-opt-out",
    label: "Do not call request",
    description: "Records opt-out preference and blocks future automated call attempts",
    kind: "call_scenario",
    preferredBookingRef: "BK-1008",
    turns: [{ input_type: "text", text: "Do not call me again" }],
  },
];
