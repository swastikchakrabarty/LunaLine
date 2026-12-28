"""Validation tests for Phase 4 synthetic bilingual/Hinglish training dataset."""

from datetime import UTC, datetime
import json
from pathlib import Path

from lunaline.agents.detail_agent import _normalize_business_window
from lunaline.contracts.graph_state import DetailExtractionOutput

DATASET_PATH = Path(__file__).resolve().parents[2] / "data" / "training_examples.jsonl"


def test_training_examples_jsonl_exact_count_and_schema_compliance() -> None:
    raw_lines = [
        line
        for line in DATASET_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(raw_lines) == 10

    seen_ids: set[str] = set()
    seen_inputs: set[str] = set()
    languages_seen: set[str] = set()
    intents_seen: set[str] = set()

    for line in raw_lines:
        row = json.loads(line)
        assert row["id"] not in seen_ids
        seen_ids.add(row["id"])
        assert row["input"] not in seen_inputs
        seen_inputs.add(row["input"])

        # Explicit synthetic/non-PII verification
        assert "shramii" not in row["input"].lower()
        assert "@" not in row["input"]

        ctx = row["context"]
        assert ctx["timezone"] == "Asia/Kolkata"
        ref_date = datetime.strptime(ctx["reference_date"], "%Y-%m-%d").date()

        parsed = DetailExtractionOutput.model_validate(row["output"])
        languages_seen.add(parsed.language)
        intents_seen.add(parsed.intent)

        expected_window = row["normalized_utc_window"]
        start_utc, end_utc, uncertain = _normalize_business_window(
            parsed,
            reference_date=ref_date,
            timezone_name=ctx["timezone"],
        )

        if expected_window is not None:
            assert uncertain is False
            assert start_utc == datetime.fromisoformat(
                expected_window["start_utc"].replace("Z", "+00:00")
            ).astimezone(UTC)
            assert end_utc == datetime.fromisoformat(
                expected_window["end_utc"].replace("Z", "+00:00")
            ).astimezone(UTC)
        else:
            if parsed.is_time_uncertain:
                assert start_utc is None and end_utc is None and uncertain is True
            elif parsed.preferred_start_hour_24 is None:
                assert start_utc is None and end_utc is None

    # Coverage across languages and core behaviors
    assert {"en", "hi", "hinglish"}.issubset(languages_seen)
    assert {
        "confirm",
        "cancel",
        "reschedule",
        "changed_mind",
        "urgent_hazard",
        "faq_question",
        "opt_out",
    }.issubset(intents_seen)

