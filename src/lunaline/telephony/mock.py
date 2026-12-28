"""Deterministic in-memory mock telephony provider for tests and local simulation."""

from threading import Lock
from typing import Any

from pydantic import BaseModel, Field

from lunaline.telephony.base import CallEndReceipt, InboundTurn, OutboundTurn


class _MockInboundPayload(BaseModel):
    call_id: str = Field(min_length=1, max_length=64)
    caller_phone: str = Field(min_length=4, max_length=32)
    utterance: str = Field(min_length=1)
    turn_index: int | None = Field(default=None, ge=0)


class MockTelephonyProvider:
    """Thread-safe mock telephony provider requiring zero external credentials."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._inbound_history: dict[str, list[InboundTurn]] = {}
        self._outbound_history: dict[str, list[OutboundTurn]] = {}
        self._ended_calls: dict[str, CallEndReceipt] = {}

    @property
    def provider_name(self) -> str:
        return "mock"

    def is_ready(self) -> bool:
        return True

    def normalize_inbound(self, raw_payload: dict[str, Any]) -> InboundTurn:
        parsed = _MockInboundPayload.model_validate(raw_payload)
        with self._lock:
            turns = self._inbound_history.setdefault(parsed.call_id, [])
            turn_index = parsed.turn_index if parsed.turn_index is not None else len(turns)
            normalized = InboundTurn(
                call_id=parsed.call_id,
                caller_phone=parsed.caller_phone,
                utterance=parsed.utterance.strip(),
                turn_index=turn_index,
                provider=self.provider_name,
            )
            turns.append(normalized)
            return normalized

    def format_outbound(self, turn: OutboundTurn) -> dict[str, Any]:
        with self._lock:
            self._outbound_history.setdefault(turn.call_id, []).append(turn)
        return {
            "provider": self.provider_name,
            "call_id": turn.call_id,
            "message": turn.message,
            "should_hangup": turn.should_hangup,
            "transfer_to": turn.transfer_to,
        }

    def end_call(self, call_id: str, reason: str = "completed") -> CallEndReceipt:
        receipt = CallEndReceipt(call_id=call_id, provider=self.provider_name, reason=reason)
        with self._lock:
            self._ended_calls[call_id] = receipt
        return receipt

    def get_inbound_history(self, call_id: str) -> list[InboundTurn]:
        with self._lock:
            return list(self._inbound_history.get(call_id, []))

    def get_outbound_history(self, call_id: str) -> list[OutboundTurn]:
        with self._lock:
            return list(self._outbound_history.get(call_id, []))

    def get_end_receipt(self, call_id: str) -> CallEndReceipt | None:
        with self._lock:
            return self._ended_calls.get(call_id)

    def reset(self) -> None:
        with self._lock:
            self._inbound_history.clear()
            self._outbound_history.clear()
            self._ended_calls.clear()

