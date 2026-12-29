# LangSmith Hosted Trace Verification

**Hosted Upload Status:** **VERIFIED (`aws.api.smith.langchain.com`, AWS-hosted LangSmith region)**  
**Project:** `lunaline-evaluation`  
**Model Mode:** `fake_offline` (`LLM_PROVIDER=fake`, synthetic inputs only, real Docker MongoDB `8` sync)

## Configuration & Privacy Safeguards Verified
- Configured privately via `.env` (gitignored, never printed/committed): `LANGSMITH_TRACING=true`, `LANGSMITH_ENDPOINT=https://aws.api.smith.langchain.com`, `LANGSMITH_PROJECT=lunaline-evaluation`, `LLM_PROVIDER=fake`.
- **Fix 7 Field-Aware PII Redaction (`src/lunaline/observability/tracing.py`):**
  - Masks phones, emails, passwords, API keys, tokens, and DB URIs cleanly (`[REDACTED_PHONE:***0201]`, `[REDACTED_EMAIL]`, `[REDACTED_DB_URI]`).
  - Preserves canonical UUIDs (`run_id`, `trace_id`), ISO timestamps, booking/decision/handoff refs, and `idempotency_key` cleanly without partial UUID corruption (`tests/unit/test_langsmith_tracing.py`: **`5 passed`**).
  - `CustomerOptedOutError` omits raw `customer.phone` from error responses and logs.

## Genuine Hosted AWS LangSmith Traces

| Workflow | Mode & Persistence | Outcome / Booking Status | Spans & Safety Detail | Genuine Hosted URL |
| :--- | :--- | :--- | :--- | :--- |
| **1. Success Workflow** | `fake_offline`, real PG + real Docker MongoDB `8` | `confirmed_with_details` / `confirmed` | `10` nested spans (`lunaline.call_workflow` -> `calling_agent`, `detail_agent`, `scheduler_persistence`, `mongo_sync`) | https://aws.smith.langchain.com/public/aee74cad-8d3b-49f0-8447-a1c4f94adb6e/r |
| **2. Controlled Failure / Human Handoff** | `fake_offline`, real PG + real Docker MongoDB `8` | `human_handoff` (`malformed_model_output`) / reverted `pending` | `10` nested spans (`lunaline.detail_extraction` recorded `status="error"`; zero false confirm) | https://aws.smith.langchain.com/public/910a7d17-95ee-412c-9186-4c0bf84d773b/r |

- **Public Link Check Observation:** Checking both `https://aws.smith.langchain.com/public/.../r` URLs from automated headless Chromium and `curl` on this host returned **HTTP `403`** at the CloudFront WAF edge (`Request blocked`), so anonymous desktop browser rendering was not verifiable via headless CLI here. Reviewers should open both URLs in an interactive desktop browser or inside the AWS LangSmith region console.
- **Live ChatOpenAI Invocation:** Intentionally **not executed** (`LLM_PROVIDER=fake`; no paid LLM API calls incurred).
