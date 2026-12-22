from __future__ import annotations

import json
import re

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator


class PromptParseError(ValueError):
    """Raised when the vision model returns something that is not a valid prompt bundle."""


def _clip(value: str, limit: int) -> str:
    text = " ".join(str(value).split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;")
    return cut + "…"


class PromptBundle(BaseModel):
    model_config = ConfigDict(extra="ignore")

    summary_ru: str
    what_i_saw: list[str]
    midjourney: str
    flux: str
    negative: str
    kling: str

    @field_validator("summary_ru")
    @classmethod
    def normalize_summary(cls, value: str) -> str:
        text = _clip(value, 320)
        if not text:
            raise ValueError("summary_ru is empty")
        return text

    @field_validator("what_i_saw", mode="before")
    @classmethod
    def normalize_observations(cls, value: object) -> list[str]:
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, list):
            raise ValueError("what_i_saw must be a list")
        items = []
        for item in value:
            text = _clip(str(item), 160)
            if text:
                items.append(text)
        if not items:
            raise ValueError("what_i_saw is empty")
        return items[:4]

    @field_validator("midjourney", "flux", "kling")
    @classmethod
    def normalize_prompt(cls, value: str) -> str:
        text = _clip(value, 900)
        if not text:
            raise ValueError("prompt is empty")
        return text

    @field_validator("negative")
    @classmethod
    def normalize_negative(cls, value: str) -> str:
        text = _clip(value, 400)
        if not text:
            raise ValueError("negative prompt is empty")
        return text


def parse_prompt_bundle(raw: str) -> PromptBundle:
    if not raw or not raw.strip():
        raise PromptParseError("empty model response")

    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)

    candidates = [text]
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])

    last_error: Exception | None = None
    for candidate in candidates:
        try:
            return PromptBundle.model_validate_json(candidate)
        except (ValidationError, json.JSONDecodeError) as exc:
            last_error = exc

    raise PromptParseError("could not parse model response as JSON") from last_error
