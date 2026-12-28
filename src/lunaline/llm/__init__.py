"""LLM provider abstraction and LangChain structured-output adapters."""

from lunaline.llm.base import DetailExtractionInput, DetailExtractorProtocol
from lunaline.llm.langchain_adapter import (
    FakeStructuredChatModel,
    LangChainDetailExtractor,
    build_detail_extractor,
)

__all__ = [
    "DetailExtractionInput",
    "DetailExtractorProtocol",
    "FakeStructuredChatModel",
    "LangChainDetailExtractor",
    "build_detail_extractor",
]

