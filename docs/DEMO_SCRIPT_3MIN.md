# Luna Line — 3-Minute Recorded Demonstration Script

**Mode Disclosure Requirement:** Explicitly state on camera whether `LLM_PROVIDER=fake` (`Offline Deterministic`) is active and state the honest status of MongoDB and LangSmith before running. Use **only synthetic data** (zero PII, zero API keys visible on screen, no copyrighted background audio).

---

## Screen Recording Checklist
- [ ] Terminal 1 running FastAPI backend: `.venv/bin/uvicorn lunaline.main:app --host 127.0.0.1 --port 8000`
- [ ] Terminal 2 running Frontend console: `cd frontend && npm run dev`
- [ ] Browser open at `http://127.0.0.1:5173` (clean synthetic seed verified via **Reset Demo Data** button)
- [ ] No `.env` or secret files open in tabs

*(Recording Status Note: Real 2:56 (`176.05s`) `1920x1080` H.264/AAC walkthrough recorded locally as `artifacts/LunaLine_Demo.mp4` against live PostgreSQL `18.6`, live Docker MongoDB `8.0.40`, Chrome Playwright capture, and offline fake model mode, featuring both hosted AWS LangSmith links. The MP4 stays excluded from Git via `.gitignore` and is delivered separately.)*

---

## Timed Script

### 0:00 – 0:25 | Overview, Scenario & Mode Disclosure
- **On screen:** Show the Luna Line Operations Console top bar and KPI row (`10 Active` pending tomorrow visits on `2026-12-29 IST`, `3 Field Techs`, `4 Waiting List Customers`).
- **Narration:**
  > "This is Luna Line, our automated appliance-visit confirmation and scheduling system. At the top bar we disclose live infrastructure state transparently: PostgreSQL 18 is authoritative and ready, timezone is pinned to `Asia/Kolkata`, and our offline deterministic model (`FakeStructuredChatModel`) is active for repeatable testing. Let's walk through the live agent and scheduling guarantees."

### 0:25 – 1:15 | Successful Confirmation, Detail Extraction & IST Schedule
- **On screen:** Select `BK-1001 · Alice Mercer (09:00 IST)`, click **Start Call**, press **1** on the keypad, type `"Washing machine not draining, near Apollo Pharmacy, 10 am to 11 am"`, click **Send**.
- **Narration:**
  > "Calling Agent receives DTMF `1` and transitions cleanly to Detail Agent. On receiving English free text, LangChain schema-constrained extraction populates `appliance_issue`, `address_landmark`, and parses `10 am to 11 am IST` into timezone-aware UTC `04:30Z–05:30Z`, while `BK-1001` updates to `confirmed` in PostgreSQL (`RULE_CONFIRMED_SLOT`) and displays in IST on Maya Lin's schedule."

### 1:15 – 1:55 | Cancellation, Freed Slot & Waitlist Backfill (No Double-Booking)
- **On screen:** Click **Cancel** on `BK-1002` (or run Cancel in schedule panel), then click **Fill Freed Slots (FIFO/Priority)**.
- **Narration:**
  > "Cancelling `BK-1002` releases Technician 1's slot while keeping the cancelled row for audit history—thanks to PostgreSQL's partial GiST exclusion constraint (`status IN ('confirmed', 'pending')`). Running deterministic waitlist assignment chooses priority customer Kendra/Noah (`priority ASC, created_at ASC`) under `FOR UPDATE SKIP LOCKED` and creates a new visit explicitly marked **`pending`**—never assuming consent."

### 1:55 – 2:25 | Urgent Hazard / Unknown Repair Price Handoff + Grounded FAQ
- **On screen:**
  1. Ask Direct FAQ: `"What is the inspection fee?"` -> show cited `faq-inspection-01` (`₹299` synthetic charge).
  2. Click **6. Burning Smell** or **7. Unknown Repair Price** scenario preset -> show **Human Escalation Queue** card with `urgent_appliance_hazard` / `faq_unknown_repair_cost` + operator resolution actions.
- **Narration:**
  > "Known policy queries return grounded source IDs (`faq-inspection-01`). However, unknown spare-part repair quotes abstain explicitly without inventing numbers or leaking the ₹299 diagnostic fee, and burning-smell hazards escalate immediately to the Human Escalation Queue with zero unsafe DIY advice."

### 2:25 – 3:00 | PostgreSQL + MongoDB Evidence, Tests & LangSmith Traces
- **On screen:** Briefly show Terminal SQL tomorrow-schedule query output, `.venv/bin/pytest -v` test summary, and LangSmith `run_langsmith_traces.py` output / share links.
- **Narration:**
  > "Across our test suite we verify concurrent exact/overlap slot races, raw SQL GiST constraint rejection, Dublin vs Kolkata timezone independence, all 8 edge scenarios, duplicate-free MongoDB replay, and PII-redacted LangSmith traces."

