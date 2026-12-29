# Luna Line — Final Release Hardening & Verification Report

**Date (UTC):** `2026-12-29`  
**Base Commit on `origin/main`:** `c34d434` (`Fix mobile layout and document release verification`, remote `https://github.com/swastikchakrabarty/LunaLine`)  
**Release Verdict:** **READY FOR SUBMISSION (Offline Fake Model Mode)** — All seven review findings are fixed and verified; live PostgreSQL `18.6` (`lunaline` + `lunaline_test`, `alembic check` clean) and live Docker MongoDB `8.0.40` (`lunaline-mongo` on `127.0.0.1:27017`, `GET /health -> 200 OK`) both pass cleanly; all **`58` backend tests (`0 failed, 0 skipped`)**, **`5` frontend Vitest UI tests (`0` ESLint errors, Vite build green)**, **live Chrome E2E verification (`0` unexpected console errors, `390x844` mobile parity)**, **two hosted AWS LangSmith traces (`fake_offline`, `10` spans each)**, and the updated **2:56 (`176.05s`) `1920x1080` H.264/AAC demo video (`artifacts/LunaLine_Demo.mp4`, kept outside Git)** are verified. Live `ChatOpenAI` invocation (`LLM_PROVIDER=openai_compatible`) remains **optional / intentionally not run** (`LLM_PROVIDER=fake`; zero paid API calls made).

---

## 1. Seven-Point Release Hardening Summary (Fixes 1–7)

| Fix | Scope & Key File(s) | Status | Verified Result |
| :--- | :--- | :--- | :--- |
| **Fix 1 — Release Evidence & Docs Sync** | [README.md](../../README.md), [docs/SUBMISSION_CHECKLIST.md](../../docs/SUBMISSION_CHECKLIST.md), [docs/TRACE_GUIDE.md](../../docs/TRACE_GUIDE.md), [docs/TEST_MATRIX.md](../../docs/TEST_MATRIX.md), [docs/PHASE_5_REPORT.md](../../docs/PHASE_5_REPORT.md), [docs/PHASE_4_REPORT.md](../../docs/PHASE_4_REPORT.md), [FINAL_REPORT.md](FINAL_REPORT.md) | **PASS** | Replaced stale `4a8c5dd` & Mongo/LangSmith blocked status with verified `c34d434` baseline, live Docker Mongo `8`, `58` passed / `0` skipped tests, AWS endpoint (`aws.api.smith.langchain.com`), `fake_offline` hosted trace links, and honest optional `ChatOpenAI` status. |
| **Fix 2 — Broken GitHub `file://` Links** | [README.md](../../README.md), `docs/*.md`, `artifacts/final-verification/*.md` | **PASS** | Converted all machine-specific `file://` absolute links into verified relative repository links (`0` leftover absolute links, `0` broken local links); untracked `artifacts/LunaLine_Demo.mp4` documented separately rather than linked inside Git. |
| **Fix 3 — Safe Reproducible Setup & Loopback** | [README.md](../../README.md), [docker-compose.yml](../../docker-compose.yml) | **PASS** | Changed `.env` instructions to non-overwriting `[ -f .env ] || cp .env.example .env`; separated fresh setup vs daily run; bound Docker PG/Mongo/API ports strictly to `127.0.0.1`; documented tested Kali PG 18 + loopback `lunaline-mongo` setup. |
| **Fix 4 — Updated 3-Min Demo Video & Evidence** | `artifacts/LunaLine_Demo.mp4` (gitignored), [demo-narration-script.md](demo-narration-script.md) | **PASS** | Minimally updated Segments `0`, `5`, and `6` from live `lunaline_test` + live Docker Mongo `8` captures, real `https://aws.smith.langchain.com/public/.../r` evidence cards, and `58 passed`; verified `176.05s` (`02:56`), `1920x1080` H.264/AAC via bounded GStreamer probe (`6,024,705` bytes). |
| **Fix 5 — Cancelled Booking & Non-Repeatable Presets** | [call_simulation_service.py](../../src/lunaline/services/call_simulation_service.py), [routes.py](../../src/lunaline/api/routes.py), [scheduler_service.py](../../src/lunaline/services/scheduler_service.py), [App.tsx](../../frontend/src/App.tsx), [PhoneSimulator.tsx](../../frontend/src/components/PhoneSimulator.tsx), [presets.ts](../../frontend/src/scenarios/presets.ts) | **PASS** | `start_call` rejects `cancelled` visits with `409 Conflict` (`InvalidCallStateError`) without mutating DB or calling telephony; `PhoneSimulator` excludes cancelled visits from dropdown and disables `Start Call`/`No Answer` when ineligible; presets use `preferredBookingRef`, block repeats cleanly, and fixed `5. Full Slot Conflict` distinct target resolution caught during live E2E. |
| **Fix 6 — Reschedule UX, Issue vs Service & Tech Compatibility** | [compatibility.py](../../src/lunaline/services/compatibility.py), [call_simulation_service.py](../../src/lunaline/services/call_simulation_service.py), [scheduler_service.py](../../src/lunaline/services/scheduler_service.py), [ScheduleAndWaitlist.tsx](../../frontend/src/components/ScheduleAndWaitlist.tsx), [TranscriptInspector.tsx](../../frontend/src/components/TranscriptInspector.tsx) | **PASS** | Preserves immutable `bookings.service_type` and flags category mismatches (`service_classification_mismatch` handoff, e.g., Neha Kapoor `BK-1009` `Microwave Heating Check` vs washing machine leak); renders `Original service:`, discrepancy banner, and `RULE_RESCHEDULE_PENDING_DECISION`; waitlist tie-breaks by specialty compatibility and annotates cross-specialty moves explicitly. |
| **Fix 7 — Trace Redaction & Opt-Out PII Privacy** | [tracing.py](../../src/lunaline/observability/tracing.py), [call_simulation_service.py](../../src/lunaline/services/call_simulation_service.py), [test_langsmith_tracing.py](../../tests/unit/test_langsmith_tracing.py) | **PASS** | Stashes canonical UUIDs and ISO timestamps before `_PHONE_RE` and skips safe identifier keys (`run_id`, `trace_id`, `call_id`, refs) while scrubbing actual phones/emails/DB URIs/secrets; `CustomerOptedOutError` omits raw `customer.phone`. |

---

## 2. Hardening Edge-Case Tests (`A–J`) & Mandatory Matrix Results

### New & Updated Tests Verified
- **Backend Hardening Suite (`tests/integration/test_hardening_edge_cases.py`, `5 passed`):**
  1. `test_edge_a_cancelled_booking_start_call_blocked_with_409` — Cancelled visit rejected before telephony/DB mutation (`409`).
  2. `test_edge_b_idempotency_conflicting_payloads_rejected_and_exact_replay_preserved` — Exact `call_attempt_id` / `idempotency_key` / reschedule / handoff resolution replays preserved; mismatched payload/booking conflicts rejected cleanly with `409`.
  3. `test_edge_c_neha_issue_vs_service_preserved_and_flagged_without_reassign` — `BK-1009` preserves `Microwave Heating Check` & `tech-03`, stores extracted washing-machine leak separately, and queues `service_classification_mismatch` for review.
  4. `test_edge_d_waitlist_specialty_tiebreak_inactive_tech_empty_waitlist_and_full_slots` — Deterministic priority + FIFO + specialty tie-break, zero overlap, ignores inactive techs, graceful empty waitlist.
  5. `test_edge_h_i_dst_date_validation_duration_limits_and_live_dual_db_health` — Cross-timezone IST/UTC boundaries, invalid `Feb 30`, `end <= start` validation, and live PostgreSQL + Docker MongoDB `GET /health -> 200 OK`.
- **LangSmith UUID & PII Unit Tests (`tests/unit/test_langsmith_tracing.py`, `5 passed`):** Verifies canonical UUID `run_id`/`trace_id` & ISO timestamps remain uncorrupted alongside full PII/secret scrubbing.
- **Frontend Component Tests (`frontend/src/App.test.tsx`, `5 passed`):** Added Fix 5/6 coverage for `Original service:` + discrepancy alerts, non-repeatable preset error banner, cancelled booking exclusion, and disabled simulator actions when zero eligible bookings remain.
- **Live MongoDB Tests (`tests/integration/test_mongodb_integration.py`, `2 passed, 0 skipped`):** Executed cleanly against Docker MongoDB `8.0.40` (`127.0.0.1:27017`).

### Eight Mandatory Assignment Scenarios
All 8 scenarios verified across [docs/TEST_MATRIX.md](../../docs/TEST_MATRIX.md) (EN & Hindi PG integration + live Chrome UI presets, `0` console errors):
1. **Input `7`** (`RULE_INVALID_INPUT_HANDOFF`) — **PASS**
2. **No Answer** (`RULE_NO_ANSWER_PRESERVE`) — **PASS**
3. **Changed Mind** (`RULE_CHANGED_MIND_CLEAR`) — **PASS**
4. **After Lunch Maybe** (`RULE_AMBIGUOUS_TIME_HANDOFF`, `preferred_window_start=NULL`) — **PASS**
5. **Full Slot Conflict** (GiST collision + `Preserved Original` + open IST alternatives) — **PASS**
6. **Burning Smell Hazard** (`RULE_URGENT_HAZARD_ESCALATION`, zero DIY advice) — **PASS**
7. **Unknown Repair Price** (`RULE_FAQ_ABSTAIN_HANDOFF`, zero invented ₹ figures) — **PASS**
8. **Do Not Call Again** (`do_not_call=true`, `409` block without raw phone) — **PASS**

---

## 3. Exact Verified Counts, Hosted Traces & Evidence Summary

- **Alembic Check (`lunaline` + `lunaline_test`):** `No new upgrade operations detected.` (`alembic upgrade head` verified; primary `lunaline` DB preserved untouched at `customers=14, technicians=3, bookings=10, waiting_list_customers=4`, and isolated `lunaline_test` clean seed confirmed `14/3/10 pending/4`).
- **Backend (`pytest -v`):** **`58 passed, 0 failed, 0 skipped`** (`15.95s` against live PostgreSQL `18.6` + Docker MongoDB `8.0.40`).
- **Frontend (`cd frontend && npm run lint && npm run build && npm test`):** **`0` ESLint errors**, TypeScript + Vite production build green (`3.04s`, `198.91 kB`), **`5 passed`** (`Vitest`, `5.57s`).
- **Live Chrome E2E (`browser-e2e-report.json`):** **`10` scenario/feature suites PASS** (`1440x960` desktop + `390x844` mobile `scrollWidth=390 <= 390`, `0` unexpected console errors, `GET /health -> 200`, `MongoDB: Live`, Fix 5 preset/opt-out/cancelled guards, Fix 6 `BK-1009` mismatch & `RULE_RESCHEDULE_PENDING_DECISION`). Evidence saved in [browser-e2e-report.json](browser-e2e-report.json).
- **Live MongoDB & Health:** See [mongodb-status.md](mongodb-status.md) (`ping: {'ok': 1.0}`, Mongo `8.0.40`, `test_mongodb_integration.py` `2/2`, cross-DB correlation `HND-1CC2DBA448` verified).
- **Hosted AWS LangSmith Traces (`fake_offline`, `lunaline-evaluation`, `aws.api.smith.langchain.com`):** See [langsmith-traces.md](langsmith-traces.md):
  - **Success (`10` spans + Mongo sync):** https://aws.smith.langchain.com/public/aee74cad-8d3b-49f0-8447-a1c4f94adb6e/r
  - **Controlled Failure (`10` spans + `malformed_model_output` error span):** https://aws.smith.langchain.com/public/910a7d17-95ee-412c-9186-4c0bf84d773b/r
  - *(Note: Programmatic checks from headless Chrome & `curl` received HTTP `403` at CloudFront edge; open interactively in desktop browser or AWS LangSmith console.)*
- **Demo Video (`artifacts/LunaLine_Demo.mp4`, outside Git):** **`176.05s` (`02:56`)**, **`1920x1080` H.264 + AAC (`22050 Hz`)**, **`6,024,705` bytes**, scene log in [demo-narration-script.md](demo-narration-script.md).
- **Known Limitations:** `LLM_PROVIDER=fake` (`FakeStructuredChatModel`) used cleanly across tests and hosted traces; optional live `ChatOpenAI` invocation intentionally skipped without paid spend; real customer telephony remains disabled behind `MockTelephonyProvider`.
