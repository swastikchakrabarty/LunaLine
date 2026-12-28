"""Unit tests for MongoRepository schemas, correlation refs, and non-authoritative guards."""

from typing import Any

import pytest
from pydantic import ValidationError

from lunaline.repositories.mongo_repo import (
    AgentLogDoc,
    ExtractedPayloadDoc,
    MongoRepository,
    TranscriptTurnDoc,
)


class _FakeInsertResult:
    def __init__(self, inserted_id: str) -> None:
        self.inserted_id = inserted_id


class _FakeCursor:
    def __init__(self, items: list[dict[str, Any]]) -> None:
        self._items = items

    def sort(self, field: str, _direction: int) -> "_FakeCursor":
        self._items = sorted(self._items, key=lambda item: item[field])
        return self

    def __iter__(self):
        return iter(self._items)


class _FakeCollection:
    def __init__(self) -> None:
        self.docs: list[dict[str, Any]] = []
        self.indexes: list[list[tuple[str, int]]] = []

    def create_index(self, keys: list[tuple[str, int]], **_kwargs: Any) -> str:
        self.indexes.append(keys)
        return "idx"

    def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.docs:
            if all(doc.get(k) == v for k, v in query.items()):
                return doc
        return None

    def update_one(
        self,
        filter_doc: dict[str, Any],
        update_doc: dict[str, Any],
        *,
        upsert: bool = False,
    ) -> _FakeInsertResult:
        existing = self.find_one(filter_doc)
        if existing is not None:
            return _FakeInsertResult("")
        if upsert and "$setOnInsert" in update_doc:
            payload = dict(update_doc["$setOnInsert"])
            oid = f"id-{len(self.docs) + 1}"
            payload["_id"] = oid
            self.docs.append(payload)
            res = _FakeInsertResult(oid)
            res.upserted_id = oid  # type: ignore[attr-defined]
            return res
        return _FakeInsertResult("")

    def insert_one(self, doc: dict[str, Any]) -> _FakeInsertResult:
        self.docs.append(doc)
        return _FakeInsertResult(f"id-{len(self.docs)}")

    def find(self, query: dict[str, Any]) -> _FakeCursor:
        matched = [
            doc for doc in self.docs if all(doc.get(k) == v for k, v in query.items())
        ]
        return _FakeCursor(matched)


class _FakeAdmin:
    def command(self, name: str) -> dict[str, Any]:
        assert name == "ping"
        return {"ok": 1}


class _FakeClient:
    admin = _FakeAdmin()


class _FakeDatabase:
    def __init__(self) -> None:
        self.client = _FakeClient()
        self.collections: dict[str, _FakeCollection] = {}

    def __getitem__(self, name: str) -> _FakeCollection:
        return self.collections.setdefault(name, _FakeCollection())


def test_mongo_docs_reject_authoritative_booking_keys() -> None:
    with pytest.raises(ValidationError, match="authoritative booking state"):
        ExtractedPayloadDoc(
            call_id="call-1",
            intent="book_appointment",
            payload={"authoritative_booking_status": "confirmed"},
        )

    with pytest.raises(ValidationError, match="authoritative booking state"):
        AgentLogDoc(
            call_id="call-1",
            node="booking_flow",
            event="slot_check",
            details={"slot_is_available": True},
        )

    with pytest.raises(ValidationError, match="authoritative booking state"):
        TranscriptTurnDoc(
            call_id="call-1",
            turn_index=0,
            speaker="caller",
            text="Book me at 2pm",
            metadata={"schedule_lock": "locked"},
        )


def test_mongo_repository_serialization_and_index_contract() -> None:
    fake_db = _FakeDatabase()
    repo = MongoRepository(fake_db)  # type: ignore[arg-type]
    repo.ensure_indexes()

    assert repo.ping() is True
    assert len(fake_db[MongoRepository.TRANSCRIPTS_COLLECTION].indexes) == 1
    assert len(fake_db[MongoRepository.EXTRACTED_COLLECTION].indexes) == 2
    assert len(fake_db[MongoRepository.LOGS_COLLECTION].indexes) == 2

    repo.append_transcript_turn(
        TranscriptTurnDoc(call_id="call-99", turn_index=1, speaker="assistant", text="Reply")
    )
    repo.append_transcript_turn(
        TranscriptTurnDoc(call_id="call-99", turn_index=0, speaker="caller", text="Hello")
    )
    # Duplicate replay MUST NOT insert a second turn_index=0 document
    repo.append_transcript_turn(
        TranscriptTurnDoc(call_id="call-99", turn_index=0, speaker="caller", text="Hello")
    )
    transcript = repo.get_transcript("call-99")
    assert [t.turn_index for t in transcript] == [0, 1]

    repo.save_extracted_payload(
        ExtractedPayloadDoc(
            call_id="call-99",
            turn_index=1,
            intent="book_appointment",
            payload={"service_type": "Battery Diagnostic"},
            booking_id=7,
        )
    )
    repo.save_extracted_payload(
        ExtractedPayloadDoc(
            call_id="call-99",
            turn_index=1,
            intent="book_appointment",
            payload={"service_type": "Battery Diagnostic"},
            booking_id=7,
        )
    )
    extracted = repo.get_extracted_payloads("call-99")
    assert len(extracted) == 1
    assert extracted[0].booking_id == 7

    repo.append_agent_log(
        AgentLogDoc(
            call_id="call-99",
            event_key="call-99:turn:1:router:intent_classified",
            node="router",
            event="intent_classified",
            details={"confidence": 0.96},
        )
    )
    repo.append_agent_log(
        AgentLogDoc(
            call_id="call-99",
            event_key="call-99:turn:1:router:intent_classified",
            node="router",
            event="intent_classified",
            details={"confidence": 0.96},
        )
    )
    logs = repo.get_agent_logs("call-99")
    assert len(logs) == 1
    assert logs[0].event == "intent_classified"

