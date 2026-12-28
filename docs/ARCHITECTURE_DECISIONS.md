# Luna Line — Architecture Decision Record (ADR)

**Status:** Phase 5 Interactive Simulator UI, Blender Framing & Submission Package Implemented  
**Scope:** 2-day MVP assignment structured for a 20-minute technical review  
**Implementation Alignment Note:** Synchronized with Phases 1–5 in [pyproject.toml](file:///home/jiniii/Desktop/LunaLine/pyproject.toml), [frontend/package.json](file:///home/jiniii/Desktop/LunaLine/frontend/package.json), [docker-compose.yml](file:///home/jiniii/Desktop/LunaLine/docker-compose.yml), migrations [20261228_0001_initial_phase1_schema.py](file:///home/jiniii/Desktop/LunaLine/alembic/versions/20261228_0001_initial_phase1_schema.py), [20261228_0002_customers_and_call_responses.py](file:///home/jiniii/Desktop/LunaLine/alembic/versions/20261228_0002_customers_and_call_responses.py), [20261228_0003_phase3_decision_rag_handoff.py](file:///home/jiniii/Desktop/LunaLine/alembic/versions/20261228_0003_phase3_decision_rag_handoff.py), [tracing.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/observability/tracing.py), [training_examples.jsonl](file:///home/jiniii/Desktop/LunaLine/data/training_examples.jsonl), and [frontend/src/](file:///home/jiniii/Desktop/LunaLine/frontend/src/App.tsx). Live MongoDB server, live `ChatOpenAI` key, and live LangSmith key remain blocked external gates until user setup/approval.

```mermaid
flowchart LR
    UI["React + Vite + TS Simulator Console (Stitch + Blender Asset)"] --> API["FastAPI + Scoped CORS + DI"]
    API --> Sim["CallSimulationService"]
    API --> Sched["SchedulerService (Deterministic)"]
    Sim --> Graph["LangGraph: Calling -> Detail -> RAG -> Decision"]
    Graph --> LLM["DetailExtractorProtocol (Fake / ChatOpenAI)"]
    Graph --> RAG["SyntheticFaqRetriever + Grounded Generator"]
    Sim --> PG[("PostgreSQL 18 Authoritative State")]
    Sched --> PG
    Sim --> Mongo[("MongoDB Transcripts & Logs (Idempotent Upsert)")]
    Sim -. "anonymizer + trace_span" .-> LS["LangSmith (lunaline-evaluation)"]
    Sched -. "trace_span" .-> LS
```

---

## Quick-Reference Decision Matrix

| ID | Topic | Selected Approach | Primary Alternatives Evaluated | Core Rationale |
| :--- | :--- | :--- | :--- | :--- |
| **ADR-01** | Authoritative Schedules | **PostgreSQL** (`customers`, `technicians`, `bookings`, `waiting_list_customers`, `call_responses`, `call_turn_records`) | SQLite, MySQL, MongoDB | Relational FKs, ACID transactions, GiST active-slot exclusion, idempotent turn keys |
| **ADR-02** | Transcripts, Extracted JSON & Logs | **MongoDB** + PG `mongo_sync_status` fallback | PostgreSQL `JSONB`, Flat files (JSONL) | Schema flexibility for conversational payloads; PG remains authoritative with explicit degraded/replay handling |
| **ADR-03** | Language & API Framework | **Python + FastAPI** | Flask, Node.js (TypeScript) | Native AI ecosystem, Pydantic v2 typed contracts, OpenAPI docs, threadpool concurrency |
| **ADR-04** | ORM & Migrations | **SQLAlchemy + Alembic** (`0001`, `0002`, `0003`) | Raw SQL + manual scripts, SQLModel/Django ORM | Clean transaction boundaries, non-destructive schema evolution, constraint parity |
| **ADR-05** | Agent Orchestration | **LangGraph (`StateGraph`: Calling -> Detail -> RAG -> Decision)** | Procedural `if/elif` pipeline, Unconstrained ReAct loop | Explicit deterministic routes, bounded retries/clarifications, FAQ return-to-stage, HITL queue |
| **ADR-06** | LLM Integration | **Selective LangChain (`langchain-core` + `langchain-openai`)** | Direct vendor SDKs, Naive `json.loads` / partial JSON parsing | Schema-constrained structured output, strict JSON validation, injectable `FakeStructuredChatModel` |
| **ADR-07** | FAQ Answering | **Source-Indexed `SyntheticFaqRetriever` (`BaseRetriever`) + Grounded Generator** | Hard-coded responses / full-prompt stuffing, Separate Vector DB / Fine-tuning | Zero external vector DBs, bilingual lexical+IDF retrieval, injection sanitization, repair-cost abstention |
| **ADR-08** | Telephony Layer | **Injected `TelephonyProvider` interface** | Direct Twilio coupling, HTTP VCR mocks | Deterministic offline tests, zero paid telephony dependency, clean swap path for real calls |
| **ADR-09** | Local Infrastructure | **Docker Compose** | Manual host installs, Managed cloud DBs | One-command reproducible startup and health checks for both required databases |
| **ADR-10** | Booking Concurrency | **DB-enforced active-slot uniqueness + TX** | App-level check-then-insert, Redis distributed lock | Eliminates TOCTOU double-booking races without adding a third stateful service |
| **ADR-11** | Testing Strategy | **Two-tier: Deterministic mocks + Real DB integration** | Mock-only tests, Live-LLM-only E2E tests | Fast deterministic logic coverage plus real proof of PostgreSQL races & Mongo persistence |
| **ADR-12** | Simulator UI & 3D Assets (Phase 5) | **Accessible text-first UI; Stitch/Blender deferred to Phase 5** | Early SPA/3D build in Phase 1, Raw CLI only | Working backend first; Stitch for minimal dashboard polish, Blender only if clearly additive |
| **ADR-13** | Idempotent Persistence & Ordering | **Unique DB keys (`call_attempt_id`, `(call_id, idempotency_key)`) + `pg_insert` upsert** | Best-effort app cache, Unchecked inserts | Prevents duplicate turns, retry drift, and double-cancellations under replayed requests |
| **ADR-14** | Deterministic Scheduling & Timezone (`Asia/Kolkata`) | **`SchedulerService` + `DecisionAgent` + `ZoneInfo("Asia/Kolkata")`** | LLM-driven scheduling, OS local timezone (`date.today()`) | Zero hallucinated slots, OS-independent IST->UTC persistence, deterministic priority/FIFO waitlist, explicit HITL resolution |
| **ADR-15** | LangSmith Observability & PII Redaction | **Official `langsmith` SDK + `create_anonymizer` + `TraceRecorder` + explicit `llm_provider_mode`** | Custom print/JSON logs only, Unredacted env tracing | End-to-end node/model/RAG/scheduler latency + error tracing, zero secret/phone leaks, zero fake-as-real provider ambiguity |
| **ADR-16** | Phase 5 Frontend Simulator & 3D Asset | **React 18 + Vite + TypeScript + Stitch reference + optional Blender low-poly render/GLB** | Heavy Next.js/Three.js SSR stack, Plain HTML + DOM strings | Type-safe contracts matching FastAPI schemas, responsive accessible UI, Vite proxy + scoped CORS, zero heavy WebGL overhead blocking keypad |

---

## Architecture Decisions

### ADR-01: PostgreSQL for Authoritative Schedules and Bookings

1. **Problem and constraints:** Luna Line manages appointment slots, schedules, and booking state transitions (confirm, reschedule, cancel) under potentially concurrent callers. The store must preserve relational integrity across entities (providers/services, schedule slots, bookings) and support atomic, race-safe slot allocation within a 2-day assignment where PostgreSQL is a stated requirement.
2. **Selected approach:** Use **PostgreSQL** as the sole system of record for `customers` (including `do_not_call`), `technicians`, `bookings` (explicitly modeling both visits and the final schedule), `waiting_list_customers`, `call_responses`, and `call_turn_records` (providing request/run/attempt idempotency and ordered turn persistence). Non-destructive migration [20261228_0002_customers_and_call_responses.py](file:///home/jiniii/Desktop/LunaLine/alembic/versions/20261228_0002_customers_and_call_responses.py) backfilled `customer_id` FKs cleanly without weakening `0001_phase1_schema`. Initial seed populates 14 customers, 3 technicians, 10 active `pending` tomorrow visits awaiting confirmation, and 4 waiting-list customers.
3. **Credible alternatives:**
   - **SQLite:** An embedded relational database with ACID transactions and unique constraints. With WAL mode and `BEGIN IMMEDIATE`, it is fully capable of safe single-node slot allocation for modest concurrency, though all writes serialize globally on a single file and it does not meet the multi-service client-server requirement.
   - **MySQL (InnoDB):** A mature server-side relational database fully capable of row-level locking, ACID transactions, foreign keys, and unique constraints (active-slot uniqueness can be modeled via generated columns or status sentinel keys rather than partial unique indexes).
   - **MongoDB:** Supports unique indexes and multi-document ACID transactions (since v4.0), making it capable of atomic booking writes for simple schemas, though cross-entity relational constraints and range/join queries are less ergonomic.
4. **Why it fits Luna Line:** Beyond satisfying the assignment requirement, PostgreSQL natively supports `CHECK` constraints, foreign keys, `SELECT ... FOR UPDATE` row locking, and **partial unique indexes** (e.g., enforcing uniqueness only on active bookings while retaining cancelled rows for history). It pairs cleanly with SQLAlchemy and Alembic.
5. **Trade-offs, limitations, and when an alternative becomes preferable:** PostgreSQL requires running a dedicated database server process, schema migrations for structural edits, and strict discipline around connection pools. **SQLite** becomes preferable for an embedded single-binary demo or local CLI tool with zero container dependencies; **MySQL** is preferable when deploying into an existing MySQL platform; **MongoDB alone** becomes preferable only if schedules have no relational structure and the team rejects maintaining two database engines.

---

### ADR-02: MongoDB for Transcripts, Extracted JSON, and Agent Logs

1. **Problem and constraints:** Each call generates turn-by-turn transcripts, variable-shape LLM extraction payloads, RAG retrieval traces, and LangGraph execution logs whose fields evolve rapidly during development. MongoDB is a required component alongside PostgreSQL, yet maintaining two databases risks split-brain booking state and extra operational complexity.
2. **Selected approach:** Use **MongoDB** exclusively as an append-oriented store for flexible call artifacts (`call_transcripts`, `extracted_payloads`, `agent_logs`) linked by a correlation ID (`call_id` / `session_id`, plus an optional `booking_id` reference). **Never duplicate authoritative booking status or slot availability in MongoDB**; any booking state check must query PostgreSQL.
3. **Credible alternatives:**
   - **PostgreSQL `JSONB` columns:** Keeps structured bookings and flexible JSON logs in one database engine, allowing single-transaction commits and GIN indexing with zero second-database operations.
   - **Flat files / object storage (JSONL / NDJSON):** Zero database administration, trivial append performance, and easy inspection with CLI tools, but poor ad-hoc querying and filtering across thousands of calls without building an indexing layer.
4. **Why it fits Luna Line:** Satisfies the assignment's dual-database requirement cleanly by giving each engine the workload it suits best. High-volume, schema-fluid diagnostics and transcripts do not trigger SQL migrations or lock contention on booking tables, and keeping booking truth strictly in PostgreSQL prevents inconsistent read/write paths.
5. **Trade-offs, limitations, and when an alternative becomes preferable:** Running two databases adds **operational complexity** (two backup paths, two connection pools, two containers) and means there is **no cross-database ACID transaction** between PostgreSQL and MongoDB. To avoid silent record loss or false success when MongoDB is unavailable, Luna Line persists ordered turns in PostgreSQL `call_turn_records`, tracks `mongo_sync_status` (`pending`/`synced`/`failed`) + `mongo_sync_error` on `call_responses`, surfaces explicit `degraded` responses (or `503` when `require_mongo=true`), keeps `GET /api/v1/calls/{call_id}` functional via `postgres_fallback`, and exposes `POST /api/v1/calls/{call_id}/sync-mongo` for replay recovery. **PostgreSQL `JSONB`** becomes preferable in a lean production deployment seeking single-database simplicity and atomic log-plus-booking commits; **flat files / S3 JSONL** become preferable for immutable cold archives.

---

### ADR-03: Python and FastAPI for Backend API and Orchestration Host

1. **Problem and constraints:** The backend must expose HTTP/webhook and simulator endpoints, validate request/response payloads strictly, integrate cleanly with LangGraph/LLM tooling and both databases, and ship reliably within 2 days.
2. **Selected approach:** **Python (3.11+)** with **FastAPI** and **Pydantic v2**.
3. **Credible alternatives:**
   - **Flask (Python):** Minimal and battle-tested, with access to the same Python AI ecosystem, but lacks built-in request/response schema validation, native async ASGI ergonomics (without extensions/Quart), and automatic OpenAPI docs out of the box.
   - **Node.js / TypeScript (Fastify or Express + Zod):** Excellent async I/O, strong shared typing with web frontends, and official LangGraph.js support, though slightly less natural when tapping Python-first AI/evaluation/retrieval utilities.
4. **Why it fits Luna Line:** Python keeps the web tier, LangGraph state machine, SQLAlchemy models, and RAG logic in one runtime. Pydantic v2 models provide a single contract layer for API schemas, webhook normalization, and LLM structured outputs, while FastAPI's auto-generated Swagger UI (`/docs`) speeds up manual testing and the 20-minute review walkthrough.
5. **Trade-offs, limitations, and when an alternative becomes preferable:** FastAPI's async model requires care not to run blocking synchronous database or SDK calls directly inside `async def` routes. In Phase 1, Luna Line pairs synchronous SQLAlchemy (`psycopg`) and `pymongo` clients with synchronous FastAPI `def` route handlers (executed concurrently in AnyIO's threadpool), avoiding `greenlet`/`motor` complexity while preserving parallel DB throughput. **Flask** is preferable for tiny synchronous CRUD APIs; **Node.js/TypeScript** is preferable for TypeScript-centric teams sharing monorepo types with a complex React frontend and relying purely on hosted LLM APIs.

---

### ADR-04: SQLAlchemy and Alembic for Data Access and Schema Evolution

1. **Problem and constraints:** PostgreSQL schemas—including constraints, foreign keys, and partial unique indexes—must evolve safely from empty containers to tested schemas across developer laptops and CI, with clean transaction boundaries.
2. **Selected approach:** **SQLAlchemy** for models, query composition, and explicit transaction blocks, paired with **Alembic** for versioned schema migrations.
3. **Credible alternatives:**
   - **Raw SQL (`psycopg` / `asyncpg`) + manual `.sql` migration scripts:** Maximum transparency over SQL statements and zero ORM overhead, but forces manual row-to-model mapping, boilerplate transaction helpers, and custom migration-tracking discipline.
   - **SQLModel or Django ORM:** SQLModel merges Pydantic and SQLAlchemy models (fewer classes, but blurs API vs. persistence boundaries); Django ORM includes strong migrations but pulls in the full Django stack when FastAPI is already chosen.
4. **Why it fits Luna Line:** Explicit SQLAlchemy session scopes (`with session.begin():` in `src/lunaline/services/booking_service.py`) make booking transactions and `IntegrityError` handling explicit and readable. Alembic guarantees that PostgreSQL extensions and constraints (`btree_gist` and `excl_bookings_active_technician_time` in `alembic/versions/20261228_0001_initial_phase1_schema.py`) are reproducible and reviewable in version control rather than relying on `create_all()` shortcuts.
5. **Trade-offs, limitations, and when an alternative becomes preferable:** ORMs add abstraction and can hide inefficient queries (mitigated by keeping the schema small—schedules, slots, bookings—and avoiding implicit lazy loads). **Raw SQL with `psycopg` + `dbmate`/`yoyo`** becomes preferable if the relational schema stays tiny (1–2 static tables) or requires specialized analytical SQL where ORM mapping adds friction.

---

### ADR-05: LangGraph for Explicit Stateful Call Orchestration

1. **Problem and constraints:** Handling a phone/simulator turn is not a single prompt: Luna Line must classify caller intent (FAQ, book, cancel/reschedule, unknown), maintain shared conversation state across clarification turns, isolate deterministic database operations from LLM calls, handle failures cleanly, and leave a clear path for future human-in-the-loop (HITL) escalation.
2. **Selected approach:** A compiled **`LangGraph StateGraph`** ([graph.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/agents/graph.py)) connecting **Calling Agent -> Detail Agent -> Grounded RAG (`rag_faq`) -> Deterministic Decision Agent (`decision_agent`) -> Terminal/Handoff**, backed by typed `CallGraphState`, bounded DTMF retries (`max_dtmf_retries=2`), bounded clarifications (`max_detail_clarifications=3`), FAQ return-to-prior-stage without corrupting booking intent, and persisted `HumanHandoff` escalation records.
3. **Credible alternatives:**
   - **Simple procedural pipeline (`if/elif` router + Python functions):** Zero orchestration library overhead and trivial stack traces, but multi-turn state transitions, clarification loops, retry/failure paths, and pause/resume semantics quickly turn into ad-hoc state flags.
   - **Unconstrained LLM tool-calling / ReAct loop:** Flexible when an agent picks arbitrary tools dynamically, but non-deterministic control flow risks skipping validation checks, looping on errors, or hallucinating booking confirmation without committed DB state.
4. **Why it fits Luna Line:** LangGraph makes every route and failure path explicit and inspectable in code—ideal for explaining architecture during a 20-minute review. Deterministic guards (checking/committing slots in PostgreSQL) sit in plain Python nodes that LLM calls cannot bypass. Critically, LangGraph's checkpointing and `interrupt()` primitives provide a clean architectural seam for **future-phase human intervention** (e.g., pausing a call for operator takeover or approval) without redesigning the conversation engine.
5. **Trade-offs, limitations, and when an alternative becomes preferable:** Adds framework concepts (state schema, node return diffs, conditional edge wiring) and version coupling. A **simple procedural pipeline** becomes preferable if the interaction stays strictly single-turn without multi-step state or future HITL needs; a **ReAct loop** is preferable for open-ended autonomous assistants with many unpredictable tools.

---

### ADR-06: Selective LangChain Usage vs. Direct LLM SDK Calls

1. **Problem and constraints:** Luna Line needs schema-validated structured outputs (intent, date/time, service, caller info), maintainable prompts, and a retriever hook for the FAQ—without drowning a 2-day project in heavyweight chain abstractions.
2. **Selected approach:** Use **`langchain-core`** + **`langchain-openai`** behind `DetailExtractorProtocol` (`src/lunaline/llm/`): `ChatPromptTemplate`, strict JSON + schema-constrained `DetailExtractionOutput`, injectable `FakeStructuredChatModel(BaseChatModel)` for zero-cost offline tests (including strict `json.loads` validation rather than permissive partial-JSON repair so truncated completions like `"{not valid json"` fail explicitly instead of defaulting silently), and env-only `ChatOpenAI` configuration when `LLM_PROVIDER=openai_compatible`. All authoritative transitions, opt-outs, and DB writes remain deterministic Python outside LLM control.
3. **Credible alternatives:**
   - **Direct provider SDK calls (e.g., `openai` or `google-genai` SDK + Pydantic parsing):** Minimal dependency footprint and direct visibility into raw request/response payloads, requiring custom wrappers for provider swapping, prompt formatting, and test doubles.
   - **Instructor (+ LiteLLM):** Focused specifically on reliable Pydantic structured outputs across vendors with minimal abstraction, though lacking native LangGraph runnable/retriever ergonomics.
4. **Why it fits Luna Line:** Because LangGraph already runs on `langchain-core` primitives, using its structured output and fake-model interfaces avoids translating between incompatible abstractions while keeping the footprint thin. Restricting LangChain to those specific seams prevents overengineering ("use only where valuable").
5. **Trade-offs, limitations, and when an alternative becomes preferable:** LangChain's layered abstractions can obscure raw HTTP errors, token usage headers, or new vendor-specific flags. **Direct SDK calls (or Instructor)** become preferable if LangGraph is removed or if the project locks into one vendor API and wants zero third-party prompt/model wrappers.

---

### ADR-07: Lightweight Auditable RAG vs. Hard-Coded Answers or Fine-Tuning

1. **Problem and constraints:** Callers ask operational questions (hours, services, booking policies, preparation instructions). Answers must be factual, instantly editable without model training, auditable back to source text, and **explicitly refuse/abstain** ("I don't have that information; let me connect you or take a message") rather than guessing when the FAQ lacks the answer.
2. **Selected approach:** Implement **`SyntheticFaqRetriever`** (subclassing `langchain_core.retrievers.BaseRetriever` over versioned [synthetic_faq_v1.json](file:///home/jiniii/Desktop/LunaLine/src/lunaline/rag/data/synthetic_faq_v1.json)) cleanly separated from **`LangChainFaqAnswerGenerator`** (`FaqAnswerGeneratorProtocol` in [generator.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/rag/generator.py)). Retrieval scores bilingual English/Hindi/Roman-Hindi tokens using IDF weighting + phrase bonuses in memory with zero external vector-DB servers or network calls. Retrieved chunks and queries pass through prompt-injection sanitization, confidence thresholding (`rag_min_confidence=0.22`), citation-membership checks, and explicit repair-quote vs. sample-inspection-fee (`₹299` synthetic) separation so unknown repair costs abstain (`"I don't have that information..."`) and escalate to `human_handoffs`.
3. **Credible alternatives:**
   - **Hard-coded answers / static FAQ stuffed directly into the system prompt:** Zero retrieval engineering and fast execution, but consumes prompt tokens on every turn, scales poorly as policies grow, and makes per-fact source attribution and thresholded abstention harder to test independently.
   - **Fine-tuning a model on FAQ pairs:** Adapts tone/style, but cannot guarantee factual accuracy, requires retraining/deployment cycles whenever clinic hours change, gives no source citations, and tends to hallucinate plausible-sounding incorrect answers rather than abstaining.
4. **Why it fits Luna Line:** Directly supports an **auditable small FAQ** (every answer references the retrieved FAQ entry ID in `agent_logs`), requires **zero training**, allows instant edits by updating the FAQ file, and lets unit tests deterministically verify unknown-answer behavior when query relevance falls below threshold or context does not contain the answer.
5. **Trade-offs, limitations, and when an alternative becomes preferable:** Retrieval thresholds require tuning to avoid false negatives (refusing valid phrasings) or false positives (matching irrelevant chunks). **Direct full-context prompt injection** becomes preferable if the FAQ stays tiny (<1–2k tokens) and changes rarely; a **dedicated vector store (e.g., `pgvector` in the existing PostgreSQL instance)** becomes preferable if the knowledge base grows beyond a few hundred documents.

---

### ADR-08: Dependency Injection for Telephony vs. Direct Twilio Coupling

1. **Problem and constraints:** Luna Line models a phone receptionist, yet automated CI tests, local development, and a live 20-minute review cannot fail due to missing paid Twilio credentials, webhook tunnels, or live PSTN network flakiness.
2. **Selected approach:** Define narrow injected interfaces—**`TelephonyProvider`** (`src/lunaline/telephony/base.py`, implemented by `MockTelephonyProvider`) and **`DetailExtractorProtocol`** (`src/lunaline/llm/base.py`, implemented by `FakeStructuredChatModel` and `ChatOpenAI`)—wired via FastAPI `Depends(...)` and `create_app(...)` overrides rather than tightly coupling agents to Twilio or live vendor SDKs.
3. **Credible alternatives:**
   - **Direct Twilio SDK / TwiML coupling in FastAPI endpoints:** Slightly faster for a Twilio-only throwaway webhook, but couples core conversation and booking handlers to Twilio XML formats, signatures, and live account settings.
   - **Direct Twilio coupling + HTTP mocking (`respx`/VCR) in tests:** Keeps tests offline, yet still forces Twilio-specific schemas across simulator endpoints and makes switching to WebRTC, SIP, or another carrier painful.
4. **Why it fits Luna Line:** Eliminates paid telephony and live-LLM spend during development, keeps the `pytest` suite deterministic, and allows dropping in a `TwilioProvider` or live OpenAI-compatible endpoint later without altering Calling or Detail Agent logic.
5. **Trade-offs, limitations, and when an alternative becomes preferable:** Introduces a thin normalization layer and risks "leaky mock assumptions" (real PSTN webhooks have retries, partial speech-to-text transcripts, and latency limits that a simple text mock hides—mitigated by testing idempotent call/turn IDs and strict webhook schema parsing). **Direct Twilio routes** become preferable only for a quick single-vendor spike with no local simulator requirement.

---

### ADR-09: Docker Compose vs. Manual Host Installs

1. **Problem and constraints:** Both PostgreSQL and MongoDB are mandatory runtime dependencies. Reviewers and developers need an identical, conflict-free environment in minutes without manual OS-specific database installation.
2. **Selected approach:** Provide a **`docker-compose.yml`** defining pinned **PostgreSQL** and **MongoDB** services with persistent named volumes, `.env.example` defaults, and health checks (with the FastAPI app runnable either containerized or natively on the host during fast dev/test iteration).
3. **Credible alternatives:**
   - **Manual host installs (`apt`/`brew` Postgres & MongoDB):** Zero Docker overhead, but fragile across OS versions (especially MongoDB setup), prone to local port/version mismatches, and slow to reset cleanly between runs.
   - **Managed cloud databases (hosted Postgres + MongoDB Atlas):** Zero local container RAM use, but requires internet connectivity, reviewer credentials, and risks cloud cold-start or network flakiness during a 20-minute review.
4. **Why it fits Luna Line:** One command (`docker compose up -d`) brings up both required databases reproducibly with deterministic ports, initialization state, and clean teardown (`docker compose down -v`) for integration test repeatability.
5. **Trade-offs, limitations, and when an alternative becomes preferable:** Requires Docker installed locally and consumes extra RAM/CPU for two database containers, plus proper startup waiting (`service_healthy` + app retry). **Managed cloud DBs** become preferable for deployed staging/production environments; **manual local installs** are only preferable in container-restricted environments.

---

### ADR-10: Database-Enforced Concurrency Controls vs. Application-Level Checks

1. **Problem and constraints:** Two concurrent calls or parallel API requests targeting the same open appointment slot can both read "slot available" if validation happens solely in Python (check-then-insert TOCTOU race), resulting in double-bookings. Meanwhile, cancelled bookings must remain in PostgreSQL for audit history without blocking a new caller from booking that freed slot.
2. **Selected approach:** Enforce concurrency safety **inside PostgreSQL** (`src/lunaline/models/postgres.py` and `src/lunaline/services/booking_service.py`):
   - Define a **partial GiST exclusion constraint** (`excl_bookings_active_technician_time` using `btree_gist` over `technician_id WITH =` and `tstzrange(start_time, end_time, '[)') WITH &&` filtered by `WHERE (status IN ('confirmed', 'pending'))`) plus `CHECK (end_time > start_time)`. This prevents both exact-slot and partial-overlap double-bookings while retaining `cancelled` rows for audit history.
   - Lock the target technician row (`SELECT ... FOR UPDATE`) and execute booking insertion/cancellation inside an explicit ACID transaction (`with session.begin():`).
   - Catch PostgreSQL exclusion violations (`IntegrityError` / `pgcode == '23P01'`), roll back cleanly, and raise `SlotConflictError` so the API returns `409 Conflict`.
3. **Credible alternatives:**
   - **Application-level availability check (`if not exists: insert`):** Easy to read, but fundamentally race-prone under concurrent requests unless serialized globally.
   - **Distributed lock (Redis `SET NX` / Redlock) around check-then-insert:** Prevents concurrent workers from entering the critical section, but introduces a third infrastructure dependency (Redis), lock-TTL expiry edge cases, and leaves the database unprotected against any bug or unguarded write path.
4. **Why it fits Luna Line:** Leverages PostgreSQL's built-in guarantees with zero extra services, makes double-booking an active slot structurally impossible at the storage layer, preserves cancelled records cleanly via partial indexing, and creates an unambiguous conflict test target for parallel integration tests.
5. **Trade-offs, limitations, and when an alternative becomes preferable:** Partial unique indexes assume discrete slot keys/start timestamps (arbitrary overlapping durations require `btree_gist` exclusion constraints on `tstzrange`). Under extreme write contention on a single hot schedule row, `SELECT ... FOR UPDATE` queuing increases tail latency—at very high scale, **Redis pre-reservation/rate-limiting** or **queue serialization** in front of the DB constraint becomes preferable (while still retaining the DB unique constraint as the final invariant).

---

### ADR-11: Testing Strategy — Deterministic Mocks and Real Integration Tests

1. **Problem and constraints:** Relying solely on mocks misses real SQL constraint behavior, Alembic migration bugs, concurrency races, and MongoDB serialization issues. Conversely, relying solely on live LLM/telephony APIs produces slow, expensive, non-deterministic tests that break offline or when API quotas run out.
2. **Selected approach:** Use **both** complementary test layers:
   - **Layer 1 — Fast Deterministic Unit & Graph Tests:** Inject `MockTelephonyProvider` and deterministic fake LLM structured outputs / fake embeddings to test LangGraph state transitions, intent routing, RAG abstention ("I don't know") on low-relevance queries, validation edge cases, and conflict recovery paths in seconds with zero network calls.
   - **Layer 2 — Real Integration & Concurrency Tests:** Run against real Dockerized PostgreSQL (with Alembic migrations applied) and real MongoDB to verify schema constraints, **simultaneous parallel booking requests** (proving exactly one succeeds and conflicting callers receive a clean conflict), cancellation-then-rebooking of the same slot, and MongoDB transcript/log persistence without duplicating booking truth. (Live-LLM smoke checks remain strictly opt-in behind an environment flag.)
3. **Credible alternatives:**
   - **Mocks/in-memory doubles only (SQLite in-memory + `mongomock`):** Fast and container-free, but masks PostgreSQL-specific partial unique index behavior, transaction locking differences, and real PyMongo/BSON quirks.
   - **Live E2E tests only (real LLM + real DBs on every commit):** Realistic, but flaky, slow, costly, and unusable offline or without API keys during review.
4. **Why it fits Luna Line:** Layer 1 validates conversational logic and explicit unknown-FAQ behavior rapidly during a 2-day build; Layer 2 proves the non-negotiable engineering claims (race-safe PostgreSQL allocation and separated MongoDB logging) against the real engines.
5. **Trade-offs, limitations, and when an alternative becomes preferable:** Running Layer 2 requires Docker containers up and slightly longer execution time than pure unit tests; mocked LLM tests cannot catch prompt regressions on real model updates. For continuous prompt-quality measurement beyond the 2-day scope, an **offline LLM evaluation suite (`evals`)** gated in CI becomes a valuable third layer.

---

### ADR-12: Call Simulator UI & Optional Visual Assets (Phase 5 Only)

1. **Problem and constraints:** A voice-receptionist demo benefits from an interactive call simulator dashboard so reviewers can watch turns, extracted state, RAG citations, and live database outcomes, yet frontend polish and 3D assets can easily derail a 2-day backend assignment.
2. **Selected approach:**
   - **Phases 1–4:** Focus exclusively on backend reliability, databases, LangGraph orchestration, RAG grounding, and tests. Use FastAPI OpenAPI (`/docs`) and a simple accessible text/JSON turn fallback for early verification. **No UI design or 3D modeling in Phase 1.**
   - **Phase 5:** Build a minimal, accessible call simulator UI with a reliable **text-first fallback** (usable via keyboard/screen reader without audio or graphics). Use **Stitch MCP** solely in Phase 5 to design the clean call simulator dashboard layout, and invoke **Blender MCP** *only* if a lightweight phone visual genuinely enhances the demo without risking schedule or accessibility.
3. **Credible alternatives:**
   - **Build a full React/SPA + 3D phone UI upfront in Phase 1:** Creates early visual appeal, but risks leaving concurrency controls, migrations, or RAG abstention half-baked if time runs short.
   - **Swagger `/docs` + terminal curl/script demo only:** Zero frontend effort, though harder to narrate multi-turn state, transcripts, and live schedule updates coherently in a 20-minute review.
4. **Why it fits Luna Line:** Enforces strict delivery priority: a rock-solid, race-safe backend with reliable text interaction ships first; Stitch and (optionally) Blender enhance presentation only after core functionality is proven.
5. **Trade-offs, limitations, and when an alternative becomes preferable:** Delaying UI until Phase 5 leaves limited time for rich audio/WebRTC browser polish, making reliable text simulation essential. A **pure CLI/Swagger demo** becomes preferable if backend scope expands unexpectedly and threatens Phase 5 time; a **rich SPA** becomes preferable only post-assignment for multi-tenant customer deployment.

---

### ADR-13: Idempotent Call Persistence and Ordered Turn Ledger

1. **Problem and constraints:** Simulated telephony webhooks and API clients can replay identical start-call or turn submissions (due to network retries or duplicate events). Replaying a request must not double-increment `retry_count`, re-trigger LLM calls, double-append turns, or corrupt booking status, and turns must remain strictly ordered even if MongoDB is unavailable.
2. **Selected approach:** Enforce idempotency and ordering directly in **PostgreSQL** (`call_responses` and `call_turn_records`):
   - Unique index on `call_responses.call_attempt_id` makes `POST /api/v1/calls/start` idempotent (returning `200 OK` with `idempotent_replay=true`).
   - Unique constraints on `(call_id, turn_index)` and `(call_id, idempotency_key)` on `call_turn_records` make `POST /api/v1/calls/{call_id}/respond` idempotent when `idempotency_key` is supplied.
   - `PostgresRepository.upsert_customer_by_phone` uses PostgreSQL `INSERT ... ON CONFLICT (phone) DO UPDATE` to stay race-safe under concurrent bookings.
   - `BookingService.cancel_booking_in_tx` is idempotent on already-cancelled visits.
3. **Credible alternatives:**
   - **In-memory Python dict / LRU cache for request IDs:** Fast, but loses idempotency across process restarts or multiple worker processes.
   - **Redis idempotency key cache:** Works across workers, but introduces a third stateful service and can fall out of sync with PostgreSQL transactions if Redis expires or crashes.
4. **Why it fits Luna Line:** Keeps all idempotency guarantees inside the same ACID PostgreSQL transaction as the booking/call mutation with zero extra infrastructure.
5. **Trade-offs, limitations, and when an alternative becomes preferable:** Requests without `idempotency_key` cannot be deduplicated at the turn level (mitigated by supporting optional `idempotency_key` while always enforcing `(call_id, turn_index)` ordering). A dedicated **Redis + outbox worker** becomes preferable only at high multi-thousand-RPS webhook scale to shed DB read load.

---

### ADR-14: Deterministic Scheduling vs. LLM Scheduling & `Asia/Kolkata` Timezone Independence

1. **Problem and constraints:** Schedule generation, atomic rescheduling, and waitlist slot backfill must never double-book active slots, consume a waitlist entry twice, or rely on OS timezone (`Europe/Dublin` on the host). Customer preferences in `Asia/Kolkata` (e.g., Dec 29, 10–11 AM IST) must persist reliably as UTC (`04:30Z–05:30Z`) and display back in IST.
2. **Selected approach:** Keep all scheduling logic deterministic in **`SchedulerService`** ([scheduler_service.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/services/scheduler_service.py)) and **`decision_agent_node`** ([decision_agent.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/agents/decision_agent.py)):
   - Time parsing uses explicit `ZoneInfo("Asia/Kolkata")` (unless caller specifies an explicit timezone like `UTC`), validates calendar dates (rejecting invalid dates such as Feb 30), and converts to UTC via [time_utils.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/time_utils.py) without touching OS `TZ`.
   - Waitlist assignment sorts deterministically (`priority ASC, created_at ASC, id ASC`) with `FOR UPDATE SKIP LOCKED`, `uq_waitlist_assignments_waitlist_id`, and `status='pending'` (no implied customer consent).
   - Rescheduling uses nested SAVEPOINTs inside PostgreSQL row-locked transactions: on `excl_bookings_active_technician_time` conflict, the original visit stays untouched and genuinely open alternative slots (or a `HumanHandoff`) are returned with a one-line `reason` and `rule_code`.
3. **Credible alternatives:**
   - **Prompting an LLM to choose technician slots and assign waitlist entries:** Vulnerable to arithmetic/timezone mistakes, race conditions, and silent policy drift.
   - **OS-local `datetime.now()` / `date.today()` arithmetic:** Fails whenever developer laptops (`Europe/Dublin`) and cloud containers (`UTC`) differ from clinic `Asia/Kolkata` hours.
4. **Why it fits Luna Line:** Eliminates stochastic scheduling bugs, preserves PostgreSQL invariants under concurrent threads, and ensures identical test outcomes in Dublin, Mumbai, or UTC CI runners.
5. **Trade-offs, limitations, and when an alternative becomes preferable:** Deterministic fixed-duration slot scanning (`30m`/`60m` grid) assumes standard visit windows; if variable travel-time routing across city zones is added later, an explicit OR-Tools/CP-SAT solver sitting behind `SchedulerService` becomes preferable—still reading/writing exclusively inside PostgreSQL transactions.

---

### ADR-15: LangSmith Observability, PII/Secret Anonymization, and Offline vs. Live Integrity

1. **Problem and constraints:** Multi-turn call orchestration spans LangGraph transitions, LangChain extraction, RAG retrieval, deterministic PostgreSQL scheduling, and MongoDB sync. Debugging failures without tracing hides where latency or errors happened, yet naively enabling tracing risks uploading caller phones, database URIs, or secrets—or mistaking synthetic/offline fake runs for live production LLM/LangSmith verification.
2. **Selected approach:** Instrument workflows in [tracing.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/observability/tracing.py) using the installed `langsmith` SDK (`langsmith_session_context`, `trace_span`, `create_anonymizer`, and `client.runs.share.create` behind explicit user authorization):
   - Inject `build_langsmith_client(settings)` cleanly in FastAPI lifespan/DI so live uploads run **only** when `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` is non-empty.
   - Scrub phone numbers (`[REDACTED_PHONE:***]`), emails (`[REDACTED_EMAIL]`), DB connection URIs (`[REDACTED_DB_URI]`), and `DEFAULT_SECRET_RULES` client-side prior to serialization.
   - Label every trace explicitly with `llm_provider_mode` (`"fake_offline"` vs `"openai_compatible"`), `synthetic_demo=true`, `latency_ms`, `retriever_source_ids`, `decision_rule_code`, and explicit error spans on model or persistence failures.
3. **Credible alternatives:**
   - **Application logs only (`logging` / MongoDB `agent_logs`):** Zero external SaaS dependency, but lacks nested parent-child latency flamegraphs across LangGraph nodes, LLM prompts, and retrievers.
   - **Global env-only LangChain auto-tracing without custom redaction:** Easier to turn on, but risks leaking `caller_phone` or connection strings in run inputs/metadata and silently drops trace correlation around PostgreSQL/MongoDB persistence steps.
4. **Why it fits Luna Line:** Preserves strict PII/secret boundaries, cleanly separates reversible local tracing from authorized cloud uploads, and avoids duplicating custom telemetry plumbing.
5. **Trade-offs, limitations, and when an alternative becomes preferable:** Live uploads and public trace links require an authorized LangSmith account/API key and network egress; offline tests remain deterministic via `TraceRecorder` + injected `requests.Session`. Self-hosted OpenTelemetry/Phoenix becomes preferable when regulatory rules prohibit any external SaaS trace storage.

---

### ADR-16: React + Vite + TypeScript Console, Stitch Design & Lightweight Blender Framing

1. **Problem and constraints:** Reviewers need an interactive voice-call simulator dashboard connected directly to real FastAPI/PostgreSQL endpoints (phone keypad, EN/HI replies, optional consent-based browser speech, LangGraph stage transcript, IST schedule, waitlist backfill, human handoff resolution, and DB/model/trace health) within a 2-day assignment budget without breaking keyboard accessibility or bundling bloated runtimes.
2. **Selected approach:** Build a minimal **React 18 + TypeScript + Vite** SPA inside [frontend/](file:///home/jiniii/Desktop/LunaLine/frontend/package.json), designed via **Stitch MCP** ([design_reference.png](file:///home/jiniii/Desktop/LunaLine/docs/stitch_reference/design_reference.png)) and framed optionally with an original 267-polygon unbranded smartphone asset generated locally in **Blender 5.3.1** (`lunaline-phone.glb` 41 KB + transparent PNG preview in `frontend/public/assets/`):
   - Connect directly to FastAPI REST endpoints via a narrow typed `lunaApi` client and Vite `/api` proxy (plus explicit localhost-only CORS in [main.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/main.py)).
   - Keep `0–9` keypad, text inputs, and scenario triggers as accessible native HTML buttons inside a clean CSS handset bezel, treating the Blender asset as a toggleable visual card so 3D never blocks input focus or screen readers.
3. **Credible alternatives:**
   - **Vanilla HTML/JS without a build step:** Zero npm dependencies, but tedious state synchronization across transcript, extraction JSON, 3 technician schedules, waitlist, and handoff modals without TypeScript interface checking.
   - **Full Next.js + Three.js (`react-three-fiber`) 3D scene:** Richer live canvas interactivity, but adds heavy bundle weight, SSR complexity with a Python FastAPI API server, and higher accessibility/WebGL-crash risk on reviewer laptops.
4. **Why it fits Luna Line:** Strict TypeScript mirrors Pydantic contracts directly, Vitest + Testing Library verify live UI error/interaction states cleanly, and `tsc -b && vite build` outputs static assets cleanly.
5. **Trade-offs, limitations, and when an alternative becomes preferable:** Requires Node.js v20+ and `npm install` alongside Python `.venv`. **Server-rendered Jinja2/HTMX** becomes preferable if a team prohibits JavaScript toolchains altogether; **live Three.js rendering** becomes preferable only if interactive 3D hardware inspection is a primary product feature.

---

## Dependency Justification & Anti-Bloat Budget

Every dependency added to the codebase must map to a concrete ADR requirement above. Any package not actively imported by implemented code or tests must be removed immediately.

### Implemented Phases 1–5 Dependencies (`pyproject.toml` & `frontend/package.json`)

Every package below is directly imported in `src/lunaline/`, `alembic/`, or `tests/`:

| Package | Justified By | Purpose | Anti-Bloat Rule / Alternative Rejected |
| :--- | :--- | :--- | :--- |
| `fastapi` | ADR-03 | HTTP API, `Depends` injection, OpenAPI `/docs` | Replaces Flask + separate OpenAPI/validation plugins |
| `uvicorn[standard]` | ADR-03 | ASGI server to run FastAPI | Minimal standard ASGI runner |
| `pydantic`, `pydantic-settings` | ADR-03, ADR-06 | Typed domain/graph/extraction schemas and env config (`SecretStr` for keys) | Already core with FastAPI; avoids `python-dotenv` + custom loaders |
| `sqlalchemy` | ADR-04, ADR-10 | PostgreSQL models, `FOR UPDATE`, `pg_insert` upsert, `IntegrityError` mapping | Avoids brittle raw SQL concatenation across repos/tests |
| `alembic` | ADR-04 | Versioned non-destructive PostgreSQL migrations (`0001`, `0002`, `0003`) | Prevents manual schema drift across environments |
| `psycopg[binary]` | ADR-01, ADR-04 | Synchronous PostgreSQL 3.x driver with SQLSTATE diagnostics | Single driver; avoids `psycopg2` + `asyncpg` + `greenlet` duplication |
| `pymongo` | ADR-02 | MongoDB driver for `call_transcripts`, `extracted_payloads`, `agent_logs` | Used directly without extra `motor` wrapper |
| `langgraph` | ADR-05 | Compiled `StateGraph` (`Calling -> Detail -> RAG -> Decision`) + `add_messages` | Replaces custom fragile state-machine boilerplate |
| `langchain-core` | ADR-06, ADR-07 | `BaseChatModel`, `BaseRetriever`, `ChatPromptTemplate`, `Runnable`, `AnyMessage` | Thin core primitive shared across LLM + RAG |
| `langchain-openai` | ADR-06 | Official OpenAI-compatible `ChatOpenAI` adapter (env-configured only) | Strictly one LLM vendor package; zero hard-coded keys or live spend |
| `langsmith` | ADR-15 | Official LangSmith tracing (`trace`, `tracing_context`, `create_anonymizer`, `runs.share.create`) | Prevents brittle custom telemetry SDK duplication |
| `pytest`, `httpx` *(dev)* | ADR-11 | Unit/integration test runner and FastAPI `TestClient` | Minimal test stack; `httpx` required by Starlette/FastAPI `TestClient` |

### Frontend Package Stack (`frontend/package.json`, ADR-16)
- `react`, `react-dom`, `lucide-react` — interactive simulator components and accessible icon+text status pills.
- `vite`, `@vitejs/plugin-react`, `typescript`, `vitest`, `@testing-library/react`, `@testing-library/jest-dom`, `@testing-library/user-event`, `jsdom`, `eslint`, `typescript-eslint`, `eslint-plugin-react-hooks` *(dev)* — build, lint, strict type-checking, and component tests without runtime bloat.

### Explicitly Excluded (Overengineering Guardrail for a 2-Day Assignment)
- **No Redis / Celery / RabbitMQ:** PostgreSQL partial unique indexes handle booking races cleanly (ADR-10); synchronous turn execution is sufficient.
- **No standalone Vector DB (Qdrant, Milvus, Chroma, Pinecone):** Overkill for a small, auditable FAQ corpus (ADR-07); if embeddings/BM25 are needed, keep retrieval in-process over versioned FAQ files (or add a single lightweight dependency only if measured necessary, justified here when added).
- **No `twilio` SDK in Phase 1:** Excluded until/unless a real `TwilioProvider` implementation is actively wired (ADR-08).
- **No heavy frontend build toolchain in Phase 1:** Minimal accessible UI and Stitch/Blender polish are strictly reserved for Phase 5 (ADR-12).

---

## Doc-to-Implementation Sync Rule

Before any review or phase completion:
1. Verify every dependency in [pyproject.toml](file:///home/jiniii/Desktop/LunaLine/pyproject.toml) appears in the table above (remove unused packages or document their justification here).
2. Verify PostgreSQL migrations [20261228_0001_initial_phase1_schema.py](file:///home/jiniii/Desktop/LunaLine/alembic/versions/20261228_0001_initial_phase1_schema.py), [20261228_0002_customers_and_call_responses.py](file:///home/jiniii/Desktop/LunaLine/alembic/versions/20261228_0002_customers_and_call_responses.py), and [20261228_0003_phase3_decision_rag_handoff.py](file:///home/jiniii/Desktop/LunaLine/alembic/versions/20261228_0003_phase3_decision_rag_handoff.py) match ORM models (`alembic check` passes cleanly).
3. Verify MongoDB repositories (`src/lunaline/repositories/mongo_repo.py`) store **only** transcripts, extracted JSON, and agent/decision logs—never authoritative booking or schedule truth (ADR-02).
4. Verify tests cover deterministic mocks, timezone independence, RAG grounding/abstention, PostgreSQL concurrency/waitlist/reschedule races, and live MongoDB persistence (`tests/integration/test_mongodb_integration.py` when `mongod` is running).

