# Luna Line — One-Page Platform Integration Design

*(Conceptual production integration specification paired with implemented MVP simulation boundaries; no proprietary external platform code implied.)*

```mermaid
flowchart LR
    BookingSys["Existing Booking Platform (CRM / ERP)"] -->|"Outbound Trigger + Auth"| RestAPI["Luna Line FastAPI Edge"]
    RestAPI -->|"DI Interface"| Adapter["TelephonyProvider (MockTelephonyProvider / Future TwilioWebhook)"]
    Adapter -->|"Inbound Turn / Webhook"| LangGraph["LangGraph Orchestrator (Calling -> Detail -> RAG -> Decision)"]
    LangGraph -->|"Authoritative ACID Writes + GiST Lock"| PG[("PostgreSQL: Bookings, Techs, Waitlist, Decisions, Handoffs")]
    LangGraph -->|"Append Idempotent Logs & Extractions"| Mongo[("MongoDB: Transcripts, Extractions, Agent Logs")]
    LangGraph -->|"Escalations & Conflicts"| OpsUI["Operator Console & Human Handoff Queue"]
```

---

## 1. End-to-End Integration Boundaries

| Surface | Implemented MVP Simulation Path | Future Production Integration Path (Conceptual) |
| :--- | :--- | :--- |
| **Outbound Trigger** | `POST /api/v1/calls/start` (`booking_id`, `run_id`, `call_attempt_id`) checks `customers.do_not_call` in PostgreSQL before dispatching `MockTelephonyProvider`. | Scheduled job queries `bookings WHERE status='pending'` in IST, signs bearer/HMAC request to Twilio/Exotel Voice API with `StatusCallback`. |
| **Inbound Turn / Webhook** | `POST /api/v1/calls/{call_id}/respond` & `POST /api/v1/calls/{call_id}/end` accept `dtmf`/`text`/`no_answer` + `idempotency_key`. | Provider-specific webhook normalizer validates carrier signature (`X-Twilio-Signature`), maps carrier `CallSid` + `Digits`/`SpeechResult` into `InboundTurn`, and delegates to the same `CallSimulationService`. |
| **Three-Agent Pipeline** | LangGraph `StateGraph`: `CallingAgent` (EN/HI DTMF, opt-out, retries) &rarr; `DetailAgent` (schema-constrained JSON + `Asia/Kolkata`→UTC) &harr; `RagAgent` (`BaseRetriever` + repair-cost abstention) &rarr; `DecisionAgent` (deterministic rule codes). | Identical graph & node logic; swap `FakeStructuredChatModel` for env-configured `ChatOpenAI` and attach carrier TTS/ASR streams. |
| **Scheduling & Escalation** | `SchedulerService` executes atomic nested-SAVEPOINT reschedules, priority/FIFO waitlist fills (`status='pending'`), and idempotent `POST /api/v1/handoffs/{id}/resolve`. | Downstream CRM sync subscribes to `scheduling_decisions` / outbox events; operators work open `human_handoffs` in dashboard. |

---

## 2. Reliability, Auth, Concurrency & Data Ownership Contracts

- **Idempotency & Correlation:** `call_attempt_id` (unique per call start), `(call_id, turn_index)` & `(call_id, idempotency_key)` on `call_turn_records`, `resolution_idempotency_key` on `human_handoffs`, and MongoDB `$setOnInsert` upserts (`(call_id, turn_index)`, `(call_id, event_key)`) ensure carrier webhook retries never duplicate turns, double-confirm visits, or double-consume waitlist entries. Every span and DB row carries `run_id`, `call_id`, and `booking_id`.
- **Retries, Timeouts & Degraded Handling:** Model calls enforce bounded `LLM_TIMEOUT_SECONDS=15.0` and `max_retries=0` behind `DetailExtractorProtocol`; timeouts or malformed JSON revert any unextracted tentative `confirmed` state back to `pending` and persist `HumanHandoff`. MongoDB failures set `mongo_sync_status='failed'` on PostgreSQL `call_responses`, keep `GET /api/v1/calls/{call_id}` usable via `postgres_fallback`, and recover via `POST /api/v1/calls/{call_id}/sync-mongo`.
- **Auth & Privacy Guardrails:** Future production webhooks require mTLS/HMAC signature verification plus scoped operator JWTs; current dev CORS is restricted to `localhost`/`127.0.0.1` ports `5173`/`4173`, `POST /api/v1/demo/reset` returns `403` when `APP_ENV=production`, and LangSmith payloads pass client-side `create_anonymizer` redacting phones, emails, DB URIs, and keys.
- **Database Ownership Separation:** **PostgreSQL** owns authoritative relational truth (enforcing `excl_bookings_active_technician_time` GiST exclusion over `confirmed`/`pending`, `CHECK (end_time > start_time)`, and `SELECT ... FOR UPDATE`). **MongoDB** stores schema-flexible `call_transcripts`, `extracted_payloads`, and `agent_logs` only—never slot availability or authoritative status.

