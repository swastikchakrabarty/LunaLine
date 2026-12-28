# Luna Line — Phase 1 Gap Resolution & Phase 2 Verification Report

**Date:** 2026-12-28  
**Scope Completed:** Phase 1 schema/seed gap resolution + Phase 2 Calling Agent & Detail Agent (`Calling -> Detail -> Terminal/Handoff` partial graph).  
**Excluded (Future Phases):** Phase 3 Decision Agent / scheduling optimizer / FAQ RAG retrieval, LangSmith, Phase 5 UI / Stitch / Blender.

---

## 1. Phase 1 Gap Fixes Applied

- **Non-Destructive Schema Migration ([20261228_0002_customers_and_call_responses.py](file:///home/jiniii/Desktop/LunaLine/alembic/versions/20261228_0002_customers_and_call_responses.py)):**
  - Added `customers` (`customer_ref`, `name`, `phone`, `preferred_language`, `address_landmark`, `do_not_call`, `opted_out_at`, `opt_out_reason`).
  - Non-destructively backfilled and attached `NOT NULL` foreign keys (`customer_id -> customers.id`, `ON DELETE RESTRICT`) on `bookings` (explicitly modeling Visits & Final Schedule) and `waiting_list_customers`.
  - Added `call_responses` (linking `booking_id` and `customer_id`, unique `call_id` and `call_attempt_id`, `run_id`, structured extraction columns, `urgency`, `requires_human_handoff`, `opt_out_recorded`, `mongo_sync_status`, `mongo_sync_error`) and `call_turn_records` (ordered `(call_id, turn_index)` and idempotent `(call_id, idempotency_key)`).
  - Preserved `0001_phase1_schema` safeguards untouched: `btree_gist` exclusion constraint `excl_bookings_active_technician_time`, `ck_bookings_valid_time_range`, `ck_bookings_valid_status`, `FOR UPDATE` technician/booking locks, and raw SQL/concurrency tests.
- **Seed Correction ([seed.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/db/seed.py)):**
  - Deterministically and idempotently seeds **14 customers**, **3 technicians**, **10 initial active tomorrow bookings awaiting confirmation (`status='pending'`)**, and **4 waiting-list customers** (`status='waiting'`), with zero prematurely cancelled initial visits.

---

## 2. Phase 2 Capabilities Implemented

- **Calling Agent ([calling_agent.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/agents/calling_agent.py)):**
  - Natural English, Devanagari Hindi, and Roman Hindi confirmation prompts (`"Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule."` / `"कल की विज़िट कन्फ़र्म करने के लिए 1 दबाएँ..."`).
  - `1` -> confirms visit tentatively and routes to Detail Agent; `2` -> cancels safely via `BookingService.cancel_booking_in_tx` and frees slot; `3` -> records reschedule request and routes to Detail Agent without booking a premature new slot.
  - Bounded invalid-key retries (`max_dtmf_retries=2`, persisting keys like `7`), explicit `no_answer` handling without fictitious confirmation, ambiguous input rejection, and English/Hindi opt-out (`customers.do_not_call=true`, blocking subsequent automated calls).
  - Changed-mind detection (`"Actually, I will not be home"`) clears tentative confirmation back to `pending` and records `changed_mind`.
- **Detail Agent & LangChain Structured Output ([detail_agent.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/agents/detail_agent.py), [langchain_adapter.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/llm/langchain_adapter.py)):**
  - Collects `appliance_issue`, `address_landmark`, and `preferred_time` incrementally across English, Devanagari Hindi, and Roman Hindi using `ChatPromptTemplate` + schema-constrained `DetailExtractionOutput` behind `DetailExtractorProtocol`.
  - Enforces strict JSON validation on `FakeStructuredChatModel` (fixing LangChain `PydanticOutputParser` partial-JSON `{}` fallback on truncated inputs like `"{not valid json"`).
  - Preserves vague times (e.g., `"after lunch, maybe"`) as uncertain (`preferred_window_start=null`, `is_time_uncertain=true`) and hands off after bounded clarifications (`max_detail_clarifications=3`).
  - Escalates urgent hazards (`"burning smell"`) immediately to human review without DIY troubleshooting/safety advice; routes unknown repair cost / FAQ questions to Phase 3 RAG/human handoff without guessing prices.
- **Partial Graph & Idempotent API ([graph.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/agents/graph.py), [call_simulation_service.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/services/call_simulation_service.py), [routes.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/api/routes.py)):**
  - Compiles `StateGraph(CallGraphState)` connecting `Calling -> Detail -> Terminal/Handoff`.
  - Exposes `/api/v1/calls/start`, `/api/v1/calls/{call_id}/respond`, `/api/v1/calls/{call_id}`, `/api/v1/calls/{call_id}/sync-mongo`, `/api/v1/calls/simulate-scenario`, `/api/v1/customers`, and `/api/v1/call-responses`.
  - Tracks `mongo_sync_status` explicitly, surfaces `degraded` (or `503` when `require_mongo=true`) during MongoDB outages, serves `GET /api/v1/calls/{call_id}` via `postgres_fallback`, and supports replay via `sync-mongo`.

---

## 3. Observed Commands, Test Counts, and Verification Results

### Migrations & Seed Verification
```bash
DATABASE_URL="postgresql+psycopg://lunaline:lunaline@localhost:5432/lunaline_test" .venv/bin/alembic downgrade 0001_phase1_schema
DATABASE_URL="postgresql+psycopg://lunaline:lunaline@localhost:5432/lunaline_test" .venv/bin/alembic upgrade head
DATABASE_URL="postgresql+psycopg://lunaline:lunaline@localhost:5432/lunaline_test" .venv/bin/alembic check
.venv/bin/alembic upgrade head
.venv/bin/alembic check
.venv/bin/python scripts/seed.py
```
Observed output:
- `No new upgrade operations detected.` on both `lunaline` and `lunaline_test`.
- `Seed verified -> customers=14, technicians=3, bookings=10, waiting_list_customers=4`
- `psql` check: `status=pending, count=10`; `customers=14`, `technicians=3`, `bookings=10`, `waiting_list=4`.

### Pytest Results (`.venv/bin/pytest -v`)
- **29 passed, 0 failed, 2 skipped** (total 31 collected items):
  - **14/14 Phase 1 tests** (unit contracts, mock telephony, Mongo unit guards, seed/health, and all 5 PostgreSQL concurrency & cancellation/rebooking race tests) **PASSED**.
  - **15/15 new Phase 2 unit + PostgreSQL integration tests** **PASSED** (English/Hindi/Roman Hindi extraction, incremental follow-up, confirm -> 3 fields, cancel -> slot release, reschedule pending preservation, changed mind clearing confirmation, invalid key bounded retries, `no_answer`, vague time handoff, burning smell escalation, unknown repair cost FAQ handoff, Hindi opt-out blocking future calls, malformed JSON / timeout / unavailable model / missing `LLM_API_KEY`, missing MongoDB `503` + `degraded` + `sync-mongo` replay, and duplicate/replayed `call_attempt_id` + `idempotency_key`).
  - **2 skipped (`@pytest.mark.mongo`):**
    1. `tests/integration/test_mongodb_integration.py::test_live_mongodb_transcripts_payloads_and_logs`
    2. `tests/integration/test_mongodb_integration.py::test_live_mongodb_and_postgres_call_correlation`
    - **Reason:** `MongoDB unreachable at mongodb://localhost:27017 (mongod/docker not running in this environment)`.

### Live Uvicorn API Probe Outputs (Local PostgreSQL 18.6, MongoDB Unreachable)
- `GET /health` -> `503`: `status="degraded"`, `postgres={"ok": true, "detail": "reachable"}`, `mongo={"ok": false, "detail": "... Connection refused ..."}`
- **Call 1 (Successful details):** `POST /api/v1/calls/start` -> `1` -> `"Washing machine is not draining, near Apollo Pharmacy, 10 am to 11 am"`:
  - `booking_status="confirmed"`, `outcome="confirmed_with_details"`, `appliance_issue="Washing machine is not draining"`, `address_landmark="near Apollo Pharmacy"`, `preferred_window_start="2026-12-29T10:00:00Z"`, `preferred_window_end="2026-12-29T11:00:00Z"`, `status="degraded"`, `persistence.mongo_sync_status="failed"`
- **Call 2 (Ambiguous vague time handoff):** `POST /api/v1/calls/simulate-scenario` with `"Dishwasher leaking near River Road, after lunch, maybe"`:
  - `outcome="human_handoff"`, `is_time_uncertain=true`, `preferred_window_start=null`, `requires_human_handoff=true`, `handoff_reason="ambiguous_preferred_time"`, `transcript_source="postgres_fallback"`

---

## 4. Model Provider & Database Limitations (Blockers & Exact Commands)

1. **LLM Provider Limitation:**
   - Offline tests and live API smoke runs used `LLM_PROVIDER=fake` (`FakeStructuredChatModel`).
   - Live OpenAI-compatible calls (`LLM_PROVIDER=openai_compatible` via `ChatOpenAI`) were **not** executed because no `LLM_API_KEY` was supplied and no paid API calls should be incurred without authorization.
2. **MongoDB & Docker Availability on Kali Linux Host:**
   - Neither `docker` nor `mongod` is installed on this machine (`sudo` requires a password, so no privileged system installation was performed).
   - PostgreSQL 18.6 was run locally via user-space `/usr/lib/postgresql/18/bin/pg_ctl` on `127.0.0.1:5432`.
   - **To install official compatible local packages on this Kali host (requires user `sudo` approval):**
     - **Option A — Local MongoDB daemon (`1:7.0.14-0kali3` available in `kali-rolling/non-free`):**
       ```bash
       sudo apt update && sudo apt install -y mongodb
       sudo systemctl enable --now mongodb
       ```
     - **Option B — Docker + Compose (`docker.io 28.5.2+dfsg4-5` available in `kali-rolling/main`):**
       ```bash
       sudo apt update && sudo apt install -y docker.io docker-compose-v2
       sudo usermod -aG docker "$USER"
       # Log out and back in (or run: newgrp docker), then start MongoDB:
       docker compose up -d mongo
       ```
   - **Re-run once MongoDB is running on `localhost:27017`:**
     ```bash
     .venv/bin/pytest -v
     ```

