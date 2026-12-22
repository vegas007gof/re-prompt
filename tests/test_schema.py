import json

import pytest

from bot.services.ai import DEMO_BUNDLE
from bot.services.schema import PromptBundle, PromptParseError, parse_prompt_bundle


def test_parses_demo_bundle() -> None:
    bundle = parse_prompt_bundle(json.dumps(DEMO_BUNDLE, ensure_ascii=False))
    assert bundle == PromptBundle.model_validate(DEMO_BUNDLE)


def test_parses_markdown_fenced_json() -> None:
    raw = "```json\n" + json.dumps(DEMO_BUNDLE, ensure_ascii=False) + "\n```"
    bundle = parse_prompt_bundle(raw)
    assert bundle.midjourney == DEMO_BUNDLE["midjourney"]


def test_extracts_json_from_surrounding_text() -> None:
    raw = "Here is the result:\n" + json.dumps(DEMO_BUNDLE) + "\nDone."
    bundle = parse_prompt_bundle(raw)
    assert bundle.summary_ru == DEMO_BUNDLE["summary_ru"]


def test_empty_response_raises() -> None:
    with pytest.raises(PromptParseError):
        parse_prompt_bundle("   ")


def test_missing_field_raises() -> None:
    payload = dict(DEMO_BUNDLE)
    payload.pop("kling")
    with pytest.raises(PromptParseError):
        parse_prompt_bundle(json.dumps(payload))


def test_long_fields_are_clipped_and_list_is_trimmed() -> None:
    payload = dict(DEMO_BUNDLE)
    payload["what_i_saw"] = [f"item {i} " + "x" * 300 for i in range(8)]
    payload["midjourney"] = "word " * 400
    bundle = parse_prompt_bundle(json.dumps(payload))
    assert len(bundle.what_i_saw) == 5
    assert all(len(item) <= 160 for item in bundle.what_i_saw)
    assert len(bundle.midjourney) <= 901


def test_string_observations_are_wrapped_in_list() -> None:
    payload = dict(DEMO_BUNDLE)
    payload["what_i_saw"] = "single observation"
    bundle = parse_prompt_bundle(json.dumps(payload))
    assert bundle.what_i_saw == ["single observation"]
