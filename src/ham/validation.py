"""Validation and normalisation of memory fields.

These functions check values coming from callers (Python API, CLI, MCP tools, JSONL
imports) and raise :class:`~ham.errors.InvalidMemory` with a message that says what to
fix. They return the cleaned value.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from ham.errors import InvalidMemory
from ham.models import KINDS, Kind

MAX_CONTENT_LENGTH = 8_000
MAX_TAGS = 20
MAX_TAG_LENGTH = 64
MAX_LABEL_LENGTH = 128
"""Maximum length of ids and provenance labels (source_client, source_agent, ...)."""

_WHITESPACE = re.compile(r"\s+")


def validate_content(content: object) -> str:
    if not isinstance(content, str) or not content.strip():
        raise InvalidMemory("Memory content must be a non-empty string.")
    if len(content) > MAX_CONTENT_LENGTH:
        raise InvalidMemory(
            f"Memory content has {len(content)} characters; the maximum is {MAX_CONTENT_LENGTH}."
        )
    return content.strip()


def validate_kind(kind: object) -> Kind:
    if kind not in KINDS:
        raise InvalidMemory(f"Unknown kind {kind!r}; use one of: {', '.join(KINDS)}.")
    return kind  # type: ignore[return-value]


def validate_kinds(kinds: Iterable[str] | None) -> tuple[str, ...]:
    if kinds is None:
        return ()
    if isinstance(kinds, str):
        kinds = [kinds]
    return tuple(dict.fromkeys(validate_kind(kind) for kind in kinds))


def normalize_tags(tags: Iterable[str]) -> tuple[str, ...]:
    """Normalise tags: trimmed, lowercase, inner whitespace as ``-``, no duplicates.

    A single string is treated as one tag. Empty tags are dropped.
    """
    if isinstance(tags, str):
        tags = [tags]
    result: dict[str, None] = {}
    for tag in tags:
        if not isinstance(tag, str):
            raise InvalidMemory(f"Tags must be strings, got {tag!r}.")
        clean = _WHITESPACE.sub("-", tag.strip().lower())
        if not clean:
            continue
        if len(clean) > MAX_TAG_LENGTH:
            raise InvalidMemory(
                f"Tag {clean[:20]!r}... is longer than {MAX_TAG_LENGTH} characters."
            )
        result[clean] = None
    if len(result) > MAX_TAGS:
        raise InvalidMemory(f"A memory can have at most {MAX_TAGS} tags.")
    return tuple(result)


def optional_label(name: str, value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidMemory(f"{name} must be a string.")
    value = value.strip()
    if len(value) > MAX_LABEL_LENGTH:
        raise InvalidMemory(f"{name} is longer than {MAX_LABEL_LENGTH} characters.")
    return value or None


def required_label(name: str, value: object) -> str:
    label = optional_label(name, value)
    if label is None:
        raise InvalidMemory(f"{name} must be a non-empty string.")
    return label
