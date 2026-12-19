"""Space paths: validation and hierarchy helpers.

A space path is a slash-separated list of segments, for example ``work/acme/api``.

Rules:

* each segment uses only lowercase letters, digits, ``.``, ``_`` and ``-``;
* segments ``.`` and ``..`` are not allowed;
* no leading or trailing slash and no empty segments;
* at most :data:`MAX_DEPTH` segments.
"""

from __future__ import annotations

import re

from ham.errors import InvalidSpacePath

MAX_DEPTH = 8
SEPARATOR = "/"

_SEGMENT_RE = re.compile(r"[a-z0-9._-]+")
_INVALID_SEGMENT_CHARS = re.compile(r"[^a-z0-9._-]+")


def validate_space_path(path: object) -> str:
    """Return ``path`` unchanged if it is a valid space path, else raise InvalidSpacePath."""
    if not isinstance(path, str) or not path:
        raise InvalidSpacePath(f"Space path must be a non-empty string, got {path!r}.")
    if path.startswith(SEPARATOR) or path.endswith(SEPARATOR):
        raise InvalidSpacePath(f"Space path {path!r} must not start or end with '/'.")
    segments = path.split(SEPARATOR)
    if len(segments) > MAX_DEPTH:
        raise InvalidSpacePath(
            f"Space path {path!r} has {len(segments)} levels; the maximum is {MAX_DEPTH}."
        )
    for segment in segments:
        _validate_segment(path, segment)
    return path


def _validate_segment(path: str, segment: str) -> None:
    if not segment:
        raise InvalidSpacePath(f"Space path {path!r} contains an empty segment ('//').")
    if segment in (".", ".."):
        raise InvalidSpacePath(f"Space path {path!r} must not contain '.' or '..' segments.")
    if not _SEGMENT_RE.fullmatch(segment):
        raise InvalidSpacePath(
            f"Space path {path!r}: segment {segment!r} may only use lowercase letters, "
            "digits, '.', '_' and '-'."
        )


def is_valid_space_path(path: object) -> bool:
    """Return True if ``path`` is a valid space path."""
    try:
        validate_space_path(path)
    except InvalidSpacePath:
        return False
    return True


def parent(path: str) -> str | None:
    """Return the parent path, or None for a top-level space."""
    head, sep, _ = path.rpartition(SEPARATOR)
    return head if sep else None


def ancestors(path: str) -> list[str]:
    """Return the ancestors of ``path``, nearest first: ``a/b/c`` -> ``[a/b, a]``."""
    result = []
    current = parent(path)
    while current is not None:
        result.append(current)
        current = parent(current)
    return result


def lineage(path: str) -> list[str]:
    """Return ``path`` and its ancestors, root first: ``a/b/c`` -> ``[a, a/b, a/b/c]``."""
    return [*reversed(ancestors(path)), path]


def is_within(path: str, prefix: str) -> bool:
    """Return True if ``path`` is ``prefix`` or one of its descendants (segment-aware)."""
    return path == prefix or path.startswith(prefix + SEPARATOR)


def slugify_segment(text: str) -> str:
    """Turn free text (such as a directory name) into a valid path segment, or ``""``."""
    slug = _INVALID_SEGMENT_CHARS.sub("-", text.strip().lower()).strip("-")
    return "" if slug in (".", "..") else slug
