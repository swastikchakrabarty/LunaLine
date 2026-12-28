# Luna Line — 20-Minute Technical Review Talking Points

Use this reference to walk reviewers smoothly through implemented engineering decisions, rejected alternatives, and honest boundaries between MVP simulation and hypothetical production scaling.

---

## 1. Dual-Database Architecture & Ownership (ADR-01, ADR-02)
- **PostgreSQL (Authoritative):** Holds `customers` (including `do_not_call`), `technicians`, `bookings`, `waiting_list_customers`, `call_responses`, `call_turn_records`, `scheduling_decisions`, `waitlist_assignments`, and `human_handoffs`. Chosen over SQLite (single-writer lock), MySQL (lacks native GiST range exclusion), and MongoDB-alone because relational FKs and partial exclusion constraints make active double-booking structurally impossible.
- **MongoDB (Non-Authoritative Artifacts):** Stores variable-shape `call_transcripts`, `extracted_payloads`, and `agent_logs` only. Never caches authoritative booking status or slot availability—preventing split-brain schedule reads.
- **Hypothetical Production Scaling Note:** In a lean single-engine deployment without a dual-DB mandate, PostgreSQL `JSONB` + `pgvector` could replace MongoDB to gain single-transaction log commits.

## 2. Atomic Concurrency & Constraint Enforcement (ADR-10)
- **Database Guard:** `excl_bookings_active_technician_time` (`btree_gist` over `technician_id WITH =` and `tstzrange(start_time, end_time, '[)') WITH &&` filtered by `WHERE status IN ('confirmed', 'pending')`) plus `CHECK (end_time > start_time)`.
- **App Coordination:** Locks technician/booking rows (`SELECT ... FOR UPDATE`), isolates atomic reschedules in nested SAVEPOINTs (`begin_nested()`), catches SQLSTATE `23P01` cleanly into `SlotConflictError` (`409` or conflict alternatives), and proves enforcement even against raw SQL bypass inserts and multi-threaded exact/overlap/rebook/waitlist races.

## 3. Telephony & LLM Dependency Injection (ADR-06, ADR-08)
- Narrow protocols—`TelephonyProvider` (`MockTelephonyProvider`) and `DetailExtractorProtocol` (`FakeStructuredChatModel` / env-only `ChatOpenAI`)—inject cleanly via FastAPI `Depends` and `create_app(...)`.
- Avoids hard-coded secrets, PSTN charges during CI, and flaky vendor dependencies; strict JSON validation replaces permissive partial-JSON repair so truncated completions (`"{not valid json"`) fail loudly instead of defaulting quietly.

## 4. LangGraph Routing & Bounded Control Flow (ADR-05)
- Compiled `StateGraph`: `Calling -> Detail -> RAG -> Decision -> Terminal/Handoff`.
- Prefer deterministic edge guards over unconstrained ReAct loops: DTMF retries (`max=2`), detail clarifications (`max=3`), FAQ calls restoring `prior_stage`/`prior_intent`, urgent hazards escalating without DIY advice, and broken AI extraction reverting tentative confirmations cleanly back to `pending`.

## 5. Grounded RAG Citations & Strict Abstention (ADR-07)
- Separate `SyntheticFaqRetriever(BaseRetriever)` (in-memory IDF + EN/HI synonym scoring over versioned `synthetic_faq_v1.json`) from `LangChainFaqAnswerGenerator`. No standalone Vector DB (Qdrant/Pinecone) needed for 5 auditable FAQ entries.
- Prompt injections are stripped pre-prompt and aborted; actual repair/spare-part pricing explicitly abstains (`"I don't have that information..."`) rather than misquoting the synthetic `₹299` inspection fee.

## 6. Deterministic Scheduling, Waitlist & `Asia/Kolkata` Timezone (ADR-14)
- LLMs **never** choose technician slots or waitlist matches. `SchedulerService` + `decision_agent_node` schedule deterministically with `rule_code` + one-line reasons, assign waitlisted customers in strict `priority ASC, created_at ASC, id ASC` (`FOR UPDATE SKIP LOCKED`) with `status='pending'` (no implied consent), and enforce `ZoneInfo("Asia/Kolkata")` -> UTC storage (`10–11 AM IST` = `04:30Z–05:30Z`) regardless of host OS `TZ` (`Europe/Dublin` vs `Asia/Kolkata`).

## 7. Recovery, Idempotency & PII-Safe LangSmith Tracing (ADR-13, ADR-15)
- PostgreSQL unique constraints (`call_attempt_id`, `(call_id, turn_index)`, `(call_id, idempotency_key)`, `resolution_idempotency_key`) plus MongoDB `$setOnInsert` upserts (`(call_id, turn_index)`, `(call_id, event_key)`) prevent duplicate mutations during network or cross-DB outage replay (`sync-mongo`).
- LangSmith tracing uses `create_anonymizer` (`DEFAULT_SECRET_RULES` + phones/emails/DB URIs) and explicitly distinguishes `"fake_offline"` from live runs.

## 8. Frontend Console Choice & Known Limitations (ADR-12, ADR-16)
- **React + Vite + TypeScript:** Chosen over an ad-hoc vanilla script (poor type safety on 12 API schemas) or a heavy Next.js SSR framework (overkill for an interactive SPA proxying local FastAPI). Stitch MCP provided the dark console layout; Blender MCP contributed a 267-poly, 41 KB low-poly chassis rendered offline so zero heavy WebGL runtime blocks accessible keyboard controls.
- **Known Current Gaps (Honest Disclosure):** Live `mongod`/Docker install, live `ChatOpenAI` smoke verification (`LLM_API_KEY` unset), live LangSmith cloud upload (`LANGSMITH_API_KEY` unset), and recorded demo video remain pending external authorization.

