# Luna Line — Automated Appointment Confirmation, Scheduling & Grounded FAQ Platform

Luna Line is an AI-assisted service-visit confirmation, detail-intake, deterministic scheduling, and grounded FAQ platform built with **FastAPI**, **PostgreSQL**, **MongoDB**, **SQLAlchemy/Alembic**, **LangGraph**, **LangChain**, **LangSmith**, and a **React + Vite + TypeScript** Operations Console designed with **Stitch MCP** and framed with an original low-poly **Blender** handset asset.

- **Current Scope:** Phases 1–5 + Final Hardening implemented (**Calling → Detail → RAG → Decision LangGraph**, atomic PostgreSQL scheduling/waitlist/handoffs, cancelled-booking/idempotency/issue-vs-service hardening, grounded synthetic FAQ RAG, idempotent live MongoDB upserts, PII-redacted AWS LangSmith hosted traces with UUID preservation, 10 validated JSONL examples, 1-page integration design, agent diagram, and live React simulator UI).
- **Verified Release & Gate Status (Post-`c34d434`):**
  - **Dual Databases:** PostgreSQL `18.6` (`127.0.0.1:5432`) and Docker MongoDB `8.0.40` (`lunaline-mongo` on `127.0.0.1:27017`) are live; `GET /health` returns **`200 OK`**.
  - **Full Automated Suites:** **`58 passed, 0 failed, 0 skipped`** backend (`pytest -v`, including both live Docker MongoDB tests and new edge-case hardening tests), **`5 passed`** frontend Vitest (`0` ESLint errors, Vite build green), and **`10` Chrome E2E flows** (`0` unexpected console errors, `390x844` mobile layout parity).
  - **Genuine Hosted AWS LangSmith Traces (`lunaline-evaluation`, `aws.api.smith.langchain.com`, `10` spans each, real MongoDB sync, `fake_offline` mode):**
    - Success: https://aws.smith.langchain.com/public/aee74cad-8d3b-49f0-8447-a1c4f94adb6e/r
    - Controlled Failure / Human Handoff: https://aws.smith.langchain.com/public/910a7d17-95ee-412c-9186-4c0bf84d773b/r
    - *(Note: CloudFront WAF returns HTTP `403` to automated `curl`/`HeadlessChrome` requests; verify visually in an interactive desktop browser or inside the LangSmith AWS console.)*
  - **Model Provider (`LLM_PROVIDER=fake`):** Deterministic `FakeStructuredChatModel` offline mode verified cleanly; live `ChatOpenAI` API invocation remains **optional / not tested** (`LLM_API_KEY` intentionally unset; no paid API calls executed).

---

## Architecture Overview

```mermaid
flowchart TD
    UI["React + Vite + TS Operations Console (127.0.0.1:5173)"] -->|"Scoped CORS REST"| API["FastAPI + DI (127.0.0.1:8000)"]
    Caller["MockTelephonyProvider (Injected DI)"] --> API
    API --> SimSvc["CallSimulationService (Idempotency & Transactions)"]
    API --> SchedSvc["SchedulerService (Deterministic Schedule, Reschedule, Waitlist, Handoffs)"]
    SimSvc --> Graph["LangGraph StateGraph"]

    subgraph FullGraph ["LangGraph Multi-Agent Workflow"]
        Entry["Entry Router"] -->|"awaiting_dtmf"| Calling["Calling Agent (EN/HI DTMF, Retries, Opt-out)"]
        Entry -->|"detail_collection"| Detail["Detail Agent (Asia/Kolkata -> UTC Extraction)"]
        Calling -->|"FAQ question"| Rag["RAG FAQ Node (BaseRetriever + Abstention)"]
        Detail -->|"FAQ question"| Rag
        Calling -->|"Press 1/3 + inline text"| Detail
        Calling -->|"Cancel / No-answer / Opt-out / Exhausted"| Decision["Decision Agent (Deterministic Rules)"]
        Detail -->|"Details Complete / Hazard / Changed Mind / Model Failure / Clarify Limit"| Decision
        Rag -->|"Grounded Citation"| Resume["Return to Prior Stage (Preserves Intent)"]
        Rag -->|"Abstain / Repair Cost / Injection"| Decision
        Decision --> Terminal["Terminal / Human Handoff"]
    end

    Detail --> LLM["DetailExtractorProtocol (FakeStructuredChatModel or ChatOpenAI)"]
    Rag --> KB["SyntheticFaqRetriever + Grounded Generator"]
    SimSvc --> PG[("PostgreSQL 18 Authoritative State")]
    SchedSvc --> PG
    SimSvc --> Mongo[("MongoDB Transcripts, Extractions & Logs (Idempotent Upsert)")]
    SimSvc -. "PII Anonymizer + Trace Spans" .-> LangSmith["LangSmith (lunaline-evaluation)"]
    SchedSvc -. "Scheduler Spans" .-> LangSmith
```

### Timezone & Ownership Rules
- **Business Timezone:** Configured explicitly as **`Asia/Kolkata`** (`+05:30`), independent of OS/laptop timezone (tested identically under `TZ=Europe/Dublin` and `TZ=Asia/Kolkata`).
- **Storage vs. Display:** Customer slots parse in `Asia/Kolkata` (unless the caller supplies an explicit timezone such as `UTC` or `+05:30`), persist as timezone-aware **UTC** in PostgreSQL (`2026-12-29 10:00–11:00 IST` -> `04:30Z–05:30Z`), and convert back to IST (`+05:30`) in schedule/booking responses.
- **PostgreSQL Authoritative Tables:** `customers` (including `do_not_call`), `technicians`, `bookings` (visit & final schedule protected by `excl_bookings_active_technician_time`), `waiting_list_customers`, `call_responses`, `call_turn_records`, `scheduling_decisions`, `waitlist_assignments`, and `human_handoffs`.
- **MongoDB Non-Authoritative Collections:** `call_transcripts`, `extracted_payloads`, and `agent_logs` (with `postgres_fallback` and `POST /api/v1/calls/{call_id}/sync-mongo` replay when MongoDB is down).

---

## Quick Start (Fresh Setup vs. Daily Run)

### 1. Environment & Loopback Databases (Safe Non-Overwriting)
```bash
# Non-destructive: creates .env only when absent so existing secrets stay untouched
[ -f .env ] || cp .env.example .env

# Option A — Docker Compose (ports bound strictly to 127.0.0.1 loopback):
docker compose up -d postgres mongo

# Option B — Verified Kali / Debian Local Setup (PostgreSQL 18 + Docker MongoDB 8 container):
# Local PostgreSQL 18 listening on 127.0.0.1:5432 + Docker MongoDB 8 bound strictly to loopback:
docker run -d --name lunaline-mongo \
  -p 127.0.0.1:27017:27017 \
  -v lunaline-mongo-data:/data/db \
  mongo:8
```
*(Do not install unsupported native `mongodb` packages on Kali Rolling; keep MongoDB isolated inside the loopback-bound `lunaline-mongo` Docker container.)*

Key configuration variables in [.env.example](.env.example) (never commit `.env` or secret values):

| Variable | Offline / Default | Purpose |
| :--- | :--- | :--- |
| `APP_ENV`, `TELEPHONY_PROVIDER` | `development`, `mock` | Enables dev CORS/demo reset (`403` in `production`), selects injected `MockTelephonyProvider` |
| `BUSINESS_TIMEZONE`, `RAG_MIN_CONFIDENCE` | `Asia/Kolkata`, `0.22` | Pinned IST parsing/display and FAQ confidence threshold |
| `DATABASE_URL`, `TEST_DATABASE_URL` | `postgresql+psycopg://.../lunaline`, `.../lunaline_test` | Authoritative PostgreSQL runtime & isolated pytest targets |
| `MONGO_URI`, `MONGO_DB_NAME`, `TEST_MONGO_DB_NAME` | `mongodb://127.0.0.1:27017`, `lunaline`, `lunaline_test` | Non-authoritative transcript/extraction/log database |
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL` | `fake`, `gpt-4o-mini`, *unset* | Offline deterministic model by default; optional env swap for `openai_compatible` |
| `LANGSMITH_TRACING`, `LANGSMITH_ENDPOINT`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | `false`, `https://api.smith.langchain.com` (or `https://aws.api.smith.langchain.com`), *unset*, `lunaline-evaluation` | PII-redacted trace export & reviewer share links when configured |
| `CORS_ALLOWED_ORIGINS` | `["http://127.0.0.1:5173", ...]` | Scoped local Vite origins (`5173` / `4173`) |

### 2. Backend Setup, Migrations, Seed & Daily Start
```bash
# Fresh Setup (once):
uv venv --python 3.13 .venv
uv sync --all-groups
.venv/bin/alembic upgrade head
.venv/bin/alembic check
.venv/bin/python scripts/seed.py --reset   # explicit synthetic reset only: 14 customers, 3 techs, 10 pending visits, 4 waitlist

# Daily Run (non-destructive: skips reset if data already exists):
.venv/bin/python scripts/seed.py
curl -sf http://127.0.0.1:8000/health      # once uvicorn starts, confirms 200 OK for both PG + Mongo
.venv/bin/uvicorn lunaline.main:app --host 127.0.0.1 --port 8000
```
*(Scoped synthetic reset via `POST /api/v1/demo/reset` requires explicit confirmation and is disabled with `403` when `APP_ENV=production`. Existing `bookings.service_type` remains immutable when caller issues differ, flagging `service_classification_mismatch` for review, and `start_call` rejects `cancelled` visits and `do_not_call` customers with `409 Conflict`.)*

### 3. Frontend Operations Console Setup & Start
```bash
cd frontend
[ -f .env ] || cp .env.example .env
npm install
npm run lint
npm run build
npm test
npm run dev -- --host 127.0.0.1 --port 5173
```

### 4. Backend Tests, Trace Script & 8 Mandatory Assignment Cases
```bash
.venv/bin/pytest -v
.venv/bin/python scripts/run_langsmith_traces.py --mode fake
```

| # | Scenario | Expected & Verified Outcome |
| :--- | :--- | :--- |
| **1** | **Input `7` (Invalid DTMF)** | Persists `dtmf_key='7'`, retries up to `max_dtmf_retries=2`, then hands off (`invalid_input_retries_exhausted`) without confirming. |
| **2** | **No Answer** | Records `no_answer`, keeps `bookings.status='pending'`, and queues `no_answer_follow_up` handoff (no fictitious confirmation). |
| **3** | **Confirm then Unavailable (`Changed Mind`)** | Clears tentative `confirmed` state back to `pending` (`RULE_CHANGED_MIND_CLEAR`) in EN & HI so stale confirmation never survives. |
| **4** | **Vague Time (`"after lunch, maybe"`)** | Sets `is_time_uncertain=true`, `preferred_window_start=null`, clarifies bounded turns, and escalates (`ambiguous_preferred_time`) without inventing a slot. |
| **5** | **Already-Full Slot Reschedule** | PostgreSQL GiST `excl_bookings_active_technician_time` rejects overlap inside SAVEPOINT; preserves original slot and returns genuinely open IST alternatives. |
| **6** | **Burning Smell Hazard** | Immediately routes `urgent_appliance_hazard` escalation (`urgency='urgent'`) with zero DIY/troubleshooting instructions. |
| **7** | **Unknown Repair Price** | RAG explicitly abstains (`faq_unknown_repair_cost`), avoids leaking the synthetic `₹299` inspection fee, and routes to human specialist. |
| **8** | **Do Not Call Again (`Opt-Out`)** | Sets `customers.do_not_call=true` in EN & HI and rejects subsequent `/api/v1/calls/start` attempts with `409 Conflict` before contacting provider. |

---

## Phase 4 Observability & Dataset Artifacts
- **LangSmith Tracing & Redaction:** [src/lunaline/observability/tracing.py](src/lunaline/observability/tracing.py) + CLI runner [scripts/run_langsmith_traces.py](scripts/run_langsmith_traces.py) (default project: `lunaline-evaluation`). Preserves canonical UUIDs/timestamps/`run_id` while masking phones/emails/DB URIs/secrets pre-upload, and records truthful `llm_provider_mode` (`fake_offline` vs `openai_compatible`).
- **Synthetic Fine-Tuning Examples:** [data/training_examples.jsonl](data/training_examples.jsonl) — 10 bilingual/Hinglish/English structured extraction examples schema-validated against `DetailExtractionOutput` in [tests/unit/test_training_dataset.py](tests/unit/test_training_dataset.py).

---

## Key Phase 3 Endpoints & Examples

- **UI & Demo Controls:**
  - `GET /api/v1/system/status` — non-secret dependency health, active model mode, timezone (`Asia/Kolkata`), LangSmith status
  - `POST /api/v1/calls/{call_id}/end` — safe early termination preserving pending status + human handoff
  - `POST /api/v1/demo/reset` — explicit synthetic-only seed reset (blocked with `403` in `production`)
- **Schedule & Scheduling Decisions:**
  - `GET /api/v1/schedule/tomorrow?target_date=2026-12-29` — grouped by the 3 technicians with UTC + `Asia/Kolkata` (`+05:30`) displays and open slots
  - `POST /api/v1/bookings/{booking_id}/reschedule` — atomic move or original-preserved conflict with genuinely available alternatives
  - `POST /api/v1/schedule/assign-waitlist` — deterministic priority + FIFO waitlist assignment (`status='pending'`, no implied consent)
  - `GET /api/v1/decisions` & `GET /api/v1/waitlist-assignments`
- **Grounded FAQ RAG:**
  - `POST /api/v1/rag/query` — grounded synthetic FAQ retrieval (`faq-hours-01`, `faq-inspection-01`, etc.) or explicit abstention on repair quotes/injections
- **Human Handoffs:**
  - `GET /api/v1/handoffs?status=open`
  - `POST /api/v1/handoffs/{handoff_id}/resolve` — idempotent human resolution (`confirm_visit`, `cancel_visit`, `reschedule_visit`, `manual_follow_up`, `opt_out`)

### Example 1: Tomorrow Schedule & Atomic Reschedule (`curl`)
```bash
curl -s "http://127.0.0.1:8000/api/v1/schedule/tomorrow?target_date=2026-12-29"
curl -s -X POST http://127.0.0.1:8000/api/v1/bookings/1/reschedule \
  -H "Content-Type: application/json" \
  -d '{
    "technician_id": 1,
    "new_start_time": "2026-12-29T05:00:00Z",
    "new_end_time": "2026-12-29T06:00:00Z",
    "idempotency_key": "demo-resched-1"
  }'
```

### Example 2: Grounded FAQ vs. Unknown Repair Cost (`curl`)
```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/rag/query \
  -H "Content-Type: application/json" \
  -d '{"question": "What is the inspection fee?"}'

curl -s -X POST http://127.0.0.1:8000/api/v1/rag/query \
  -H "Content-Type: application/json" \
  -d '{"question": "How much does compressor repair cost?"}'
```

---

## Real Queries for Human-Escalated Cases & Tomorrow Schedule

### PostgreSQL SQL Query — Tomorrow Schedule by Technician (`Asia/Kolkata`)
```sql
SELECT
    t.code AS tech,
    b.booking_ref,
    b.status,
    to_char(b.start_time AT TIME ZONE 'Asia/Kolkata', 'YYYY-MM-DD HH24:MI') AS start_ist,
    to_char(b.end_time AT TIME ZONE 'Asia/Kolkata', 'HH24:MI') AS end_ist,
    b.service_type,
    c.name AS customer
FROM bookings AS b
JOIN technicians AS t ON t.id = b.technician_id
JOIN customers AS c ON c.id = b.customer_id
WHERE b.start_time >= '2026-12-28T18:30:00Z'
  AND b.start_time < '2026-12-29T18:30:00Z'
ORDER BY t.id, b.start_time;
```

### PostgreSQL SQL Query (`human_handoffs` + `bookings` + `customers`)
```sql
SELECT
    h.handoff_ref,
    h.status,
    h.reason_code,
    h.call_id,
    b.booking_ref,
    b.status AS booking_status,
    (b.start_time AT TIME ZONE 'Asia/Kolkata') AS visit_start_ist,
    c.name AS customer_name,
    c.do_not_call,
    h.created_at
FROM human_handoffs AS h
LEFT JOIN bookings AS b ON b.id = h.booking_id
LEFT JOIN customers AS c ON c.id = h.customer_id
WHERE h.status = 'open'
ORDER BY h.created_at DESC, h.id DESC;
```

### MongoDB Query (`agent_logs` + `extracted_payloads` for Escalated Calls)
```javascript
// Correlate escalated/warning decision events in MongoDB by call_id & booking_id
db.agent_logs.find(
  {
    $or: [
      { level: "WARNING" },
      { node: "decision_agent", event: { $in: [
          "RULE_URGENT_HAZARD_ESCALATION",
          "RULE_FAQ_ABSTAIN_HANDOFF",
          "RULE_AMBIGUOUS_TIME_HANDOFF",
          "RULE_NO_ANSWER_PRESERVE",
          "RULE_CHANGED_MIND_CLEAR",
          "RULE_INVALID_INPUT_HANDOFF"
      ] } }
    ]
  },
  { call_id: 1, booking_id: 1, node: 1, event: 1, details: 1, created_at: 1 }
).sort({ created_at: -1 });
```

---

## Limitations & Non-Goals
- **No Real Telephony Calls or Model Training:** `MockTelephonyProvider` simulates DTMF/text turns; [data/training_examples.jsonl](data/training_examples.jsonl) is a validated 10-example synthetic schema dataset only (zero fine-tuning runs performed).
- **Live LLM & Recording Status:** Verification ran cleanly against live PostgreSQL `18.6` (`Asia/Kolkata`), live Docker MongoDB `8.0.40` (`127.0.0.1:27017`, `/health -> 200 OK`), Vitest UI (`5` passed), Chrome Playwright E2E (`0` unexpected console errors, `390x844` mobile parity), and two hosted AWS LangSmith traces (`fake_offline`, `10` spans each). Live `ChatOpenAI` (`LLM_PROVIDER=openai_compatible`) was intentionally skipped (`LLM_PROVIDER=fake`, no paid LLM calls run). The recorded demo video (`artifacts/LunaLine_Demo.mp4`, `176.00s` / `02:56`, `1920x1080` H.264/AAC) stays excluded from Git via `.gitignore` and is attached/shared separately via the submission workflow.

---

## Documentation
- [docs/ARCHITECTURE_DECISIONS.md](docs/ARCHITECTURE_DECISIONS.md) — 16 ADRs, architecture diagram, and dependency ledger
- [docs/INTEGRATION_DESIGN.md](docs/INTEGRATION_DESIGN.md) — One-page conceptual integration architecture & contracts
- [docs/AGENT_FLOW_DIAGRAM.svg](docs/AGENT_FLOW_DIAGRAM.svg) & [docs/AGENT_FLOW_DIAGRAM.md](docs/AGENT_FLOW_DIAGRAM.md) — Standalone multi-agent flow diagram
- [docs/TEST_MATRIX.md](docs/TEST_MATRIX.md) — Complete 8 mandatory assignment scenarios + hardening reliability matrix
- [docs/TRACE_GUIDE.md](docs/TRACE_GUIDE.md) — LangSmith AWS/US setup, field-aware PII redaction, failure tracing, and hosted links
- [docs/DEMO_SCRIPT_3MIN.md](docs/DEMO_SCRIPT_3MIN.md) & [docs/SUBMISSION_CHECKLIST.md](docs/SUBMISSION_CHECKLIST.md) — Recording script & deliverable audit
- [docs/INTERVIEW_TALKING_POINTS.md](docs/INTERVIEW_TALKING_POINTS.md) — 20-minute technical review walkthrough
- [docs/PHASE_5_REPORT.md](docs/PHASE_5_REPORT.md) & [docs/PHASE_4_REPORT.md](docs/PHASE_4_REPORT.md) — Phase completion reports & release hardening summary
