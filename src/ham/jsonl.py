"""The JSON Lines export format.

An export is UTF-8 text with one JSON object per line:

* a header: ``{"type": "header", "format": "ham-jsonl", "version": 1, ...}``;
* one ``{"type": "space", ...}`` record per space, with its ``mounts``;
* one ``{"type": "memory", ...}`` record per memory (all statuses), oldest first.

Imports accept the same records. A record without ``"type"`` is read as a memory, and
for memories ``id``, ``kind``, ``status`` and timestamps are optional, so a hand-written
file such as ``{"space": "work", "content": "We deploy on Fridays"}`` is a valid import.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from typing import IO, Any

from ham import queries
from ham._version import __version__
from ham.errors import HAMError, ImportFormatError, InvalidMemory
from ham.ids import new_id
from ham.models import STATUSES, Memory, Space
from ham.paths import validate_space_path
from ham.timeutil import normalize_iso, now_iso
from ham.validation import (
    MAX_LABEL_LENGTH,
    normalize_tags,
    optional_label,
    required_label,
    validate_content,
    validate_kind,
)

EXPORT_FORMAT = "ham-jsonl"
EXPORT_VERSION = 1


def write_export(fp: IO[str], spaces: Iterable[Space], memories: Iterable[Memory]) -> int:
    """Write a complete export to ``fp`` and return the number of memories written."""
    header = {
        "type": "header",
        "format": EXPORT_FORMAT,
        "version": EXPORT_VERSION,
        "ham_version": __version__,
        "exported_at": now_iso(),
    }
    _write_json_line(fp, header)
    for space in spaces:
        _write_json_line(fp, {"type": "space", **space.to_dict()})
    count = 0
    for memory in memories:
        _write_json_line(fp, {"type": "memory", **memory.to_dict()})
        count += 1
    return count


def import_records(conn: sqlite3.Connection, records: Iterable[tuple[int, dict[str, Any]]]) -> int:
    """Apply parsed records inside the caller's transaction; return memories added.

    Mounts are added last, once every space in the file exists. Memories whose id is
    already in the database are skipped.
    """
    added = 0
    mounts: list[tuple[int, str, str]] = []
    for line_no, record in records:
        with _import_errors(line_no):
            targets = _import_record(conn, record)
            if targets is None:
                added += 1
            else:
                mounts += [(line_no, space, target) for space, target in targets]
    for line_no, space, target in mounts:
        with _import_errors(line_no):
            queries.ensure_space(conn, target)
            queries.add_mount(conn, space, target)
    return added


def _write_json_line(fp: IO[str], record: dict[str, Any]) -> None:
    fp.write(json.dumps(record, ensure_ascii=False) + "\n")


def read_records(fp: IO[str]) -> Iterator[tuple[int, dict[str, Any]]]:
    for line_no, line in enumerate(fp, start=1):
        if line_no == 1:
            line = line.removeprefix("\ufeff")  # a byte order mark, as Windows tools write
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ImportFormatError(f"Line {line_no}: invalid JSON ({exc.msg}).") from exc
        if not isinstance(record, dict):
            raise ImportFormatError(f"Line {line_no}: expected a JSON object.")
        yield line_no, record


@contextmanager
def _import_errors(line_no: int) -> Iterator[None]:
    """Report any validation error raised while importing a line as ImportFormatError."""
    try:
        yield
    except (HAMError, ValueError, TypeError, KeyError) as exc:
        raise ImportFormatError(f"Line {line_no}: {exc}") from exc


def _import_record(
    conn: sqlite3.Connection, record: dict[str, Any]
) -> list[tuple[str, str]] | None:
    """Apply one import record.

    Returns None when a new memory was added, otherwise the (space, target) mounts to
    add once every space exists (an empty list for records that add no mounts).
    """
    record_type = record.get("type", "memory")
    if record_type == "header":
        _check_header(record)
        return []
    if record_type == "space":
        return _import_space(conn, record)
    if record_type == "memory":
        added = queries.insert_memory(conn, memory_from_record(conn, record))
        return None if added else []
    raise ImportFormatError(f"unknown record type {record_type!r}.")


def _check_header(record: dict[str, Any]) -> None:
    if record.get("format") != EXPORT_FORMAT:
        raise ImportFormatError(f"not a {EXPORT_FORMAT} export.")
    version = record.get("version")
    if not isinstance(version, int) or version > EXPORT_VERSION:
        raise ImportFormatError(
            f"export format version {version!r} is not supported "
            f"(this HAM reads up to {EXPORT_VERSION})."
        )


def _import_space(conn: sqlite3.Connection, record: dict[str, Any]) -> list[tuple[str, str]]:
    """Create the space of a space record; return its mounts to add once all spaces exist."""
    path = validate_space_path(record.get("path"))
    queries.ensure_space(conn, path, normalize_iso(record.get("created_at") or now_iso()))
    description = record.get("description")
    if isinstance(description, str) and description.strip():
        conn.execute(
            "UPDATE spaces SET description = ? WHERE path = ? AND description IS NULL",
            (description.strip(), path),
        )
    mounts = record.get("mounts") or []
    if not isinstance(mounts, list):
        raise ImportFormatError(f"space {path!r}: 'mounts' must be a list.")
    return [(path, validate_space_path(target)) for target in mounts]


def memory_from_record(conn: sqlite3.Connection, record: dict[str, Any]) -> Memory:
    """Validate an imported memory record, fill in optional fields and create its space."""
    now = now_iso()
    created_at = normalize_iso(record.get("created_at") or now)
    status = record.get("status", "active")
    if status not in STATUSES:
        raise InvalidMemory(f"unknown status {status!r}")
    memory_id = record.get("id") or new_id()
    if not isinstance(memory_id, str) or len(memory_id) > MAX_LABEL_LENGTH:
        raise InvalidMemory(f"id must be a string of at most {MAX_LABEL_LENGTH} characters")
    pinned = record.get("pinned", False)
    if not isinstance(pinned, bool):
        raise InvalidMemory("pinned must be true or false")
    memory = Memory(
        id=memory_id,
        space=validate_space_path(record.get("space")),
        content=validate_content(record.get("content")),
        kind=validate_kind(record.get("kind", "note")),
        tags=normalize_tags(record.get("tags") or ()),
        pinned=pinned,
        status=status,
        supersedes=optional_label("supersedes", record.get("supersedes")),
        source_client=required_label("source_client", record.get("source_client") or "import"),
        source_agent=optional_label("source_agent", record.get("source_agent")),
        source_session=optional_label("source_session", record.get("source_session")),
        created_at=created_at,
        updated_at=normalize_iso(record.get("updated_at") or created_at),
    )
    queries.ensure_space(conn, memory.space)
    return memory
