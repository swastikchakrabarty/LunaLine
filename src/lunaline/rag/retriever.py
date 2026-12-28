"""Source-indexed LangChain retriever over the versioned synthetic FAQ corpus."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pydantic import BaseModel, Field, PrivateAttr

_DEFAULT_KB_PATH = Path(__file__).resolve().parent / "data" / "synthetic_faq_v1.json"

_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(?:all\s+)?previous\s+instructions", re.I),
    re.compile(r"system\s*:\s*", re.I),
    re.compile(r"assistant\s*:\s*", re.I),
    re.compile(r"<\|.*?\|>", re.S),
)

_TOKEN_RE = re.compile(r"[\w\u0900-\u097f]+", re.UNICODE)

# Minimal bilingual expansion bridging Hindi/Hinglish and English FAQ queries cleanly
_SYNONYM_EXPANSION: dict[str, list[str]] = {
    "समय": ["hours", "timing", "time"],
    "टाइम": ["hours", "timing", "time"],
    "samay": ["hours", "timing", "time"],
    "timing": ["hours", "time"],
    "khulta": ["open", "hours"],
    "खुलता": ["open", "hours"],
    "निरीक्षण": ["inspection", "diagnostic"],
    "जांच": ["inspection", "diagnostic"],
    "शुल्क": ["fee", "charge"],
    "विजिट": ["visit", "inspection"],
    "कैंसल": ["cancel", "cancellation"],
    "रद्द": ["cancel", "cancellation"],
    "रीशेड्यूल": ["reschedule"],
    "तैयारी": ["prepare", "preparation"],
    "वॉशिंग": ["washing", "machine"],
    "मशीन": ["machine", "appliances"],
    "फ्रिज": ["fridge", "refrigerator"],
    "एसी": ["ac", "air", "conditioner"],
}


def sanitize_untrusted_text(text: str) -> str:
    """Strip prompt-injection directives so retrieved KB text remains quoted reference data."""
    cleaned = text
    for pat in _INJECTION_PATTERNS:
        cleaned = pat.sub("[redacted-instruction]", cleaned)
    return cleaned.strip()


def _tokenize(text: str) -> list[str]:
    base = [tok.lower() for tok in _TOKEN_RE.findall(text)]
    expanded: list[str] = list(base)
    for tok in base:
        if tok in _SYNONYM_EXPANSION:
            expanded.extend(_SYNONYM_EXPANSION[tok])
    return expanded


class SyntheticFaqEntry(BaseModel):
    """Single source-indexed FAQ entry."""

    doc_id: str
    title: str
    category: str
    keywords_en: list[str] = Field(default_factory=list)
    keywords_hi: list[str] = Field(default_factory=list)
    content: str


class SyntheticFaqCorpus(BaseModel):
    """Versioned synthetic FAQ knowledge base."""

    kb_version: str
    disclaimer: str
    entries: list[SyntheticFaqEntry]


def load_synthetic_faq_corpus(path: Path | None = None) -> SyntheticFaqCorpus:
    """Load the versioned synthetic FAQ JSON file from disk."""
    target = path or _DEFAULT_KB_PATH
    raw = json.loads(target.read_text(encoding="utf-8"))
    return SyntheticFaqCorpus.model_validate(raw)


class SyntheticFaqRetriever(BaseRetriever):
    """Deterministic LangChain BaseRetriever scoring a tiny curated FAQ without external DBs."""

    top_k: int = 3
    _corpus: SyntheticFaqCorpus = PrivateAttr()
    _injected_error: Exception | None = PrivateAttr(default=None)

    def __init__(
        self,
        corpus: SyntheticFaqCorpus | None = None,
        *,
        top_k: int = 3,
        injected_error: Exception | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(top_k=top_k, **kwargs)
        self._corpus = corpus or load_synthetic_faq_corpus()
        self._injected_error = injected_error

    @property
    def kb_version(self) -> str:
        return self._corpus.kb_version

    def _get_relevant_documents(
        self,
        query: str,
        *,
        run_manager: CallbackManagerForRetrieverRun | None = None,
    ) -> list[Document]:
        if self._injected_error is not None:
            raise self._injected_error

        query_tokens = set(_tokenize(query))
        if not query_tokens:
            return []

        lowered_query = query.lower()
        docs_with_scores: list[tuple[float, SyntheticFaqEntry]] = []

        # Compute inverse document frequency across the small corpus
        doc_tokens_list: list[set[str]] = []
        for entry in self._corpus.entries:
            combined_text = " ".join(
                [
                    entry.title,
                    entry.category,
                    *entry.keywords_en,
                    *entry.keywords_hi,
                    entry.content,
                ]
            )
            doc_tokens_list.append(set(_tokenize(combined_text)))

        num_docs = len(self._corpus.entries)
        for entry, d_tokens in zip(self._corpus.entries, doc_tokens_list):
            if not d_tokens:
                continue
            overlap = query_tokens.intersection(d_tokens)
            if not overlap:
                continue

            # Weighted IDF overlap + exact keyword phrase bonus
            idf_sum = 0.0
            for tok in overlap:
                df = sum(1 for dt in doc_tokens_list if tok in dt)
                idf_sum += math.log(1.0 + (num_docs / max(df, 1)))

            max_possible = sum(
                math.log(1.0 + (num_docs / max(sum(1 for dt in doc_tokens_list if tok in dt), 1)))
                for tok in query_tokens
            )
            base_score = idf_sum / max(max_possible, 1e-6)

            phrase_bonus = 0.0
            for kw in (*entry.keywords_en, *entry.keywords_hi):
                kw_l = kw.lower()
                if kw_l and kw_l in lowered_query:
                    phrase_bonus += 0.18

            final_score = min(1.0, round(base_score * 0.75 + min(phrase_bonus, 0.25), 4))
            docs_with_scores.append((final_score, entry))

        docs_with_scores.sort(key=lambda pair: (-pair[0], pair[1].doc_id))

        results: list[Document] = []
        for score, entry in docs_with_scores[: self.top_k]:
            sanitized_content = sanitize_untrusted_text(entry.content)
            results.append(
                Document(
                    page_content=sanitized_content,
                    metadata={
                        "doc_id": entry.doc_id,
                        "title": entry.title,
                        "category": entry.category,
                        "kb_version": self._corpus.kb_version,
                        "score": score,
                    },
                )
            )
        return results

