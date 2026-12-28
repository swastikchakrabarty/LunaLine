# Luna Line — Phase 3 Implementation & Verification Report

**Date:** 2026-12-28  
**Scope Completed:** Phase 2 timezone gap fixes (`Asia/Kolkata` -> UTC persistence + IST display) + Phase 3 full LangGraph orchestration (`Calling -> Detail -> RAG -> Decision`), deterministic scheduling/waitlist/handoff engine, and source-indexed synthetic FAQ RAG.  
**Excluded (Future Phases):** Phase 4 LangSmith tracing/evals (no manufactured LangSmith traces), Phase 5 UI / Stitch / Blender.

---

## 1. Phase 2 Gap Fixes & Phase 3 File Changes

### New Files
- [time_utils.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/time_utils.py) — OS-independent `Asia/Kolkata` / UTC conversions and business-day bounds
- [synthetic_faq_v1.json](file:///home/jiniii/Desktop/LunaLine/src/lunaline/rag/data/synthetic_faq_v1.json) — Versioned (`2026.1-synthetic`) synthetic FAQ & sample inspection fee KB (explicitly not real Shramii pricing)
- [retriever.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/rag/retriever.py) — `SyntheticFaqRetriever(BaseRetriever)` with bilingual scoring and prompt-injection sanitization
- [generator.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/rag/generator.py) — Separate `LangChainFaqAnswerGenerator` (`FaqAnswerGeneratorProtocol`) enforcing citation grounding, repair-quote abstention, and failure handoff
- [rag_agent.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/agents/rag_agent.py) — LangGraph `rag_faq` node returning answered queries to `prior_stage` or escalating abstentions to `decision_agent`
- [decision_agent.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/agents/decision_agent.py) — Deterministic `decision_agent_node` emitting `rule_code`, `decision_type`, and one-line `reason` (zero LLM slot invention)
- [scheduler_service.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/services/scheduler_service.py) — Deterministic day schedule, atomic SAVEPOINT rescheduling, priority/FIFO waitlist assignment, and idempotent human handoff resolution
- [20261228_0003_phase3_decision_rag_handoff.py](file:///home/jiniii/Desktop/LunaLine/alembic/versions/20261228_0003_phase3_decision_rag_handoff.py) — Non-destructive migration adding `scheduling_decisions`, `waitlist_assignments`, and `human_handoffs`
- [test_timezone_and_rag.py](file:///home/jiniii/Desktop/LunaLine/tests/unit/test_timezone_and_rag.py), [test_phase3_scheduler.py](file:///home/jiniii/Desktop/LunaLine/tests/integration/test_phase3_scheduler.py), [test_phase3_mandatory_matrix.py](file:///home/jiniii/Desktop/LunaLine/tests/integration/test_phase3_mandatory_matrix.py)

### Updated Files
- [config.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/config.py), [.env.example](file:///home/jiniii/Desktop/LunaLine/.env.example) (`BUSINESS_TIMEZONE=Asia/Kolkata`, `RAG_MIN_CONFIDENCE=0.22`)
- [postgres.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/models/postgres.py), [postgres_repo.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/repositories/postgres_repo.py), [seed.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/db/seed.py), [scripts/seed.py](file:///home/jiniii/Desktop/LunaLine/scripts/seed.py)
- [domain.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/contracts/domain.py), [graph_state.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/contracts/graph_state.py)
- [langchain_adapter.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/llm/langchain_adapter.py), [calling_agent.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/agents/calling_agent.py), [detail_agent.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/agents/detail_agent.py), [graph.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/agents/graph.py)
- [call_simulation_service.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/services/call_simulation_service.py), [dependencies.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/api/dependencies.py), [main.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/main.py), [routes.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/api/routes.py)
- [README.md](file:///home/jiniii/Desktop/LunaLine/README.md), [ARCHITECTURE_DECISIONS.md](file:///home/jiniii/Desktop/LunaLine/docs/ARCHITECTURE_DECISIONS.md), and existing unit/integration tests updated for `Asia/Kolkata` alignment and `decision_agent` log checks.

---

## 2. Migration, Seed, and Live Query Evidence

### Migrations & Seed Counts
```bash
.venv/bin/alembic upgrade head && .venv/bin/alembic check
.venv/bin/python scripts/seed.py --reset
```
Observed output:
- `No new upgrade operations detected.` on both `lunaline` and `lunaline_test`.
- `Seed verified -> customers=14, technicians=3, bookings=10, waiting_list_customers=4`
- All 10 bookings on `2026-12-29` in `Asia/Kolkata` (`09:00–16:30 IST`, persisted as UTC `03:30Z–11:00Z`) with `status='pending'`.

### Observed Successful & Failed/Escalated Flows (Live Uvicorn + PostgreSQL 18.6)
1. **Successful Confirmation (`10–11 AM IST` -> `04:30Z–05:30Z`):**
   ```json
   {
     "booking_status": "confirmed",
     "outcome": "confirmed_with_details",
     "preferred_window_start_utc": "2026-12-29T04:30:00Z",
     "preferred_window_end_utc": "2026-12-29T05:30:00Z",
     "decision_rule": "RULE_CONFIRMED_SLOT"
   }
   ```
2. **Failed/Escalated Unknown Repair Cost (`faq_unknown_repair_cost`):**
   ```json
   {
     "outcome": "faq_handoff",
     "requires_human_handoff": true,
     "handoff_reason": "faq_unknown_repair_cost",
     "reply": "I don't have that information for actual repair or spare-part costs, and I cannot estimate repair quotes. I am escalating this to a human specialist."
   }
   ```
3. **Tomorrow Schedule Summary (`GET /api/v1/schedule/tomorrow?target_date=2026-12-29`):**
   ```json
   {
     "target_date": "2026-12-29",
     "business_timezone": "Asia/Kolkata",
     "total_active_visits": 10,
     "tech1_first_visit_ist": "2026-12-29T09:00:00+05:30"
   }
   ```

### Real PostgreSQL Query for Human-Escalated Cases (Observed Output)
```sql
SELECT h.handoff_ref, h.status, h.reason_code, b.booking_ref,
       b.status AS booking_status,
       (b.start_time AT TIME ZONE 'Asia/Kolkata') AS visit_start_ist,
       c.name AS customer_name
FROM human_handoffs AS h
LEFT JOIN bookings AS b ON b.id = h.booking_id
LEFT JOIN customers AS c ON c.id = h.customer_id
WHERE h.status = 'open'
ORDER BY h.id DESC;
```
Observed row:
`HND-44D03AFD38 | open | faq_unknown_repair_cost | BK-1006 | confirmed | 2026-12-29 11:00:00 | Farid Hassan`

### MongoDB Query for Human-Escalated Decision/Agent Events (Correlated by `call_id` / `booking_id`)
```javascript
db.agent_logs.find(
  { level: "WARNING", node: { $in: ["decision_agent", "detail_agent", "rag_faq", "calling_agent"] } },
  { call_id: 1, booking_id: 1, node: 1, event: 1, details: 1, created_at: 1 }
).sort({ created_at: -1 });
```
*(Note: MongoDB server is not installed on this host, so this query is verified at the repository/unit level and awaits live `mongod` execution.)*

### Trace-Ready State & Events (Pre-Phase 4 LangSmith)
- `CallGraphState` captures `call_id`, `run_id`, `call_attempt_id`, `decision_rule_code`, `decision_type`, `decision_reason`, `rag_citations`, and ordered `AgentTraceEvent(node, route, status, detail, timestamp)` entries persisted to PostgreSQL `call_turn_records`/`scheduling_decisions` and mapped to MongoDB `agent_logs`. No LangSmith traces were manufactured.

---

## 3. Test Matrix Results (`.venv/bin/pytest -v`)

- **40 passed, 0 failed, 2 skipped** (42 collected items):
  - **Phase 1 regressions (14/14 passed):** domain contracts, mock telephony DI, Mongo schema/repo unit checks, seed/health endpoints, and all 5 PostgreSQL concurrency/raw-SQL/cancellation tests.
  - **Phase 2 regressions (15/15 passed):** calling/detail flows, English/Hindi/Roman Hindi extraction, invalid keys, `no_answer`, changed mind, opt-out blocking, malformed/timeout/unavailable model handling, degraded MongoDB fallback & replay.
  - **Phase 3 tests (11/11 passed):**
    - [test_timezone_and_rag.py](file:///home/jiniii/Desktop/LunaLine/tests/unit/test_timezone_and_rag.py) (5 passed): `TZ=Europe/Dublin` vs `TZ=Asia/Kolkata` identical `04:30Z–05:30Z` conversion, explicit user TZ & DST stability, invalid date (`Feb 30`) rejection, English/Hindi RAG known answers + `₹299` inspection vs repair-cost abstention, prompt injection/untrusted KB/retrieval & model failure, mid-call FAQ returning to `detail_collection` without corrupting intent.
    - [test_phase3_scheduler.py](file:///home/jiniii/Desktop/LunaLine/tests/integration/test_phase3_scheduler.py) (5 passed): IST tomorrow schedule, atomic move + full-slot conflict preserving original with valid alternatives + idempotent replay, priority/FIFO waitlist fill (`status='pending'`) without double-consumption, 6-worker concurrent waitlist assignment race, 4-worker concurrent reschedule race + raw SQL GiST bypass rejection, idempotent human handoff resolution.
    - [test_phase3_mandatory_matrix.py](file:///home/jiniii/Desktop/LunaLine/tests/integration/test_phase3_mandatory_matrix.py) (1 passed): all 8 mandatory assignment cases executed end-to-end against real PostgreSQL with full `human_handoffs` and `scheduling_decisions` assertions.
  - **Skipped (`2 skipped`):** `test_live_mongodb_transcripts_payloads_and_logs` and `test_live_mongodb_and_postgres_call_correlation` in [test_mongodb_integration.py](file:///home/jiniii/Desktop/LunaLine/tests/integration/test_mongodb_integration.py) — `MongoDB unreachable at mongodb://localhost:27017 (mongod/docker not running in this environment)`.

---

## 4. Blockers & Exact Next Actions

1. **MongoDB / Docker Blockers (unchanged from Phase 2):** `docker` and `mongod` are not installed on this Kali host and `sudo` requires password approval.
   - Install MongoDB (`sudo apt update && sudo apt install -y mongodb && sudo systemctl enable --now mongodb`) or Docker (`sudo apt update && sudo apt install -y docker.io docker-compose-v2 && docker compose up -d mongo`), then re-run `.venv/bin/pytest -v` to execute the 2 skipped live MongoDB tests.
2. **Live LLM Adapter Verification:** Offline tests use `LLM_PROVIDER=fake`. When authorized with an `LLM_API_KEY`, run with `LLM_PROVIDER=openai_compatible`.
3. **Next Project Phase (Phase 4):** LangSmith tracing/evaluations over the trace-ready `CallGraphState` and `AgentTraceEvent` contract once MongoDB and live model runs are enabled.

