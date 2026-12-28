# Luna Line — LangSmith Trace Guide (Phase 4)

**Project Name Placeholder:** `lunaline-evaluation`  
**Observability Module:** [tracing.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/observability/tracing.py)  
**Reproducible Trace CLI:** [run_langsmith_traces.py](file:///home/jiniii/Desktop/LunaLine/scripts/run_langsmith_traces.py)

---

## 1. Environment Variables (`.env` / IDE)

Set these variables in `.env` (see [.env.example](file:///home/jiniii/Desktop/LunaLine/.env.example) — never commit or echo secrets):

```bash
LANGSMITH_TRACING=true
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
LANGSMITH_API_KEY=<your-langsmith-api-key>
LANGSMITH_PROJECT=lunaline-evaluation
LANGSMITH_HIDE_INPUTS=false
LANGSMITH_HIDE_OUTPUTS=false
```

- When `LANGSMITH_TRACING=false` or `LANGSMITH_API_KEY` is unset, `build_langsmith_client(settings)` returns `None`, preventing silent upload errors or fake "success" claims.
- Every trace run attaches `llm_provider_mode`:
  - `"fake_offline"` when running `FakeStructuredChatModel` / `FakeFaqGroundedChatModel`.
  - `"openai_compatible"` only when configured with an authorized `LLM_API_KEY`.

---

## 2. Privacy & Anonymization Boundaries

Before any payload is serialized by LangSmith, [tracing.py](file:///home/jiniii/Desktop/LunaLine/src/lunaline/observability/tracing.py) applies **two layers of defense**:
1. `redact_trace_payload(...)` masks sensitive dictionary keys (`phone`, `caller_phone`, `customer_phone`, `email`, `password`, `api_key`, `llm_api_key`, `langsmith_api_key`, `secret`, `token`, `authorization`, `database_url`, `mongo_uri`) and regex matches inside strings (`[REDACTED_PHONE:***0201]`, `[REDACTED_EMAIL]`, `[REDACTED_DB_URI]`, plus `langsmith.anonymizer.DEFAULT_SECRET_RULES`). Dates (`2026-12-29`) and synthetic inspection amounts (`₹299`) remain intact.
2. `build_langsmith_anonymizer()` registers a `langsmith.anonymizer.create_anonymizer` callback directly on `langsmith.Client(...)`, guaranteeing that LangGraph state objects (`CallGraphState`) and LangChain prompts/outputs are scrubbed client-side pre-upload.
3. Optional global hiding via `LANGSMITH_HIDE_INPUTS=true` and `LANGSMITH_HIDE_OUTPUTS=true` is supported directly on `Client(...)`.
4. Only synthetic demo customers/bookings (`synthetic_demo=true`) should ever be traced.

---

## 3. Span Hierarchy & Failure Representation

Running a call workflow wraps execution inside `langsmith_session_context(...)` + `trace_span(...)`:

- `lunaline.call_workflow` (`chain`): root span capturing `call_id`, `run_id`, `call_attempt_id`, `booking_status`, `outcome`, `handoff_reason`, and `latency_ms`.
- `lunaline.call_start` (`chain`): initial greeting / `no_answer` probe.
- `lunaline.call_turn` (`chain`): per-turn orchestrator around `lunaline.langgraph`.
  - `LangGraph` nodes (`calling_agent`, `detail_agent`, `rag_faq`, `decision_agent`, `terminal_handoff`) with conditional routes.
  - `lunaline.detail_extraction` (`chain` -> `ChatPromptTemplate` + chat model): records extraction schema fields or explicit error on failure.
  - `lunaline.rag_faq` (`retriever` -> `SyntheticFaqRetriever` + grounded prompt): captures `retriever_source_ids` (`["faq-inspection-01"]`), `rag_top_score`, `abstain_reason`, and errors.
  - `lunaline.scheduler_persistence` (`tool`): records `booking_status`, `decision_rule_code`, `decision_reason`, and `handoff_ref`.
- `lunaline.mongo_sync` (`tool`): records Mongo sync success or explicit error (`error`, `status="error"`) on DB unavailability.

### Distinguishing Legitimate Escalation vs. Controlled Technical Failure
- A **legitimate caller escalation** (e.g., `"burning smell"` -> `RULE_URGENT_HAZARD_ESCALATION`) succeeds technically (`lunaline.detail_extraction` succeeds cleanly) and transitions gracefully to `HumanHandoff`.
- A **controlled technical failure** (e.g., injecting `"{malformed-json-injected"` from the chat model) records a **real failed error span** (`status="error"`, `error="Malformed LLM structured output..."`) on `lunaline.detail_extraction`, while `CallSimulationService` reverts any tentative unextracted `confirmed` state back to `pending`, writes `human_handoffs` (`reason_code="malformed_model_output"`), and closes cleanly without silently confirming the visit.

---

## 4. Reproducible Commands & Current Verification Status

### Offline Local Span Capture (Observed)
```bash
.venv/bin/python scripts/run_langsmith_traces.py --mode fake
```
Observed summary on `2026-12-28`:
- `langsmith_live_enabled: false`, `llm_provider_mode: "fake_offline"`, `postgres_target: "test_database_url"`, `mongo_reachable: false`
- **Workflow 1 (Success):** `booking_status="confirmed"`, `outcome="confirmed_with_details"`, `span_count=10`, `lunaline.detail_extraction` latency `2.785 ms`, total `113.715 ms`.
- **Workflow 2 (Controlled Failure):** `booking_status="pending"`, `outcome="human_handoff"`, `handoff_reason="malformed_model_output"`, `span_count=10`, `lunaline.detail_extraction` recorded `status="error"` (`Malformed LLM structured output`), plus `lunaline.mongo_sync` honestly reported `MongoRepository not configured` because MongoDB is not installed.

### Live LangSmith Cloud Upload & Reviewer Share Workflow (**BLOCKED**)
- **Status:** **BLOCKED** — `LANGSMITH_API_KEY` is unset in the environment and `.env` (no external account upload executed; **no live trace URLs are fabricated here**).
- Once authorized, configure `.env` (`LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY=...`, `LANGSMITH_PROJECT=lunaline-evaluation`), then run:
  ```bash
  .venv/bin/python scripts/run_langsmith_traces.py --mode fake
  # Only with explicit approval to generate public reviewer links for synthetic traces:
  .venv/bin/python scripts/run_langsmith_traces.py --mode fake --share
  ```
- Sharing uses the non-deprecated `langsmith 0.18.3` `client.runs.share.create(run_id=..., session_id=project.id, trace_id=...)` API returning `https://smith.langchain.com/public/<share_token>/r`. Record the resulting run IDs and verified URLs here after execution.

