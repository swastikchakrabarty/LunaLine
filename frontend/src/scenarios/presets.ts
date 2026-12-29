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
    label: "0. Confirm + 3 Details (IST)",
    description: "Press 1 + appliance issue, landmark, and 10–11 AM IST",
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
    label: "1. Input 7 (Retry)",
    description: "Presses 7 repeatedly -> bounded retries then handoff",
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
    label: "2. No Answer",
    description: "Simulates unanswered call -> keeps visit pending + handoff",
    kind: "call_scenario",
    preferredBookingRef: "BK-1002",
    simulateNoAnswer: true,
    turns: [],
  },
  {
    id: "case-3-changed-mind",
    label: "3. Changed Mind",
    description: "Press 1 then 'Actually, I will not be home' -> clears confirmation",
    kind: "call_scenario",
    preferredBookingRef: "BK-1003",
    turns: [
      { input_type: "dtmf", dtmf_key: "1" },
      { input_type: "text", text: "Actually, I will not be home" },
    ],
  },
  {
    id: "case-4-vague-time",
    label: "4. After Lunch Maybe",
    description: "Vague time 'Come sometime after lunch, maybe' -> clarify/handoff",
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
    label: "5. Full Slot Conflict",
    description: "Attempts atomic reschedule into an occupied Tech 2 slot -> preserves original",
    kind: "full_slot_conflict",
    preferredBookingRef: "BK-1005",
    turns: [],
  },
  {
    id: "case-6-burning-smell",
    label: "6. Burning Smell",
    description: "Urgent appliance hazard -> immediate human escalation without DIY advice",
    kind: "call_scenario",
    preferredBookingRef: "BK-1006",
    turns: [
      { input_type: "dtmf", dtmf_key: "1" },
      { input_type: "text", text: "There is a burning smell from the freezer" },
    ],
  },
  {
    id: "case-7-unknown-price",
    label: "7. Unknown Repair Price",
    description: "Repair quote question -> RAG abstains & escalates without guessing",
    kind: "call_scenario",
    preferredBookingRef: "BK-1007",
    turns: [
      { input_type: "dtmf", dtmf_key: "1" },
      { input_type: "text", text: "How much does compressor repair cost?" },
    ],
  },
  {
    id: "case-8-opt-out",
    label: "8. Do Not Call Again",
    description: "Sets persistent do_not_call=true and blocks further automated calls",
    kind: "call_scenario",
    preferredBookingRef: "BK-1008",
    turns: [{ input_type: "text", text: "Do not call me again" }],
  },
];
