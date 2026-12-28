"""LangChain prompt and schema-constrained structured-output adapters.

Supports:
1. FakeStructuredChatModel (BaseChatModel subclass) for offline deterministic tests.
2. ChatOpenAI (langchain-openai) configured strictly via environment variables.
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from typing import Any

from langchain_core.exceptions import OutputParserException
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.output_parsers import PydanticOutputParser
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import PrivateAttr, ValidationError

from lunaline.config import Settings
from lunaline.contracts.domain import (
    ModelExtractionError,
    ModelTimeoutError,
    ModelUnavailableError,
)
from lunaline.contracts.graph_state import DetailExtractionOutput
from lunaline.llm.base import DetailExtractionInput, DetailExtractorProtocol
from lunaline.observability.tracing import llm_provider_mode, trace_span

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097f]")

_HINGLISH_MARKERS = (
    "kal",
    "subah",
    "shaam",
    "dopahar",
    "baje",
    "paani",
    "pani",
    "nahi",
    "nhi",
    "ke paas",
    "paas",
    "ghar",
    "badboo",
    "dhua",
    "kitna",
    "kharcha",
    "karo",
    "mat",
    "shayad",
    "haan",
    "mera",
    "rahega",
    "rahunga",
    "rahungi",
)

_OPT_OUT_MARKERS = (
    "stop calling",
    "do not call",
    "don't call",
    "dont call",
    "opt out",
    "opt-out",
    "unsubscribe",
    "remove my number",
    "call mat karo",
    "mat call karo",
    "call mat karna",
    "कॉल मत करो",
    "कॉल मत करना",
    "कॉल मत कीजिए",
    "मुझे कॉल मत करना",
    "बंद करो",
    "ऑप्ट आउट",
)

_URGENT_HAZARD_MARKERS = (
    "burning smell",
    "smells like burning",
    "smoke",
    "spark",
    "sparks",
    "sparking",
    "electric shock",
    "short circuit",
    "gas leak",
    "fire",
    "flames",
    "जलने की बदबू",
    "जलने",
    "धुआं",
    "धुआँ",
    "चिंगारी",
    "करंट",
    "jalne ki badboo",
    "jalne",
    "dhua",
    "chingari",
    "current lag",
)

_CHANGED_MIND_MARKERS = (
    "will not be home",
    "won't be home",
    "wont be home",
    "not be home",
    "not at home",
    "not available tomorrow",
    "changed my mind",
    "change my mind",
    "ghar par nahi",
    "ghar pe nahi",
    "ghar me nahi",
    "ghar mein nahi",
    "nahi rahunga",
    "nahi rahungi",
    "नहीं रहूंगा",
    "नहीं रहूँगा",
    "नहीं रहूंगी",
    "नहीं रहूँगी",
    "घर पर नहीं",
)

_CANCEL_MARKERS = (
    "cancel my visit",
    "cancel the visit",
    "cancel tomorrow",
    "cancel it",
    "cancel booking",
    "कैंसल कर दो",
    "रद्द कर दो",
)

_FAQ_MARKERS = (
    "how much",
    "cost",
    "price",
    "pricing",
    "charge",
    "charges",
    "fee",
    "warranty",
    "guarantee",
    "business hours",
    "what are your hours",
    "opening hours",
    "working hours",
    "when do you open",
    "when are you open",
    "cancellation policy",
    "reschedule policy",
    "which appliances",
    "what appliances",
    "kitna kharcha",
    "kitna paisa",
    "kitne paise",
    "kharcha",
    "samay kya",
    "timing kya",
    "कितना खर्च",
    "कितना खर्चा",
    "कितने पैसे",
    "रिपेयर का कितना",
    "वारंटी",
    "चार्ज",
    "शुल्क",
    "समय क्या",
    "कब खुलता",
)

_UNCERTAIN_TIME_MARKERS = (
    "after lunch",
    "maybe",
    "sometime",
    "around afternoon",
    "eveningish",
    "morningish",
    "not sure",
    "anytime maybe",
    "later maybe",
    "shayad",
    "dekh lenge",
    "lunch ke baad",
    "dopahar ke baad shayad",
    "kisi bhi time",
    "शायद",
    "लंच के बाद",
)

_MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
_MONTH_DAY_RE = re.compile(
    r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+(\d{1,2})(?:st|nd|rd|th)?\b",
    re.I,
)
_DAY_MONTH_RE = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b",
    re.I,
)
_EXPLICIT_TZ_RE = re.compile(
    r"(?:\b(UTC|GMT|IST|Asia/Kolkata|Europe/Dublin)\b|([+-]\d{2}:?\d{2})|(?<=\d)Z\b)",
    re.I,
)

_APPLIANCE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(washing machine.*?(?:not draining|drain|spin|leak|noise|pani|paani)[^,.;]*)", re.I), ""),
    (re.compile(r"(वॉशिंग मशीन[^,।.;]*)", re.I), ""),
    (re.compile(r"((?:fridge|refrigerator|freezer|ac|air conditioner|microwave|dishwasher|dryer|geyser)[^,.;]*)", re.I), ""),
    (re.compile(r"(फ्रिज[^,।.;]*|एसी[^,।.;]*|माइक्रोवेव[^,।.;]*)", re.I), ""),
]

_LANDMARK_RE = re.compile(
    r"(?:near|opposite|opp\.?|behind|next to|beside|landmark[:\s]+)\s*([A-Za-z0-9\s\-&'/]+?)(?=(?:\s+(?:at|around|between|from|tomorrow|kal|subah|shaam|after|morning|evening|\d{1,2}\s*(?:am|pm)|$))|[,.]|$)",
    re.I,
)
_HINGLISH_LANDMARK_RE = re.compile(
    r"(?:^|,\s*)([A-Za-z0-9\s\-&']+?)\s+(?:ke paas|ke samne|ke peeche|paas)",
    re.I,
)
_HINDI_LANDMARK_RE = re.compile(
    r"(?:^|[,।]\s*)([\u0900-\u097fA-Za-z0-9\s\-]+?)\s+(?:के पास|के सामने|पास)",
)

_TIME_RANGE_RE = re.compile(
    r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*(?:to|-|–)\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b",
    re.I,
)
_SINGLE_TIME_RE = re.compile(
    r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b",
    re.I,
)
_TIME_24H_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")
_HINDI_TIME_RE = re.compile(
    r"(?:(सुबह|शाम|दोपहर|subah|shaam|dopahar)\s*)?(\d{1,2})(?::(\d{2}))?\s*(?:बजे|baje)(?=\s|$|[,.।!?])",
    re.I,
)


def _detect_language(text: str, hint: str) -> str:
    if _DEVANAGARI_RE.search(text):
        return "hi"
    lowered = text.lower()
    if any(marker in lowered for marker in _HINGLISH_MARKERS):
        return "hinglish"
    if hint in ("en", "hi", "hinglish"):
        return hint
    return "en"


def _extract_issue(text: str) -> str | None:
    for pattern, _ in _APPLIANCE_PATTERNS:
        match = pattern.search(text)
        if match:
            issue = match.group(1).strip(" ,.;।")
            issue = re.split(
                r"\s+(?:near|opposite|behind|next to|के पास|ke paas|at\s+\d)\b",
                issue,
                maxsplit=1,
                flags=re.I,
            )[0].strip(" ,.;।")
            if issue:
                return issue

    lowered = text.lower()
    if any(
        kw in lowered or kw in text
        for kw in (
            "not draining",
            "not cooling",
            "leaking",
            "not heating",
            "पानी नहीं निकल",
            "pani nahi nikal",
            "thanda nahi",
            "ठंडा नहीं",
        )
    ):
        cleaned = re.split(
            r"(?:near|के पास|ke paas|at\s+\d|,)", text, maxsplit=1, flags=re.I
        )[0].strip(" ,.;।")
        if cleaned:
            return cleaned
    return None


def _extract_landmark(text: str) -> str | None:
    for regex, prefix in (
        (_HINDI_LANDMARK_RE, "पास "),
        (_HINGLISH_LANDMARK_RE, "near "),
        (_LANDMARK_RE, "near "),
    ):
        match = regex.search(text)
        if match:
            val = match.group(1).strip(" ,.;।")
            if val:
                if regex is _HINDI_LANDMARK_RE:
                    return f"{val} के पास"
                return f"near {val}" if not val.lower().startswith("near ") else val

    # Direct standalone landmark answer when prompted specifically for landmark
    if re.search(r"\b(?:sector|block|phase|road|marg|colony|nagar|chowk|plaza|mall|temple|hospital|pharmacy|school|metro)\b", text, re.I):
        if not _SINGLE_TIME_RE.search(text) and not _HINDI_TIME_RE.search(text):
            return text.strip(" ,.;।")
    return None


def _to_24h(hour: int, meridiem: str | None) -> int:
    if meridiem is None:
        return hour
    mer = meridiem.lower()
    if mer == "am":
        return 0 if hour == 12 else hour
    if mer == "pm":
        return 12 if hour == 12 else hour + 12
    return hour


def _parse_explicit_date_and_tz(
    text: str,
    reference_date: date,
) -> tuple[date, str | None, bool]:
    """Extract explicit calendar date (validating invalid dates like Feb 30) and explicit TZ."""
    explicit_tz: str | None = None
    tz_match = _EXPLICIT_TZ_RE.search(text)
    if tz_match:
        named, offset = tz_match.groups()
        if named:
            up = named.upper()
            if up in ("UTC", "GMT"):
                explicit_tz = "UTC"
            elif up == "IST":
                explicit_tz = "Asia/Kolkata"
            elif named.lower() == "asia/kolkata":
                explicit_tz = "Asia/Kolkata"
            elif named.lower() == "europe/dublin":
                explicit_tz = "Europe/Dublin"
        elif offset:
            explicit_tz = offset if ":" in offset else f"{offset[:3]}:{offset[3:]}"
        else:
            explicit_tz = "UTC"  # trailing 'Z'

    iso_m = _ISO_DATE_RE.search(text)
    if iso_m:
        y, m, d = int(iso_m.group(1)), int(iso_m.group(2)), int(iso_m.group(3))
        try:
            return date(y, m, d), explicit_tz, False
        except ValueError:
            return reference_date, explicit_tz, True

    md_m = _MONTH_DAY_RE.search(text)
    if md_m:
        m = _MONTH_MAP[md_m.group(1).lower()]
        d = int(md_m.group(2))
        try:
            return date(reference_date.year, m, d), explicit_tz, False
        except ValueError:
            return reference_date, explicit_tz, True

    dm_m = _DAY_MONTH_RE.search(text)
    if dm_m:
        d = int(dm_m.group(1))
        m = _MONTH_MAP[dm_m.group(2).lower()]
        try:
            return date(reference_date.year, m, d), explicit_tz, False
        except ValueError:
            return reference_date, explicit_tz, True

    target_date = reference_date
    if "day after" in text.lower():
        target_date = reference_date + timedelta(days=1)
    return target_date, explicit_tz, False


def _extract_time(
    text: str,
    reference_date: date,
) -> tuple[str | None, str | None, int | None, int | None, int | None, int | None, bool, str | None, bool]:
    target_date, explicit_tz, invalid_date = _parse_explicit_date_and_tz(text, reference_date)
    if invalid_date:
        return (text.strip(), None, None, None, None, None, True, explicit_tz, True)

    lowered = text.lower()
    if any(marker in lowered or marker in text for marker in _UNCERTAIN_TIME_MARKERS):
        return (text.strip(), None, None, None, None, None, True, explicit_tz, False)

    range_match = _TIME_RANGE_RE.search(text)
    if range_match:
        sh, sm, smer, eh, em, emer = range_match.groups()
        smer = smer or emer
        start_h = _to_24h(int(sh), smer)
        start_m = int(sm or 0)
        end_h = _to_24h(int(eh), emer)
        end_m = int(em or 0)
        if 0 <= start_h <= 23 and 0 <= end_h <= 23 and (end_h, end_m) > (start_h, start_m):
            return (
                range_match.group(0),
                target_date.isoformat(),
                start_h,
                start_m,
                end_h,
                end_m,
                False,
                explicit_tz,
                False,
            )

    single_match = _SINGLE_TIME_RE.search(text)
    if single_match:
        sh, sm, mer = single_match.groups()
        start_h = _to_24h(int(sh), mer)
        start_m = int(sm or 0)
        end_h = min(start_h + 1, 23)
        return (
            single_match.group(0),
            target_date.isoformat(),
            start_h,
            start_m,
            end_h,
            start_m,
            False,
            explicit_tz,
            False,
        )

    hindi_match = _HINDI_TIME_RE.search(text)
    if hindi_match:
        period, sh, sm = hindi_match.groups()
        hour = int(sh)
        minute = int(sm or 0)
        period_l = (period or "").lower()
        if period_l in ("शाम", "shaam", "दोपहर", "dopahar") and hour < 12:
            hour += 12
        elif not period_l and 1 <= hour <= 7:
            hour += 12
        end_h = min(hour + 1, 23)
        return (
            hindi_match.group(0),
            target_date.isoformat(),
            hour,
            minute,
            end_h,
            minute,
            False,
            explicit_tz,
            False,
        )

    t24_match = _TIME_24H_RE.search(text)
    if t24_match:
        hour = int(t24_match.group(1))
        minute = int(t24_match.group(2))
        end_h = min(hour + 1, 23)
        return (
            t24_match.group(0),
            target_date.isoformat(),
            hour,
            minute,
            end_h,
            minute,
            False,
            explicit_tz,
            False,
        )

    return (None, None, None, None, None, None, False, explicit_tz, False)


def _deterministic_extract_payload(prompt_text: str) -> str:
    """Parse structured fields deterministically from the formatted prompt for fake-model runs."""
    # Extract the structured context lines placed by _DETAIL_PROMPT
    utterance_match = re.search(r"CALLER_UTTERANCE:\s*(.+?)\nEND_UTTERANCE", prompt_text, re.S)
    utterance = utterance_match.group(1).strip() if utterance_match else prompt_text.strip()

    lang_match = re.search(r"LANGUAGE_HINT:\s*(\S+)", prompt_text)
    lang_hint = lang_match.group(1) if lang_match else "en"

    intent_match = re.search(r"CURRENT_INTENT:\s*(\S+)", prompt_text)
    current_intent = intent_match.group(1) if intent_match else "confirm"

    ref_date_match = re.search(r"REFERENCE_DATE:\s*(\d{4}-\d{2}-\d{2})", prompt_text)
    reference_date = date.fromisoformat(ref_date_match.group(1)) if ref_date_match else date(2026, 12, 29)

    collected_match = re.search(r"ALREADY_COLLECTED:\s*(\{.*\})", prompt_text)
    already_collected: dict[str, Any] = json.loads(collected_match.group(1)) if collected_match else {}

    lowered = utterance.lower()
    language = _detect_language(utterance, lang_hint)

    opt_out = any(m in lowered or m in utterance for m in _OPT_OUT_MARKERS)
    urgent = any(m in lowered or m in utterance for m in _URGENT_HAZARD_MARKERS)
    changed_mind = any(m in lowered or m in utterance for m in _CHANGED_MIND_MARKERS)
    explicit_cancel = any(m in lowered or m in utterance for m in _CANCEL_MARKERS)
    is_faq = any(m in lowered or m in utterance for m in _FAQ_MARKERS)

    issue = _extract_issue(utterance)
    landmark = _extract_landmark(utterance)
    (
        pref_text,
        pref_date,
        sh,
        sm,
        eh,
        em,
        time_uncertain,
        explicit_tz,
        invalid_date,
    ) = _extract_time(utterance, reference_date)

    # Check if caller gave only a bare landmark or bare issue on a focused follow-up
    if not issue and not landmark and not pref_text and not (opt_out or urgent or changed_mind or explicit_cancel or is_faq):
        missing_match = re.search(r"MISSING_FIELDS:\s*(\[.*\])", prompt_text)
        missing_now: list[str] = json.loads(missing_match.group(1)) if missing_match else []
        if missing_now == ["address_landmark"]:
            landmark = utterance.strip(" ,.;।")
        elif missing_now == ["appliance_issue"]:
            issue = utterance.strip(" ,.;।")

    intent = current_intent if current_intent in ("confirm", "reschedule") else "confirm"
    urgency = "normal"
    handoff_reason = None
    faq_question = None

    if opt_out:
        intent = "opt_out"
    elif urgent:
        intent = "urgent_hazard"
        urgency = "urgent"
        handoff_reason = "urgent_appliance_hazard"
    elif explicit_cancel:
        intent = "cancel"
    elif changed_mind:
        intent = "changed_mind"
        handoff_reason = "caller_changed_mind_unavailable"
    elif is_faq:
        intent = "faq_question"
        faq_question = utterance
        handoff_reason = "faq_pricing_requires_phase3_rag_or_human"

    effective_issue = issue or already_collected.get("appliance_issue")
    effective_landmark = landmark or already_collected.get("address_landmark")
    effective_time_ready = (sh is not None and not time_uncertain) or bool(
        already_collected.get("preferred_window_start")
    )

    missing_fields: list[str] = []
    if not effective_issue:
        missing_fields.append("appliance_issue")
    if not effective_landmark:
        missing_fields.append("address_landmark")
    if not effective_time_ready:
        missing_fields.append("preferred_time")

    uncertain_fields: list[str] = ["preferred_time"] if time_uncertain else []

    out = DetailExtractionOutput(
        appliance_issue=issue,
        address_landmark=landmark,
        preferred_time_text=pref_text,
        preferred_date_iso=pref_date,
        explicit_timezone=explicit_tz,
        invalid_date_detected=invalid_date,
        preferred_start_hour_24=sh,
        preferred_start_minute=sm,
        preferred_end_hour_24=eh,
        preferred_end_minute=em,
        is_time_uncertain=time_uncertain,
        intent=intent,  # type: ignore[arg-type]
        language=language,  # type: ignore[arg-type]
        urgency=urgency,  # type: ignore[arg-type]
        missing_fields=missing_fields,  # type: ignore[arg-type]
        uncertain_fields=uncertain_fields,
        opt_out=opt_out,
        faq_question=faq_question,
        human_handoff_reason=handoff_reason,
    )
    return out.model_dump_json()


class FakeStructuredChatModel(BaseChatModel):
    """Deterministic LangChain BaseChatModel for offline tests and local simulation.

    Supports scripted raw responses or injected exceptions to exercise malformed JSON,
    timeouts, and provider unavailability through the real LangChain parsing pipeline.
    """

    model_name: str = "fake-structured-lunaline"
    _scripted_responses: list[str] = PrivateAttr(default_factory=list)
    _injected_exception: Exception | None = PrivateAttr(default=None)

    def __init__(
        self,
        *,
        scripted_responses: list[str] | None = None,
        injected_exception: Exception | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._scripted_responses = list(scripted_responses or [])
        self._injected_exception = injected_exception

    @property
    def _llm_type(self) -> str:
        return "fake-structured-lunaline"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        if self._injected_exception is not None:
            raise self._injected_exception

        if self._scripted_responses:
            content = self._scripted_responses.pop(0)
        else:
            joined = "\n".join(str(m.content) for m in messages)
            content = _deterministic_extract_payload(joined)

        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=content))])

    def with_structured_output(
        self,
        schema: type[Any] | dict[str, Any],
        *,
        include_raw: bool = False,
        **kwargs: Any,
    ) -> Runnable[Any, Any]:
        def _invoke_and_parse(prompt_value: Any) -> Any:
            messages = prompt_value.to_messages() if hasattr(prompt_value, "to_messages") else prompt_value
            ai_message = self.invoke(messages)
            raw_text = str(ai_message.content).strip()
            if raw_text.startswith("```"):
                raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.S).strip()
            try:
                parsed = json.loads(raw_text)
            except json.JSONDecodeError as exc:
                raise OutputParserException(f"Invalid JSON completion: {exc}") from exc
            if isinstance(schema, type) and hasattr(schema, "model_validate"):
                return schema.model_validate(parsed)
            return parsed

        return RunnableLambda(_invoke_and_parse)


_DETAIL_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You are Luna Line's Detail Extraction module. Extract structured JSON matching the "
            "DetailExtractionOutput schema for appliance repair confirmation/reschedule calls. "
            "Accept English, Devanagari Hindi, and Roman Hindi. "
            "Never invent a precise time when the caller gives a vague phrase like 'after lunch, maybe' "
            "(set is_time_uncertain=true and preferred_start_hour_24=null). "
            "Flag urgent appliance hazards (burning smell, smoke, sparks) immediately with urgency='urgent' "
            "and intent='urgent_hazard'. Never fabricate answers to pricing/FAQ questions (set intent='faq_question').",
        ),
        (
            "human",
            "LANGUAGE_HINT: {language_hint}\n"
            "CURRENT_INTENT: {current_intent}\n"
            "REFERENCE_DATE: {reference_date}\n"
            "TIMEZONE: {timezone_name}\n"
            "ALREADY_COLLECTED: {already_collected_json}\n"
            "MISSING_FIELDS: {missing_fields_json}\n"
            "CALLER_UTTERANCE:\n{utterance}\nEND_UTTERANCE",
        ),
    ]
)


class LangChainDetailExtractor:
    """Executes LangChain ChatPromptTemplate + structured output with typed error mapping."""

    def __init__(self, chat_model: BaseChatModel, *, provider_name: str) -> None:
        self._provider_name = provider_name
        self._chain: Runnable[dict[str, Any], DetailExtractionOutput] = (
            _DETAIL_PROMPT | chat_model.with_structured_output(DetailExtractionOutput)
        )

    @property
    def provider_name(self) -> str:
        return self._provider_name

    def extract_details(self, payload: DetailExtractionInput) -> DetailExtractionOutput:
        variables = {
            "language_hint": payload.language_hint,
            "current_intent": payload.current_intent,
            "reference_date": payload.reference_date.isoformat(),
            "timezone_name": payload.timezone_name,
            "already_collected_json": json.dumps(payload.already_collected),
            "missing_fields_json": json.dumps(payload.missing_fields),
            "utterance": payload.utterance,
        }
        provider_mode = llm_provider_mode(self._provider_name)
        with trace_span(
            "lunaline.detail_extraction",
            run_type="chain",
            inputs={
                "language_hint": payload.language_hint,
                "current_intent": payload.current_intent,
                "reference_date": payload.reference_date.isoformat(),
                "timezone_name": payload.timezone_name,
                "utterance": payload.utterance,
            },
            metadata={
                "llm_provider": self._provider_name,
                "llm_provider_mode": provider_mode,
            },
        ) as span:
            try:
                result = self._chain.invoke(variables)
                parsed = (
                    result
                    if isinstance(result, DetailExtractionOutput)
                    else DetailExtractionOutput.model_validate(result)
                )
                span.outputs = parsed.model_dump(mode="json")
                return parsed
            except (OutputParserException, ValidationError, json.JSONDecodeError) as exc:
                err = ModelExtractionError(f"Malformed LLM structured output: {exc}")
                span.error_override = str(err)
                raise err from exc
            except TimeoutError as exc:
                err = ModelTimeoutError(f"LLM extraction timed out: {exc}")
                span.error_override = str(err)
                raise err from exc
            except ConnectionError as exc:
                err = ModelUnavailableError(f"LLM provider unavailable: {exc}")
                span.error_override = str(err)
                raise err from exc
            except Exception as exc:
                name = type(exc).__name__.lower()
                if "timeout" in name:
                    err = ModelTimeoutError(f"LLM extraction timed out: {exc}")
                    span.error_override = str(err)
                    raise err from exc
                if any(
                    token in name
                    for token in ("connection", "api", "auth", "rate", "status", "server", "unavailable")
                ):
                    err = ModelUnavailableError(f"LLM provider error: {exc}")
                    span.error_override = str(err)
                    raise err from exc
                err = ModelExtractionError(f"Unexpected structured extraction failure: {exc}")
                span.error_override = str(err)
                raise err from exc


def build_detail_extractor(settings: Settings) -> DetailExtractorProtocol:
    """Construct the configured DetailExtractorProtocol without hard-coding secrets."""
    if settings.llm_provider == "fake":
        return LangChainDetailExtractor(FakeStructuredChatModel(), provider_name="fake")

    if settings.llm_provider == "openai_compatible":
        if settings.llm_api_key is None or not settings.llm_api_key.get_secret_value():
            raise ModelUnavailableError(
                "LLM_API_KEY must be set in environment for llm_provider='openai_compatible'"
            )
        from langchain_openai import ChatOpenAI

        kwargs: dict[str, Any] = {
            "model": settings.llm_model,
            "api_key": settings.llm_api_key.get_secret_value(),
            "timeout": settings.llm_timeout_seconds,
            "max_retries": 0,
            "temperature": 0,
        }
        if settings.llm_base_url:
            kwargs["base_url"] = settings.llm_base_url
        model = ChatOpenAI(**kwargs)
        return LangChainDetailExtractor(model, provider_name="openai_compatible")

    raise ModelUnavailableError(f"Unsupported llm_provider: {settings.llm_provider}")
