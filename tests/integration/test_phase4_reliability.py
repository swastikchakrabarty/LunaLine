"""Phase 4 reliability tests: Mongo outage/recovery zero-duplicate replay, /health truth, and trace CLI."""

import sys
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from lunaline.config import Settings
from lunaline.contracts import CallTurnInputRequest, EndToEndScenarioRequest
from lunaline.llm.langchain_adapter import FakeStructuredChatModel, LangChainDetailExtractor
from lunaline.main import create_app
from lunaline.repositories.mongo_repo import MongoRepository
from lunaline.services.call_simulation_service import CallSimulationService
from lunaline.telephony import MockTelephonyProvider

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.run_langsmith_traces import run_trace_workflows  # noqa: E402


class _FakeUpsertResult:
    def __init__(self, upserted_id: str | None) -> None:
        self.upserted_id = upserted_id


class _InMemUpsertCollection:
    """In-memory test double faithfully implementing PyMongo update_one upsert semantics."""

    def __init__(self, *, fail_after_writes: int | None = None) -> None:
        self.docs: list[dict[str, Any]] = []
        self._fail_after = fail_after_writes
        self._writes = 0

    def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for d in self.docs:
            if all(d.get(k) == v for k, v in query.items()):
                return d
        return None

    def update_one(
        self,
        filter_doc: dict[str, Any],
        update_doc: dict[str, Any],
        *,
        upsert: bool = False,
    ) -> _FakeUpsertResult:
        self._writes += 1
        if self._fail_after is not None and self._writes > self._fail_after:
            raise ConnectionError("Simulated transient MongoDB outage mid-sync")
        existing = self.find_one(filter_doc)
        if existing is not None:
            return _FakeUpsertResult(None)
        if upsert and "$setOnInsert" in update_doc:
            payload = dict(update_doc["$setOnInsert"])
            oid = f"id-{len(self.docs) + 1}"
            payload["_id"] = oid
            self.docs.append(payload)
            return _FakeUpsertResult(oid)
        return _FakeUpsertResult(None)

    def insert_one(self, doc: dict[str, Any]) -> Any:
        self.docs.append(dict(doc))
        return type("Res", (), {"inserted_id": f"id-{len(self.docs)}"})()

    def find(self, query: dict[str, Any]) -> Any:
        matched = [d for d in self.docs if all(d.get(k) == v for k, v in query.items())]

        class _Cur:
            def __init__(self, rows: list[dict[str, Any]]) -> None:
                self._rows = rows

            def sort(self, field: str, _dir: int) -> "_Cur":
                self._rows = sorted(self._rows, key=lambda r: r[field])
                return self

            def __iter__(self):
                return iter(self._rows)

        return _Cur(matched)


class _InMemUpsertDB:
    def __init__(self, *, log_fail_after: int | None = None) -> None:
        self.cols: dict[str, _InMemUpsertCollection] = {
            MongoRepository.TRANSCRIPTS_COLLECTION: _InMemUpsertCollection(),
            MongoRepository.EXTRACTED_COLLECTION: _InMemUpsertCollection(),
            MongoRepository.LOGS_COLLECTION: _InMemUpsertCollection(fail_after_writes=log_fail_after),
        }

    def __getitem__(self, name: str) -> _InMemUpsertCollection:
        return self.cols[name]


@pytest.mark.postgres
def test_outage_partial_failure_recovery_and_zero_duplicate_replay(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    extractor = LangChainDetailExtractor(FakeStructuredChatModel(), provider_name="fake")
    telephony = MockTelephonyProvider()

    # Phase A: Simulate partial failure where transcript writes succeed cleanly,
    # then agent_logs raises ConnectionError mid-sync!
    partial_db = _InMemUpsertDB(log_fail_after=0)
    partial_repo = MongoRepository(partial_db)  # type: ignore[arg-type]

    partial_svc = CallSimulationService(
        settings=test_settings,
        telephony=telephony,
        extractor=extractor,
        mongo_repo=partial_repo,
    )
    with seeded_pg() as session:
        res = partial_svc.run_scenario(
            session,
            EndToEndScenarioRequest(
                booking_id=1,
                run_id="run-p4-outage",
                call_attempt_id="att-p4-outage",
                turns=[
                    CallTurnInputRequest(input_type="dtmf", dtmf_key="1", idempotency_key="o1"),
                    CallTurnInputRequest(
                        input_type="text",
                        text="There is a burning smell from washer",
                        idempotency_key="o2",
                    ),
                ],
            ),
        )
        assert res.status == "degraded"
        assert res.final_state.call_response.mongo_sync_status == "failed"
        call_id = res.final_state.call_response.call_id

    # Transcripts were partially written before failure, logs failed cleanly
    assert len(partial_repo.get_transcript(call_id)) == 5
    assert len(partial_repo.get_agent_logs(call_id)) == 0

    # Phase B: Recover MongoDB (remove log fault injection) & replay sync TWICE
    partial_db.cols[MongoRepository.LOGS_COLLECTION]._fail_after = None
    recovered_svc = CallSimulationService(
        settings=test_settings,
        telephony=telephony,
        extractor=extractor,
        mongo_repo=partial_repo,
    )
    with seeded_pg() as session:
        first_sync = recovered_svc.sync_pending_to_mongo(session, call_id)
        second_sync = recovered_svc.sync_pending_to_mongo(session, call_id)
        assert first_sync.mongo_synced is True
        assert second_sync.mongo_synced is True

    # Verify ZERO duplicates across transcripts, extracted payloads, and agent logs
    assert len(partial_repo.get_transcript(call_id)) == 5
    assert len(partial_repo.get_extracted_payloads(call_id)) == 2
    logs = partial_repo.get_agent_logs(call_id)
    assert len(logs) == 3
    handoff_logs = partial_repo.query_human_handoff_logs(call_id=call_id)
    assert len(handoff_logs) >= 1


@pytest.mark.postgres
def test_health_endpoint_200_only_when_both_dbs_reachable(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        class _HealthyMongoClient:
            class admin:
                @staticmethod
                def command(_name: str) -> dict[str, int]:
                    return {"ok": 1}

        class _UnreachableMongoClient:
            class admin:
                @staticmethod
                def command(_name: str) -> dict[str, int]:
                    raise ConnectionError("mongo down")

        # Unreachable Mongo -> explicit 503 degraded
        app.state.mongo_client = _UnreachableMongoClient()
        bad = client.get("/health")
        assert bad.status_code == 503
        assert bad.json()["status"] == "degraded"
        assert bad.json()["postgres"]["ok"] is True
        assert bad.json()["mongo"]["ok"] is False

        # Reachable PostgreSQL + Mongo -> 200 ok
        app.state.mongo_client = _HealthyMongoClient()
        good = client.get("/health")
        assert good.status_code == 200
        assert good.json()["status"] == "ok"
        assert good.json()["postgres"]["ok"] is True
        assert good.json()["mongo"]["ok"] is True


@pytest.mark.postgres
def test_langsmith_trace_cli_produces_success_and_controlled_failure_offline(
    pg_migrated,
    test_settings: Settings,
) -> None:
    summary = run_trace_workflows(
        mode="fake",
        share=False,
        use_test_db=True,
        settings=test_settings.model_copy(update={"langsmith_tracing": False, "langsmith_api_key": None}),
    )
    assert summary["langsmith_live_enabled"] is False
    assert summary["llm_provider_mode"] == "fake_offline"

    succ = summary["workflows"]["success"]
    assert succ["booking_status"] == "confirmed"
    assert succ["outcome"] == "confirmed_with_details"
    assert succ["span_count"] >= 5

    fail = summary["workflows"]["controlled_failure"]
    assert fail["booking_status"] == "pending"
    assert fail["outcome"] == "human_handoff"
    assert fail["handoff_reason"] == "malformed_model_output"
    model_errs = [s for s in fail["recorded_error_spans"] if s["name"] == "lunaline.detail_extraction"]
    assert len(model_errs) == 1
    assert "Malformed LLM structured output" in model_errs[0]["error"]
    mongo_errs = [s for s in fail["recorded_error_spans"] if s["name"] == "lunaline.mongo_sync"]
    if summary["mongo_reachable"]:
        assert mongo_errs == []
    else:
        assert len(mongo_errs) >= 1

