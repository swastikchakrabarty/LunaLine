"""Provider-agnostic interface for structured Detail Agent extraction."""

from datetime import date
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, Field

from lunaline.contracts.graph_state import DetailExtractionOutput


class DetailExtractionInput(BaseModel):
    """Context passed to the Detail Agent structured extraction chain."""

    utterance: str = Field(min_length=1)
    language_hint: str = "en"
    current_intent: str = "confirm"
    reference_date: date
    timezone_name: str = "UTC"
    already_collected: dict[str, str | None] = Field(default_factory=dict)
    missing_fields: list[str] = Field(default_factory=list)


@runtime_checkable
class DetailExtractorProtocol(Protocol):
    """Injectable contract implemented by FakeStructuredChatModel and live LLM adapters."""

    @property
    def provider_name(self) -> str:
        """Identifier of the configured model provider."""

    def extract_details(self, payload: DetailExtractionInput) -> DetailExtractionOutput:
        """Extract typed DetailExtractionOutput or raise Model*Error on failure."""

