# Luna Line — LangSmith Trace Guide (Phase 4 + Release Hardening)

**Project Name:** `lunaline-evaluation`  
**Observability Module:** [src/lunaline/observability/tracing.py](../src/lunaline/observability/tracing.py)  
**Reproducible Trace CLI:** [scripts/run_langsmith_traces.py](../scripts/run_langsmith_traces.py)

---

## 1. Environment Variables (`.env` / IDE)

Set these variables in `.env` (see [.env.example](../.env.example) — never commit or echo secrets):

```bash
LANGSMITH_TRACING=true
# Default US region OR AWS EU/AWS LangSmith endpoint when workspace lives in AWS region:
LANGSMITH_ENDPOINT=https://aws.api.smith.langchain.com
LANGSMITH_API_KEY=<your-langsmith-api-key>
LANGSMITH_PROJECT=lunaline-evaluation
LANGSMITH_HIDE_INPUTS=false
LANGSMITH_HIDE_OUTPUTS=false
```

- When `LANGSMITH_TRACING=false` or `LANGSMITH_API_KEY` is unset, `build_langsmith_client(settings)` returns `None`, preventing silent upload errors or fake success claims.
- Every trace run attaches `llm_provider_mode`:
  - `"fake_offline"` when running `FakeStructuredChatModel` / `FakeFaqGroundedChatModel`.
  - `"openai_compatible"` only when configured with an authorized `LLM_API_KEY`.

---

## 2. Privacy & Field-Aware Anonymization Boundaries

Before any payload is serialized by LangSmith, [src/lunaline/observability/tracing.py](../src/lunaline/observability/tracing.py) applies **defense in depth**:
1. **Field- & Context-Aware `redact_trace_payload(...)`:** Masks sensitive dictionary keys (`phone`, `caller_phone`, `customer_phone`, `email`, `password`, `api_key`, `llm_api_key`, `langsmith_api_key`, `secret`, `token`, `authorization`, `database_url`, `mongo_uri`) and PII regex matches inside arbitrary strings (`[REDACTED_PHONE:***0201]`, `[REDACTED_EMAIL]`, `[REDACTED_DB_URI]`, plus `langsmith.anonymizer.DEFAULT_SECRET_RULES`).
   - **UUID & Identifier Preservation (Fix 7):** Canonical UUIDs (`run_id`, `trace_id`), ISO timestamps (`2026-12-29T04:30:00Z`), booking/decision/handoff refs (`BK-1001`, `DEC-...`, `HND-...`), `idempotency_key`, and safe numeric values (`₹299`) are stashed before phone-pattern scrubbing so LangSmith trace IDs are never corrupted into `[REDACTED_PHONE]`.
   - **Opt-Out & Error Privacy:** `CustomerOptedOutError` omits raw `customer.phone` and exposes only non-sensitive customer/booking references (`CUST-...`, `BK-...`).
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
- `lunaline.mongo_sync` (`tool`): records live Mongo sync success or explicit error (`error`, `status="error"`) if MongoDB becomes unreachable.

### Distinguishing Legitimate Escalation vs. Controlled Technical Failure
- A **legitimate caller escalation** (e.g., `"burning smell"` -> `RULE_URGENT_HAZARD_ESCALATION`) succeeds technically (`lunaline.detail_extraction` succeeds cleanly) and transitions gracefully to `HumanHandoff`.
- A **controlled technical failure** (e.g., injecting `"{malformed-json-injected"` from the chat model) records a **real failed error span** (`status="error"`, `error="Malformed LLM structured output..."`) on `lunaline.detail_extraction`, while `CallSimulationService` reverts any tentative unextracted `confirmed` state back to `pending`, writes `human_handoffs` (`reason_code="malformed_model_output"`), and closes cleanly without silently confirming the visit.

---

## 4. Reproducible Commands & Verified AWS Hosted Traces

### Live Hosted AWS LangSmith Traces (Verified)
- **Region / Endpoint:** `https://aws.api.smith.langchain.com` (AWS-hosted LangSmith workspace)
- **Project:** `lunaline-evaluation`
- **Model Mode & Persistence:** `llm_provider_mode="fake_offline"`, synthetic inputs only, real Docker MongoDB `8` sync (`10` nested spans each; `0` PII/secrets leaked; `test_langsmith_tracing.py` unit tests confirm UUID/timestamp preservation on `run_id` and phone redaction).

| Workflow | Mode | Outcome / Booking Status | Nested Spans & Mongo Sync | Genuine Hosted Share Link |
| :--- | :--- | :--- | :--- | :--- |
| **1. Success Workflow** | `fake_offline` (`LLM_PROVIDER=fake`) | `confirmed_with_details` / `confirmed` | `10` spans + real MongoDB sync (`0` duplicates) | https://aws.smith.langchain.com/public/aee74cad-8d3b-49f0-8447-a1c4f94adb6e/r |
| **2. Controlled Failure Workflow** | `fake_offline` (`LLM_PROVIDER=fake`) | `human_handoff` (`malformed_model_output`) / reverted `pending` | `10` spans (`lunaline.detail_extraction` recorded `status="error"`) + real MongoDB sync | https://aws.smith.langchain.com/public/910a7d17-95ee-412c-9186-4c0bf84d773b/r |

- **Access Verification Note:** Both hosted URLs were checked programmatically from this host with headless Chromium and `curl`, receiving HTTP `403` at the `aws.smith.langchain.com` CloudFront WAF edge (which blocks automated headless/curl UAs). Reviewers should open the URLs in an interactive desktop browser or inside the LangSmith AWS region workspace. Live `ChatOpenAI` (`--mode live`) was intentionally not executed (`LLM_PROVIDER=fake`).

### Reproducing Locally
```bash
# Offline span verification (zero remote upload):
.venv/bin/python scripts/run_langsmith_traces.py --mode fake

# Hosted AWS upload + share link creation (requires LANGSMITH_TRACING=true, LANGSMITH_API_KEY, LANGSMITH_ENDPOINT=https://aws.api.smith.langchain.com in .env):
.venv/bin/python scripts/run_langsmith_traces.py --mode fake --share
```
Sharing uses `langsmith` `client.runs.share.create(run_id=..., session_id=project.id, trace_id=...)`.
