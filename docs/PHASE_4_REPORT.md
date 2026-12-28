# Luna Line — Phase 4 Verification & Observability Report

**Date:** 2026-12-28  
**Scope Completed:** Phase 4 verification reliability hardening, duplicate-free MongoDB replay, PII-safe LangSmith tracing integration, expanded 8-case bilingual test matrix, and validated synthetic JSONL dataset (`data/training_examples.jsonl`).  
**External Gates Remaining BLOCKED:** Live MongoDB daemon/container, live `ChatOpenAI` LLM verification, and live LangSmith cloud trace uploads/share URLs (see Section 5). Phase 5 UI/Stitch/Blender was not started.

---

## 1. File Changes in Phase 4

### New Files
- [tracing.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/observability/tracing.py) & [observability/__init__.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/observability/__init__.py) — LangSmith client factory, `create_anonymizer` PII/secret scrubbing, `trace_span`, `TraceRecorder`, `llm_provider_mode`, and `runs.share.create` sharing helper.
- [run_langsmith_traces.py](file:///home/jiniii/Desktop/LunaLine/scripts/run_langsmith_traces.py) — Reproducible CLI running both Success and Controlled-Failure traces (truthfully distinguishing `--mode fake` vs `--mode live`).
- [training_examples.jsonl](file:///home/jiniii/Desktop/LunaLine/data/training_examples.jsonl) — Exactly 10 distinct synthetic EN/HI/Hinglish examples schema-validated against `DetailExtractionOutput`.
- [test_training_dataset.py](file:///home/jiniii/Desktop/LunaLine/tests/unit/test_training_dataset.py), [test_langsmith_tracing.py](file:///home/jiniii/Desktop/LunaLine/tests/unit/test_langsmith_tracing.py), [test_phase4_mandatory_matrix.py](file:///home/jiniii/Desktop/LunaLine/tests/integration/test_phase4_mandatory_matrix.py), [test_phase4_reliability.py](file:///home/jiniii/Desktop/LunaLine/tests/integration/test_phase4_reliability.py).
- [TEST_MATRIX.md](file:///home/jiniii/Desktop/LunaLine/docs/TEST_MATRIX.md), [TRACE_GUIDE.md](file:///home/jiniii/Desktop/LunaLine/docs/TRACE_GUIDE.md), [PHASE_4_REPORT.md](file:///home/jiniii/Desktop/LunaLine/docs/PHASE_4_REPORT.md).

### Updated Files
- [pyproject.toml](file:///home/jiniii/Desktop/LunaLine/pyproject.toml) (`langsmith>=0.18.0,<1.0.0`), [config.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/config.py), [.env.example](file:///home/jiniii/Desktop/LunaLine/.env.example).
- [mongo_repo.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/repositories/mongo_repo.py) — Unique partial indexes + idempotent `$setOnInsert` upserts on `call_transcripts`, `extracted_payloads` (`turn_index`), and `agent_logs` (`event_key`), plus `query_human_handoff_logs(...)`.
- [call_simulation_service.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/services/call_simulation_service.py) — Multi-turn duplicate-free `sync_pending_to_mongo` replay, automatic reversion of tentative `confirmed` booking on technical model failures (`malformed_model_output`, `model_timeout`, `model_unavailable`), and LangSmith span instrumentation.
- [scheduler_service.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/services/scheduler_service.py), [generator.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/rag/generator.py), [langchain_adapter.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/llm/langchain_adapter.py), [calling_agent.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/agents/calling_agent.py), [dependencies.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/api/dependencies.py), [main.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/main.py), [routes.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/api/routes.py).
- [test_mongo_repo_unit.py](file:///home/jiniii/Desktop/LunaLine/tests/unit/test_mongo_repo_unit.py), [README.md](file:///home/jiniii/Desktop/LunaLine/README.md), [ARCHITECTURE_DECISIONS.md](file:///home/jiniii/Desktop/LunaLine/docs/ARCHITECTURE_DECISIONS.md).

---

## 2. Observed Database, Seed & Query Verification

### Alembic & Non-Destructive Seed
```bash
.venv/bin/alembic upgrade head && .venv/bin/alembic check
.venv/bin/python scripts/seed.py
```
- `alembic check`: `No new upgrade operations detected.`
- `scripts/seed.py`: `Seed verified -> customers=14, technicians=3, bookings=10, waiting_list_customers=4` (all `10` tomorrow bookings `status='pending'`).

### Real PostgreSQL Schedule Query Output (Observed on `lunaline`)
```sql
SELECT t.code AS tech, b.booking_ref, b.status,
       to_char(b.start_time AT TIME ZONE 'Asia/Kolkata', 'YYYY-MM-DD HH24:MI') AS start_ist,
       to_char(b.end_time AT TIME ZONE 'Asia/Kolkata', 'HH24:MI') AS end_ist,
       b.service_type, c.name AS customer
FROM bookings b
JOIN technicians t ON t.id = b.technician_id
JOIN customers c ON c.id = b.customer_id
WHERE b.start_time >= '2026-12-28T18:30:00Z' AND b.start_time < '2026-12-29T18:30:00Z'
ORDER BY t.id, b.start_time;
```
```
  tech   | booking_ref | status  |    start_ist     | end_ist |        service_type        |    customer     
---------+-------------+---------+------------------+---------+----------------------------+-----------------
 tech-01 | BK-1001     | pending | 2026-12-29 09:00 | 10:00   | Washing Machine Service    | Alice Mercer
 tech-01 | BK-1002     | pending | 2026-12-29 10:30 | 11:30   | Dryer Diagnostic           | Aarav Sharma
 tech-01 | BK-1003     | pending | 2026-12-29 13:00 | 14:00   | Washer Drain Inspection    | Clara Osei
 tech-01 | BK-1004     | pending | 2026-12-29 14:30 | 15:30   | Spin Cycle Repair          | Rohan Verma
 tech-02 | BK-1005     | pending | 2026-12-29 09:30 | 10:30   | Refrigerator Cooling Check | Elena Rostova
 tech-02 | BK-1006     | pending | 2026-12-29 11:00 | 12:00   | Freezer Seal Maintenance   | Farid Hassan
 tech-02 | BK-1007     | pending | 2026-12-29 14:00 | 15:00   | AC Compressor Check        | Meera Joshi
 tech-03 | BK-1008     | pending | 2026-12-29 09:00 | 10:00   | Dishwasher Leak Inspection | Henry Walsh
 tech-03 | BK-1009     | pending | 2026-12-29 11:30 | 12:30   | Microwave Heating Check    | Neha Kapoor
 tech-03 | BK-1010     | pending | 2026-12-29 15:30 | 16:30   | Induction Cooktop Service  | Jonas Lindqvist
(10 rows)
```

### MongoDB Query for Human-Handoff Cases (Verified in Unit/In-Mem Tests; Live Execution BLOCKED)
```javascript
db.agent_logs.find(
  { level: "WARNING" },
  { call_id: 1, booking_id: 1, node: 1, event: 1, details: 1, created_at: 1 }
).sort({ created_at: 1 });
```
- Verified via `MongoRepository.query_human_handoff_logs(...)` in [test_phase4_reliability.py](file:///home/jiniii/Desktop/LunaLine/tests/integration/test_phase4_reliability.py); live `mongod` output awaits host MongoDB installation.

---

## 3. Summary of Test Results & Service Integrity

- **Suite total (`pytest -v`):** **`49 passed, 0 failed, 2 skipped`** (51 collected items).
- **Live PostgreSQL Integration:** `22 passed` (concurrency races, GiST raw SQL checks, scheduler/waitlist/reschedule races, Phase 2–4 bilingual 8-case workflows, outage/recovery & duplicate-free replay, `/health` `503` vs `200`).
- **Offline Unit Tests (`Fake*` / mocked HTTP transport):** `27 passed` (LangSmith redaction/spans/share, 10 JSONL dataset records, IST vs Dublin TZ parity, RAG grounding/abstention/injection, agents, contracts, telephony DI, Mongo repo dedup contract).
- **Live MongoDB Tests:** **`2 skipped`** (`test_live_mongodb_transcripts_payloads_and_logs`, `test_live_mongodb_and_postgres_call_correlation` in [test_mongodb_integration.py](file:///home/jiniii/Desktop/LunaLine/tests/integration/test_mongodb_integration.py)) — MongoDB is unreachable at `localhost:27017` because neither `mongod` nor `docker` is installed on the host.
- **Live LLM Status:** **BLOCKED** — Tests used deterministic `FakeStructuredChatModel` & `FakeFaqGroundedChatModel`. `ChatOpenAI` JSON schemas (`DetailExtractionOutput` 20 props, `_GroundedLLMOutput` 4 props) passed offline OpenAI strict schema validation, but no live calls were made without an authorized `LLM_API_KEY`.
- **LangSmith Status:** **Live upload BLOCKED** — Instrumented with `langsmith 0.18.3`, PII redaction, and verified offline via `run_langsmith_traces.py --mode fake` (10 spans on success, 10 spans with explicit error span on injected malformed JSON) + mocked `requests.Session`; live `lunaline-evaluation` upload awaits `LANGSMITH_API_KEY`.

---

## 4. Technical Review Checklist (20-Minute Walkthrough)

- [x] **Database Roles:** PostgreSQL holds authoritative `customers`, `technicians`, `bookings`, `waiting_list_customers`, `call_responses`, `call_turn_records`, `scheduling_decisions`, `waitlist_assignments`, `human_handoffs`. MongoDB stores non-authoritative `call_transcripts`, `extracted_payloads`, `agent_logs` only (never booking availability).
- [x] **Constraints & Concurrency:** `btree_gist` exclusion (`excl_bookings_active_technician_time`) over active statuses `('confirmed', 'pending')`, `CHECK (end_time > start_time)`, technician/booking `SELECT ... FOR UPDATE`, nested SAVEPOINTs for conflict recovery, and unique `waitlist_assignments(waitlist_id, released_booking_id)` prevent double-booking even on raw SQL bypass.
- [x] **Deterministic Scheduling & Timezones:** `SchedulerService` + `decision_agent_node` execute rule-based IST/UTC scheduling (`Asia/Kolkata` independent of OS `TZ`), atomic rescheduling, and priority/FIFO waitlist assignment (`status='pending'`) without LLM guesswork.
- [x] **Dependency Injection:** `TelephonyProvider`, `DetailExtractorProtocol`, `FaqAnswerGeneratorProtocol`, and optional `langsmith.Client` inject cleanly via FastAPI DI (`MockTelephonyProvider` + `Fake*` offline; env-only swap to real providers).
- [x] **LangGraph Routing:** Typed `CallGraphState` connects `Calling -> Detail -> RAG -> Decision -> Terminal/Handoff` with bounded DTMF retries (`2`), bounded clarifications (`3`), FAQ return-to-prior-stage without corrupting intent, and persisted human handoffs resolved idempotently.
- [x] **RAG Confidence & Abstention:** `SyntheticFaqRetriever(BaseRetriever)` separates scoring (`rag_min_confidence=0.22`) and sanitization from `LangChainFaqAnswerGenerator`, returning source citations for known policies (`₹299` synthetic inspection fee) while strictly abstaining on unknown repair prices or prompt injections.
- [x] **Retry, Idempotency & Cross-DB Consistency:** Unique DB keys (`call_attempt_id`, `(call_id, idempotency_key)`, `(call_id, turn_index)`, `resolution_idempotency_key`) plus MongoDB `$setOnInsert` upserts (`(call_id, turn_index)`, `(call_id, event_key)`) prevent duplicate turns, bookings, or log events. No cross-DB XA transaction exists: `mongo_sync_status` + `/health` `503` + `postgres_fallback` + `sync-mongo` replay handle outages explicitly.
- [ ] **Remaining External Gates (Honest Gaps):** Live MongoDB run (`2 skipped`), live `ChatOpenAI` call (`LLM_API_KEY` missing), and live LangSmith shareable URLs (`LANGSMITH_API_KEY` missing).

---

## 5. Prioritized Remaining Blockers & Exact Commands

1. **P1 — Local MongoDB Server Missing (`mongod` / `docker` not installed; `sudo` requires user password):**
   - Kali Linux (`kali-rolling`) includes official `mongodb` (`1:7.0.14-0kali3` / `mongodb-server`):
     ```bash
     sudo apt update && sudo apt install -y mongodb
     sudo systemctl enable --now mongodb || sudo systemctl enable --now mongod
     ```
     *(Alternative with Docker Compose `mongo:8.0`, without auto-modifying user groups:)*
     ```bash
     sudo apt update && sudo apt install -y docker.io docker-compose-v2
     sudo docker compose up -d mongo
     ```
   - Verify health returns `200` and execute the 2 skipped Mongo integration tests:
     ```bash
     .venv/bin/pytest -v
     ```
2. **P2 — LangSmith Live Trace Upload & Verification (`LANGSMITH_API_KEY` unset):**
   - Export credentials in `.env` (`LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY=...`, `LANGSMITH_PROJECT=lunaline-evaluation`), then generate synthetic traces (add `--share` only when ready to create public review URLs):
     ```bash
     .venv/bin/python scripts/run_langsmith_traces.py --mode fake --share
     ```
3. **P3 — Live OpenAI-Compatible Model Verification (`LLM_API_KEY` unset):**
   - Set `LLM_PROVIDER=openai_compatible`, `LLM_MODEL=...`, and `LLM_API_KEY=...` in `.env` cleanly to run bounded real-model extraction + FAQ trace smoke tests.

