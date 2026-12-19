"""Data classes returned by the HAM API.

All models are immutable. :class:`Memory` and :class:`Space` convert to and from plain
dictionaries, which is also the shape used by the JSONL export.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from ham import render

Kind = Literal["fact", "decision", "preference", "instruction", "note"]
Status = Literal["active", "superseded", "archived"]
Origin = Literal["self", "ancestor", "mount"]

KINDS: tuple[Kind, ...] = ("fact", "decision", "preference", "instruction", "note")
STATUSES: tuple[Status, ...] = ("active", "superseded", "archived")
GUIDANCE_KINDS: tuple[Kind, ...] = ("instruction", "preference", "decision")
"""Kinds that tell an agent how to behave; briefings give them priority."""


@dataclass(frozen=True)
class Space:
    """A node in the space hierarchy."""

    path: str
    description: str | None
    created_at: str
    mounts: tuple[str, ...] = ()
    """Paths of the spaces this space mounts read-only."""

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "description": self.description,
            "created_at": self.created_at,
            "mounts": list(self.mounts),
        }


@dataclass(frozen=True)
class Memory:
    """One stored memory with its provenance."""

    id: str
    space: str
    content: str
    kind: Kind
    tags: tuple[str, ...]
    pinned: bool
    status: Status
    supersedes: str | None
    source_client: str
    source_agent: str | None
    source_session: str | None
    created_at: str
    updated_at: str

    @property
    def is_active(self) -> bool:
        return self.status == "active"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "space": self.space,
            "content": self.content,
            "kind": self.kind,
            "tags": list(self.tags),
            "pinned": self.pinned,
            "status": self.status,
            "supersedes": self.supersedes,
            "source_client": self.source_client,
            "source_agent": self.source_agent,
            "source_session": self.source_session,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Memory:
        """Build a Memory from :meth:`to_dict` output. Values are not validated here."""
        return cls(
            id=data["id"],
            space=data["space"],
            content=data["content"],
            kind=data.get("kind", "note"),
            tags=tuple(data.get("tags") or ()),
            pinned=bool(data.get("pinned", False)),
            status=data.get("status", "active"),
            supersedes=data.get("supersedes"),
            source_client=data.get("source_client") or "import",
            source_agent=data.get("source_agent"),
            source_session=data.get("source_session"),
            created_at=data["created_at"],
            updated_at=data.get("updated_at") or data["created_at"],
        )


@dataclass(frozen=True)
class ScopeEntry:
    """One space searched by a recall or briefing, and how it was reached."""

    space: str
    origin: Origin
    distance: int
    """0 for the requested space, n for its n-th ancestor, 2 for a mount."""


@dataclass(frozen=True)
class RecallHit:
    """A recall result: the memory, its score and where it came from."""

    memory: Memory
    score: float
    origin: Origin
    origin_space: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "memory": self.memory.to_dict(),
            "score": round(self.score, 6),
            "origin": self.origin,
            "origin_space": self.origin_space,
        }


@dataclass(frozen=True)
class Briefing:
    """What an agent should know before working in a space.

    Built by :meth:`ham.core.HAM.context`. Every list holds active memories only.
    """

    space: str
    scope: tuple[ScopeEntry, ...]
    pinned: tuple[Memory, ...] = ()
    instructions: tuple[Memory, ...] = ()
    preferences: tuple[Memory, ...] = ()
    decisions: tuple[Memory, ...] = ()
    recent: tuple[Memory, ...] = ()
    """The most recent facts and notes that are not pinned."""
    generated_at: str = field(default="", compare=False)

    @property
    def memories(self) -> tuple[Memory, ...]:
        """All memories in the briefing, in the order they are rendered."""
        return self.pinned + self.instructions + self.preferences + self.decisions + self.recent

    @property
    def is_empty(self) -> bool:
        return not self.memories

    def to_markdown(self) -> str:
        """Render the briefing as Markdown for an agent to read."""
        return render.briefing_markdown(self)

    def to_dict(self) -> dict[str, Any]:
        return {
            "space": self.space,
            "scope": [
                {"space": e.space, "origin": e.origin, "distance": e.distance} for e in self.scope
            ],
            "pinned": [m.to_dict() for m in self.pinned],
            "instructions": [m.to_dict() for m in self.instructions],
            "preferences": [m.to_dict() for m in self.preferences],
            "decisions": [m.to_dict() for m in self.decisions],
            "recent": [m.to_dict() for m in self.recent],
            "generated_at": self.generated_at,
        }
