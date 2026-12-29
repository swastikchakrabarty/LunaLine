"""Official LangSmith tracing integration with PII/secret anonymization and offline recording."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
import re
import time
from typing import Any

from langsmith import Client
from langsmith.anonymizer import DEFAULT_SECRET_RULES, create_anonymizer
from langsmith.run_helpers import trace, tracing_context
from pydantic import BaseModel, Field
import requests

from lunaline.config import Settings

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_DB_URI_RE = re.compile(r"\b(?:postgresql(?:\+[a-z0-9_]+)?|mongodb(?:\+srv)?):\/\/[^\s'\"]+", re.I)
_UUID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.I,
)
_ISO_TS_RE = re.compile(
    r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?\b"
)
# Match international (+CC-..., +CC 10-digit) or standalone 10-digit phones while preserving stashed UUIDs/timestamps
_PHONE_RE = re.compile(
    r"(?<![0-9A-Za-z_-])(?:"
    r"\+\d{1,3}[\s.-]?\d{10}"
    r"|\+\d{1,3}[\s.-]\d{2,4}[\s.-]\d{3,5}(?:[\s.-]\d{2,4})?"
    r"|[6-9]\d{9}"
    r")(?![0-9A-Za-z-])"
)

_SAFE_IDENTIFIER_KEYS = frozenset(
    {
        "run_id",
        "trace_id",
        "parent_run_id",
        "session_id",
        "call_id",
        "call_attempt_id",
        "booking_ref",
        "decision_ref",
        "handoff_ref",
        "idempotency_key",
        "created_at",
        "updated_at",
        "start_time",
        "end_time",
        "started_at",
        "preferred_window_start",
        "preferred_window_end",
    }
)

_SENSITIVE_KEY_EXACT = frozenset(
    {
        "phone",
        "caller_phone",
        "customer_phone",
        "email",
        "password",
        "postgres_password",
        "api_key",
        "llm_api_key",
        "langsmith_api_key",
        "secret",
        "token",
        "authorization",
        "database_url",
        "test_database_url",
        "mongo_uri",
    }
)

_SENSITIVE_KEY_TOKENS = ("api_key", "secret", "password", "token", "auth", "database_url", "mongo_uri")

_ACTIVE_RECORDER: ContextVar["TraceRecorder | None"] = ContextVar(
    "lunaline_active_trace_recorder",
    default=None,
)


class CapturedSpanRecord(BaseModel):
    """Structured local summary of a traced span for tests and CLI diagnostics."""

    name: str
    run_type: str
    status: str = "running"
    latency_ms: float = 0.0
    metadata: dict[str, Any] = Field(default_factory=dict)
    inputs: dict[str, Any] = Field(default_factory=dict)
    outputs: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    run_id: str | None = None
    trace_id: str | None = None
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class TraceRecorder:
    """Optional in-process observer capturing redacted span metrics alongside LangSmith."""

    def __init__(self) -> None:
        self.spans: list[CapturedSpanRecord] = []

    def add(self, record: CapturedSpanRecord) -> None:
        self.spans.append(record)


def get_active_trace_recorder() -> TraceRecorder | None:
    """Return the active in-process TraceRecorder if one is bound."""
    return _ACTIVE_RECORDER.get()


def llm_provider_mode(provider_name: str | None) -> str:
    """Return truthful trace label distinguishing fake offline runs from live LLMs."""
    if provider_name == "fake":
        return "fake_offline"
    if provider_name == "openai_compatible":
        return "openai_compatible"
    return "unknown"


def is_langsmith_live_enabled(settings: Settings) -> bool:
    """Return True only when tracing is enabled and an API key is configured."""
    key = settings.langsmith_api_key.get_secret_value().strip() if settings.langsmith_api_key else ""
    return bool(settings.langsmith_tracing and key)


def mask_phone(value: str) -> str:
    """Mask phone digits while preserving synthetic diagnostics."""
    digits = re.sub(r"\D", "", value)
    if len(digits) < 4:
        return "[REDACTED_PHONE]"
    return f"[REDACTED_PHONE:***{digits[-4:]}]"


def redact_sensitive_text(text: str, *, redact_phones: bool = True) -> str:
    """Scrub secrets, DB URIs, emails, and phones while preserving UUIDs and timestamps."""
    cleaned = text
    preserved: dict[str, str] = {}

    def _stash(match: re.Match[str]) -> str:
        token = f"__SAFE_TOKEN_{len(preserved)}__"
        preserved[token] = match.group(0)
        return token

    cleaned = _UUID_RE.sub(_stash, cleaned)
    cleaned = _ISO_TS_RE.sub(_stash, cleaned)

    for rule in DEFAULT_SECRET_RULES:
        pat = rule["pattern"]
        rep = rule.get("replace") or "[SECRET_DETECTED]"
        cleaned = pat.sub(rep, cleaned)
    cleaned = _DB_URI_RE.sub("[REDACTED_DB_URI]", cleaned)
    cleaned = _EMAIL_RE.sub("[REDACTED_EMAIL]", cleaned)
    if redact_phones:
        cleaned = _PHONE_RE.sub(lambda m: mask_phone(m.group(0)), cleaned)

    for token, original in preserved.items():
        cleaned = cleaned.replace(token, original)
    return cleaned


def _is_sensitive_key(key: str | None) -> bool:
    if not key:
        return False
    low = key.lower()
    if low in _SENSITIVE_KEY_EXACT:
        return True
    return any(tok in low for tok in _SENSITIVE_KEY_TOKENS)


def redact_trace_payload(value: Any, *, _key: str | None = None) -> Any:
    """Recursively mask sensitive keys, secrets, DB URLs, emails, and phones."""
    if isinstance(value, dict):
        return {str(k): redact_trace_payload(v, _key=str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_trace_payload(item, _key=_key) for item in value]
    if isinstance(value, tuple):
        return [redact_trace_payload(item, _key=_key) for item in value]
    if isinstance(value, str):
        if _key and _key.lower() in {"phone", "caller_phone", "customer_phone"}:
            return mask_phone(value)
        if _is_sensitive_key(_key):
            return "[REDACTED]"
        if _key and _key.lower() in _SAFE_IDENTIFIER_KEYS:
            return redact_sensitive_text(value, redact_phones=False)
        return redact_sensitive_text(value)
    if _is_sensitive_key(_key) and value is not None:
        return "[REDACTED]"
    return value


def build_langsmith_anonymizer() -> Callable[[Any], Any]:
    """Build client-side LangSmith anonymizer scrubbing secrets and caller PII pre-upload."""

    def _anonymize_value(val: str, path: list[str | int]) -> str:
        last_key = next((str(p) for p in reversed(path) if isinstance(p, str)), None)
        if last_key and last_key.lower() in {"phone", "caller_phone", "customer_phone"}:
            return mask_phone(val)
        if _is_sensitive_key(last_key):
            return "[REDACTED]"
        if last_key and last_key.lower() in _SAFE_IDENTIFIER_KEYS:
            return redact_sensitive_text(val, redact_phones=False)
        return redact_sensitive_text(val)

    return create_anonymizer(_anonymize_value)


def build_langsmith_client(
    settings: Settings,
    *,
    session: requests.Session | None = None,
    auto_batch_tracing: bool = True,
) -> Client | None:
    """Construct a configured LangSmith Client when tracing is enabled cleanly.

    Returns None when LANGSMITH_TRACING is false or LANGSMITH_API_KEY is absent,
    preventing silent background upload errors in offline environments.
    """
    key = settings.langsmith_api_key.get_secret_value().strip() if settings.langsmith_api_key else ""
    if not settings.langsmith_tracing or not key:
        return None

    kwargs: dict[str, Any] = {
        "api_url": settings.langsmith_endpoint,
        "api_key": key,
        "auto_batch_tracing": auto_batch_tracing,
        "anonymizer": build_langsmith_anonymizer(),
    }
    if session is not None:
        kwargs["session"] = session
    if settings.langsmith_hide_inputs:
        kwargs["hide_inputs"] = True
    if settings.langsmith_hide_outputs:
        kwargs["hide_outputs"] = True
    return Client(**kwargs)


@contextmanager
def langsmith_session_context(
    *,
    client: Client | None,
    project_name: str,
    tags: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
    recorder: TraceRecorder | None = None,
) -> Generator[None, None, None]:
    """Bind LangSmith client/project and optional local TraceRecorder around a request."""
    safe_meta = redact_trace_payload(metadata or {})
    tok = _ACTIVE_RECORDER.set(recorder) if recorder is not None else None
    try:
        with tracing_context(
            enabled=client is not None,
            client=client,
            project_name=project_name,
            tags=tags or [],
            metadata=safe_meta,
        ):
            yield
    finally:
        if tok is not None:
            _ACTIVE_RECORDER.reset(tok)


class SpanHandle:
    """Mutable handle passed into trace_span body to attach outputs/metadata."""

    def __init__(self) -> None:
        self.outputs: dict[str, Any] = {}
        self.metadata: dict[str, Any] = {}
        self.error_override: str | None = None


@contextmanager
def trace_span(
    name: str,
    *,
    run_type: str = "chain",
    inputs: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    tags: list[str] | None = None,
    client: Client | None = None,
    project_name: str | None = None,
) -> Generator[SpanHandle, None, None]:
    """Execute a traced block, capturing status, latency_ms, redacted outputs, and errors."""
    handle = SpanHandle()
    safe_inputs = redact_trace_payload(inputs or {})
    safe_meta = redact_trace_payload(metadata or {})
    recorder = get_active_trace_recorder()
    start_ns = time.perf_counter_ns()
    caught_error: str | None = None
    run_id_str: str | None = None
    trace_id_str: str | None = None

    if client is not None or _is_langsmith_context_active():
        with trace(
            name=name,
            run_type=run_type,  # type: ignore[arg-type]
            inputs=safe_inputs,
            metadata=safe_meta,
            tags=tags or [],
            client=client,
            project_name=project_name,
        ) as rt:
            run_id_str = str(rt.id)
            trace_id_str = str(rt.trace_id) if rt.trace_id else str(rt.id)
            try:
                yield handle
            except Exception as exc:
                caught_error = redact_sensitive_text(f"{type(exc).__name__}: {exc}")
                raise
            finally:
                latency_ms = round((time.perf_counter_ns() - start_ns) / 1_000_000, 3)
                merged_meta = redact_trace_payload({**safe_meta, **handle.metadata, "latency_ms": latency_ms})
                safe_out = redact_trace_payload(handle.outputs)
                err_text = handle.error_override or caught_error
                rt.add_metadata(merged_meta)
                if caught_error is None:
                    # Leave RunTree status unset for ordinary completion/error per LangSmith RunEndStatus contract
                    rt.end(outputs=safe_out or None, error=handle.error_override)
                elif safe_out:
                    rt.outputs = safe_out
                if recorder is not None:
                    recorder.add(
                        CapturedSpanRecord(
                            name=name,
                            run_type=run_type,
                            status="error" if err_text else "success",
                            latency_ms=latency_ms,
                            metadata=merged_meta,
                            inputs=safe_inputs,
                            outputs=safe_out,
                            error=err_text,
                            run_id=run_id_str,
                            trace_id=trace_id_str,
                        )
                    )
    else:
        try:
            yield handle
        except Exception as exc:
            caught_error = redact_sensitive_text(f"{type(exc).__name__}: {exc}")
            raise
        finally:
            latency_ms = round((time.perf_counter_ns() - start_ns) / 1_000_000, 3)
            if recorder is not None:
                merged_meta = redact_trace_payload({**safe_meta, **handle.metadata, "latency_ms": latency_ms})
                safe_out = redact_trace_payload(handle.outputs)
                err_text = handle.error_override or caught_error
                recorder.add(
                    CapturedSpanRecord(
                        name=name,
                        run_type=run_type,
                        status="error" if err_text else "success",
                        latency_ms=latency_ms,
                        metadata=merged_meta,
                        inputs=safe_inputs,
                        outputs=safe_out,
                        error=err_text,
                    )
                )


def _is_langsmith_context_active() -> bool:
    from langsmith.run_helpers import get_tracing_context

    ctx = get_tracing_context()
    return bool(ctx.get("enabled") or ctx.get("client") is not None)


def share_langsmith_trace(
    client: Client,
    *,
    run_id: str,
    project_name: str,
    trace_id: str | None = None,
) -> str:
    """Create a reviewer-accessible share URL via LangSmith's v0.18 runs.share API."""
    project = client.read_project(project_name=project_name)
    resolved_trace = trace_id or run_id

    async def _create_share() -> str | None:
        resp = await client.runs.share.create(
            run_id,
            session_id=str(project.id),
            trace_id=resolved_trace,
        )
        return resp.share_token

    try:
        asyncio.get_running_loop()
        with ThreadPoolExecutor(max_workers=1) as pool:
            token = pool.submit(asyncio.run, _create_share()).result()
    except RuntimeError:
        token = asyncio.run(_create_share())

    if not token:
        raise RuntimeError(f"LangSmith did not return a share_token for run {run_id}")
    host = getattr(client, "_host_url", None) or "https://smith.langchain.com"
    return f"{host.rstrip('/')}/public/{token}/r"
