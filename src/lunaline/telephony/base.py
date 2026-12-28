"""Telephony provider protocol decoupling business logic from paid carrier SDKs."""

from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, Field


class InboundTurn(BaseModel):
    """Normalized inbound turn delivered by any telephony provider."""

    call_id: str = Field(min_length=1, max_length=64)
    caller_phone: str = Field(min_length=4, max_length=32)
    utterance: str = Field(min_length=1)
    turn_index: int = Field(default=0, ge=0)
    provider: str = Field(min_length=1)
    received_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class OutboundTurn(BaseModel):
    """Normalized outbound reply handed back to the telephony provider."""

    call_id: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1)
    should_hangup: bool = False
    transfer_to: str | None = None


class CallEndReceipt(BaseModel):
    """Confirmation returned when a call session terminates."""

    call_id: str
    provider: str
    reason: str
    ended_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


@runtime_checkable
class TelephonyProvider(Protocol):
    """Abstract contract implemented by MockTelephonyProvider and real carrier adapters."""

    @property
    def provider_name(self) -> str:
        """Identifier of the active telephony adapter."""

    def normalize_inbound(self, raw_payload: dict[str, Any]) -> InboundTurn:
        """Convert a provider-specific inbound payload into a normalized InboundTurn."""

    def format_outbound(self, turn: OutboundTurn) -> dict[str, Any]:
        """Format a normalized OutboundTurn into the provider's response format."""

    def end_call(self, call_id: str, reason: str = "completed") -> CallEndReceipt:
        """Signal end-of-call handling for a call session."""

    def is_ready(self) -> bool:
        """Report whether the telephony provider is configured and ready."""

