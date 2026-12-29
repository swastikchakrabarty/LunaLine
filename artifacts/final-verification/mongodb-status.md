# MongoDB Live Verification Status

**Status:** **VERIFIED LIVE (`Docker MongoDB 8.0.40`, `127.0.0.1:27017`)**

## Environment Verified (Kali Rolling + Loopback Container)
- Docker container `lunaline-mongo` (`mongo:8`) running server **`8.0.40`**, bound strictly to **`127.0.0.1:27017`** with persistent Docker volume `lunaline-mongo-data`.
- Native Kali `mongodb` package intentionally **not** required or installed.
- `MongoClient(uri).admin.command("ping")` returns `{'ok': 1.0}`.

## Live Health, Pytest & Query Evidence
- **`GET /health`** returns **`200 OK`** with `status: "ok"`, `postgres: {"ok": true, "detail": "reachable"}`, and `mongo: {"ok": true, "detail": "reachable"}`.
- **Both previously skipped `@pytest.mark.mongo` integration tests now PASS (`2/2`, `0` skipped)** in `tests/integration/test_mongodb_integration.py`, plus full suite total **`58 passed, 0 failed, 0 skipped`**:
  1. `test_live_mongodb_transcripts_payloads_and_logs` — **PASSED**
  2. `test_live_mongodb_and_postgres_call_correlation` — **PASSED**
- **Real Collection Counts & Cross-Database Correlation (`lunaline_test` post-E2E):**
  - Collections verified live: `call_transcripts: 257`, `extracted_payloads: 101`, `agent_logs: 206`
  - `MongoRepository.query_human_handoff_logs(limit=5)` returned `5` real escalated documents including:
    `call_id='call-case-6-burning-smell-my8ila2z-pbnx'`, `node='detail_agent'`, `level='WARNING'`, `event='urgent_escalation'`, `booking_id=6`
  - Matching PostgreSQL row in `human_handoffs`:
    `handoff_ref='HND-1CC2DBA448'`, `reason_code='urgent_appliance_hazard'`, `status='open'`, `booking_id=6`, `call_id='call-case-6-burning-smell-my8ila2z-pbnx'`
- Authoritative-key rejection (PostgreSQL stays sole booking/schedule authority) and idempotent `$setOnInsert` upsert replay remain verified without duplicate documents.
