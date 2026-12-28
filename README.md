# Luna Line — Automated Appointment Confirmation, Scheduling & Grounded FAQ Platform

Luna Line is an AI-assisted service-visit confirmation, detail-intake, deterministic scheduling, and grounded FAQ platform built with **FastAPI**, **PostgreSQL**, **MongoDB**, **SQLAlchemy/Alembic**, **LangGraph**, **LangChain**, **LangSmith**, and a **React + Vite + TypeScript** Operations Console designed with **Stitch MCP** and framed with an original low-poly **Blender** handset asset.

- **Current Scope:** Phases 1–5 implemented (**Calling → Detail → RAG → Decision LangGraph**, atomic PostgreSQL scheduling/waitlist/handoffs, grounded synthetic FAQ RAG, idempotent MongoDB upserts, PII-redacted LangSmith instrumentation, 10 validated JSONL examples, 1-page integration design, agent diagram, and live React simulator UI).
- **Truthful External Gates:** Core backend & UI workflows run live against PostgreSQL 18.6; **live MongoDB (`mongod`/`docker` absent on host)**, **live `ChatOpenAI` model calls (`LLM_API_KEY` unset)**, and **live LangSmith cloud uploads (`LANGSMITH_API_KEY` unset)** remain **BLOCKED** pending host package install and credentials.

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

## Quick Start (Fresh Setup)

### 1. Environment & Databases
```bash
cp .env.example .env
# Start PostgreSQL & MongoDB cleanly via Docker Compose (when Docker is installed):
docker compose up -d postgres mongo
```
*(In `offline` / evaluation defaults: `TELEPHONY_PROVIDER=mock`, `LLM_PROVIDER=fake`, `LANGSMITH_TRACING=false`. To enable live services later, set `LLM_PROVIDER=openai_compatible` + `LLM_API_KEY=...` and `LANGSMITH_TRACING=true` + `LANGSMITH_API_KEY=...` in `.env` cleanly without committing keys.)*

### 2. Backend Setup, Migrations, Seed & Start
```bash
uv venv --python 3.13 .venv
uv sync --all-groups
.venv/bin/alembic upgrade head
.venv/bin/alembic check
.venv/bin/python scripts/seed.py --reset   # deterministic synthetic seed: 14 customers, 3 techs, 10 pending visits, 4 waitlist
.venv/bin/uvicorn lunaline.main:app --host 127.0.0.1 --port 8000
```
*(Note: `scripts/seed.py` without `--reset` is non-destructive and skips reset if already seeded. Scoped API demo reset via `POST /api/v1/demo/reset` is disabled automatically when `APP_ENV=production`.)*

### 3. Frontend Operations Console Setup & Start
```bash
cd frontend
cp .env.example .env
npm install
npm run lint
npm run build
npm test
npm run dev   # serves console at http://127.0.0.1:5173 proxying /api & /health to FastAPI
```

### 4. Backend Tests & Trace Script
```bash
.venv/bin/pytest -v
.venv/bin/python scripts/run_langsmith_traces.py --mode fake
```

---

## Phase 4 Observability & Dataset Artifacts
- **LangSmith Tracing & Redaction:** [tracing.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/observability/tracing.py) + CLI runner [run_langsmith_traces.py](file:///home/jiniii/Desktop/LunaLine/scripts/run_langsmith_traces.py) (default project: `lunaline-evaluation`). Masks phones/emails/DB URIs/secrets pre-upload and records truthful `llm_provider_mode` (`fake_offline` vs `openai_compatible`).
- **Synthetic Fine-Tuning Examples:** [training_examples.jsonl](file:///home/jiniii/Desktop/LunaLine/data/training_examples.jsonl) — 10 bilingual/Hinglish/English structured extraction examples schema-validated against `DetailExtractionOutput` in [test_training_dataset.py](file:///home/jiniii/Desktop/LunaLine/tests/unit/test_training_dataset.py).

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
- **No Real Telephony Calls or Model Training:** `MockTelephonyProvider` simulates DTMF/text turns; [training_examples.jsonl](file:///home/jiniii/Desktop/LunaLine/data/training_examples.jsonl) is a validated 10-example synthetic schema dataset only (zero fine-tuning runs performed).
- **Truthful Local Environment Gaps:** Host lacks installed `mongod`/`docker` binaries (2 live Mongo integration tests skipped) and live `LANGSMITH_API_KEY`/`LLM_API_KEY` credentials. Core verification ran against real PostgreSQL `18.6` (`Asia/Kolkata`), React/Vitest, and live Chrome DevTools E2E against the FastAPI backend.

---

## Documentation
- [docs/ARCHITECTURE_DECISIONS.md](file:///home/jiniii/Desktop/LunaLine/docs/ARCHITECTURE_DECISIONS.md) — 16 ADRs, architecture diagram, and dependency ledger
- [docs/INTEGRATION_DESIGN.md](file:///home/jiniii/Desktop/LunaLine/docs/INTEGRATION_DESIGN.md) — One-page conceptual integration architecture & contracts
- [docs/AGENT_FLOW_DIAGRAM.svg](file:///home/jiniii/Desktop/LunaLine/docs/AGENT_FLOW_DIAGRAM.svg) & [AGENT_FLOW_DIAGRAM.md](file:///home/jiniii/Desktop/LunaLine/docs/AGENT_FLOW_DIAGRAM.md) — Standalone multi-agent flow diagram
- [docs/TEST_MATRIX.md](file:///home/jiniii/Desktop/LunaLine/docs/TEST_MATRIX.md) — Complete 8 mandatory assignment scenarios + reliability matrix
- [docs/TRACE_GUIDE.md](file:///home/jiniii/Desktop/LunaLine/docs/TRACE_GUIDE.md) — LangSmith setup, PII redaction, failure tracing, and share guide
- [docs/DEMO_SCRIPT_3MIN.md](file:///home/jiniii/Desktop/LunaLine/docs/DEMO_SCRIPT_3MIN.md) & [docs/SUBMISSION_CHECKLIST.md](file:///home/jiniii/Desktop/LunaLine/docs/SUBMISSION_CHECKLIST.md) — Recording script & deliverable audit
- [docs/INTERVIEW_TALKING_POINTS.md](file:///home/jiniii/Desktop/LunaLine/docs/INTERVIEW_TALKING_POINTS.md) — 20-minute technical review walkthrough
- [docs/PHASE_5_REPORT.md](file:///home/jiniii/Desktop/LunaLine/docs/PHASE_5_REPORT.md) & [docs/PHASE_4_REPORT.md](file:///home/jiniii/Desktop/LunaLine/docs/PHASE_4_REPORT.md) — Phase completion reports & blockers
