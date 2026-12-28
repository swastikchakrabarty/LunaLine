"""MongoDB repository for flexible call transcripts, extracted JSON, and agent logs.

Authoritative booking status and slot availability never live here (ADR-02).
"""

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from pymongo import ASCENDING
from pymongo.database import Database

_FORBIDDEN_AUTHORITATIVE_KEYS = frozenset(
    {
        "authoritative_booking_status",
        "authoritative_slot_status",
        "schedule_lock",
        "slot_is_available",
    }
)


def _reject_authoritative_keys(data: dict[str, Any]) -> dict[str, Any]:
    overlap = _FORBIDDEN_AUTHORITATIVE_KEYS.intersection(data.keys())
    if overlap:
        raise ValueError(
            f"MongoDB must not store authoritative booking state keys: {sorted(overlap)}"
        )
    return data


class TranscriptTurnDoc(BaseModel):
    """Append-only transcript turn stored in MongoDB `call_transcripts`."""

    call_id: str = Field(min_length=1, max_length=64)
    turn_index: int = Field(ge=0)
    speaker: Literal["caller", "assistant", "system"]
    text: str = Field(min_length=1)
    provider: str = Field(default="mock", min_length=1)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @field_validator("metadata")
    @classmethod
    def check_metadata(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _reject_authoritative_keys(value)


class ExtractedPayloadDoc(BaseModel):
    """Variable-shape extracted JSON stored in MongoDB `extracted_payloads`."""

    call_id: str = Field(min_length=1, max_length=64)
    turn_index: int | None = Field(default=None, ge=0)
    schema_version: str = Field(default="v1")
    intent: str = Field(min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)
    booking_id: int | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @field_validator("payload")
    @classmethod
    def check_payload(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _reject_authoritative_keys(value)


class AgentLogDoc(BaseModel):
    """Structured diagnostic agent event stored in MongoDB `agent_logs`."""

    call_id: str = Field(min_length=1, max_length=64)
    event_key: str | None = Field(default=None, max_length=160)
    node: str = Field(min_length=1)
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    event: str = Field(min_length=1)
    details: dict[str, Any] = Field(default_factory=dict)
    booking_id: int | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @field_validator("details")
    @classmethod
    def check_details(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _reject_authoritative_keys(value)


class MongoRepository:
    """Repository managing call transcripts, extracted JSON, and agent logs."""

    TRANSCRIPTS_COLLECTION = "call_transcripts"
    EXTRACTED_COLLECTION = "extracted_payloads"
    LOGS_COLLECTION = "agent_logs"

    def __init__(self, database: Database[dict[str, Any]]) -> None:
        self._db = database
        self.transcripts = database[self.TRANSCRIPTS_COLLECTION]
        self.extracted_payloads = database[self.EXTRACTED_COLLECTION]
        self.agent_logs = database[self.LOGS_COLLECTION]

    def ensure_indexes(self) -> None:
        """Create unique & lookup indexes preventing duplicate replay documents in MongoDB."""
        self.transcripts.create_index(
            [("call_id", ASCENDING), ("turn_index", ASCENDING)],
            unique=True,
        )
        self.extracted_payloads.create_index([("call_id", ASCENDING), ("created_at", ASCENDING)])
        self.extracted_payloads.create_index(
            [("call_id", ASCENDING), ("turn_index", ASCENDING)],
            unique=True,
            partialFilterExpression={"turn_index": {"$type": "number"}},
        )
        self.agent_logs.create_index([("call_id", ASCENDING), ("created_at", ASCENDING)])
        self.agent_logs.create_index(
            [("call_id", ASCENDING), ("event_key", ASCENDING)],
            unique=True,
            partialFilterExpression={"event_key": {"$type": "string"}},
        )

    def ping(self) -> bool:
        """Verify MongoDB responsiveness for this repository's client."""
        result = self._db.client.admin.command("ping")
        return result.get("ok") == 1

    def _upsert_idempotent(
        self,
        collection: Any,
        filter_doc: dict[str, Any] | None,
        payload: dict[str, Any],
    ) -> str:
        if filter_doc is not None and hasattr(collection, "update_one"):
            res = collection.update_one(filter_doc, {"$setOnInsert": payload}, upsert=True)
            oid = getattr(res, "upserted_id", None)
            if oid is not None:
                return str(oid)
            existing = collection.find_one(filter_doc) if hasattr(collection, "find_one") else None
            return str(existing.get("_id", "")) if isinstance(existing, dict) else ""
        inserted = collection.insert_one(payload)
        return str(inserted.inserted_id)

    def append_transcript_turn(self, doc: TranscriptTurnDoc) -> str:
        return self._upsert_idempotent(
            self.transcripts,
            {"call_id": doc.call_id, "turn_index": doc.turn_index},
            doc.model_dump(),
        )

    def get_transcript(self, call_id: str) -> list[TranscriptTurnDoc]:
        cursor = self.transcripts.find({"call_id": call_id}).sort("turn_index", ASCENDING)
        return [TranscriptTurnDoc.model_validate(raw) for raw in cursor]

    def save_extracted_payload(self, doc: ExtractedPayloadDoc) -> str:
        filt = (
            {"call_id": doc.call_id, "turn_index": doc.turn_index}
            if doc.turn_index is not None
            else None
        )
        return self._upsert_idempotent(self.extracted_payloads, filt, doc.model_dump())

    def get_extracted_payloads(self, call_id: str) -> list[ExtractedPayloadDoc]:
        cursor = self.extracted_payloads.find({"call_id": call_id}).sort("created_at", ASCENDING)
        return [ExtractedPayloadDoc.model_validate(raw) for raw in cursor]

    def append_agent_log(self, doc: AgentLogDoc) -> str:
        filt = (
            {"call_id": doc.call_id, "event_key": doc.event_key}
            if doc.event_key is not None
            else None
        )
        return self._upsert_idempotent(self.agent_logs, filt, doc.model_dump())

    def get_agent_logs(self, call_id: str) -> list[AgentLogDoc]:
        cursor = self.agent_logs.find({"call_id": call_id}).sort("created_at", ASCENDING)
        return [AgentLogDoc.model_validate(raw) for raw in cursor]

    def query_human_handoff_logs(
        self,
        *,
        call_id: str | None = None,
        limit: int = 50,
    ) -> list[AgentLogDoc]:
        """Return correlated warning/decision logs for escalated human-handoff cases."""
        query: dict[str, Any] = {"level": "WARNING"}
        if call_id is not None:
            query["call_id"] = call_id
        cursor = self.agent_logs.find(query).sort("created_at", ASCENDING)
        rows = [AgentLogDoc.model_validate(raw) for raw in cursor]
        return rows[-limit:]

