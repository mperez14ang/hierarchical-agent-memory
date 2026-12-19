"""Plain-text and Markdown rendering shared by the CLI and the MCP server.

The output is written for two readers at once: a person skimming a terminal and an agent
reading a tool result. Every memory line shows its id so it can be superseded or
forgotten later, plus enough provenance to judge how much to trust it.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # Imported for type hints only, to avoid an import cycle with models.
    from ham.models import Briefing, Memory, RecallHit, ScopeEntry, Space

_BRIEFING_SECTIONS = (
    ("Pinned", "pinned"),
    ("Instructions", "instructions"),
    ("Preferences", "preferences"),
    ("Decisions", "decisions"),
    ("Recent facts and notes", "recent"),
)


def _indent_continuation(text: str, indent: str) -> str:
    """Indent every line after the first so multi-line content stays inside its bullet."""
    return text.strip().replace("\n", "\n" + indent)


def memory_meta(memory: Memory, *, origin: str | None = None, score: float | None = None) -> str:
    """One line of metadata: id, kind, space, origin, score, tags and provenance."""
    space = f"{memory.space} ({origin})" if origin else memory.space
    parts = [f"id: {memory.id}", memory.kind, space]
    if score is not None:
        parts.append(f"score {score:.3f}")
    if memory.pinned:
        parts.append("pinned")
    if memory.tags:
        parts.append("tags: " + ", ".join(memory.tags))
    parts.append(f"by {memory.source_client} on {memory.created_at[:10]}")
    return " · ".join(parts)


def memory_bullet(memory: Memory) -> str:
    """Render a memory as a two-line Markdown bullet."""
    content = _indent_continuation(memory.content, "  ")
    return f"- {content}\n  {memory_meta(memory)}"


def scope_line(scope: Iterable[ScopeEntry]) -> str:
    return " → ".join(f"`{entry.space}` ({entry.origin})" for entry in scope)


def briefing_markdown(briefing: Briefing) -> str:
    """Render a :class:`~ham.models.Briefing` as Markdown."""
    lines = [
        f"# HAM context: `{briefing.space}`",
        "",
        f"Scope: {scope_line(briefing.scope)}",
    ]
    if briefing.is_empty:
        lines += [
            "",
            "No memories in this scope yet. Store durable decisions, preferences, "
            "instructions and facts as you learn them.",
        ]
        return "\n".join(lines) + "\n"
    for title, attribute in _BRIEFING_SECTIONS:
        memories: Sequence[Memory] = getattr(briefing, attribute)
        if memories:
            lines += ["", f"## {title}", ""]
            lines += [memory_bullet(memory) for memory in memories]
    return "\n".join(lines) + "\n"


def hits_text(hits: Sequence[RecallHit], *, query: str, space: str) -> str:
    """Render recall hits as a numbered list."""
    query = query.strip()
    if not hits:
        if query:
            return f'No memories matching "{query}" in `{space}`, its ancestors or its mounts.'
        return f"No memories yet in `{space}`, its ancestors or its mounts."
    noun = "memory" if len(hits) == 1 else "memories"
    if query:
        header = f'{len(hits)} {noun} matching "{query}" for `{space}`, best first:'
    else:
        header = f"{len(hits)} most recent {noun} in scope of `{space}`:"
    lines = [header]
    for number, hit in enumerate(hits, start=1):
        content = _indent_continuation(hit.memory.content, "   ")
        meta = memory_meta(hit.memory, origin=hit.origin, score=hit.score)
        lines += ["", f"{number}. {content}", f"   {meta}"]
    return "\n".join(lines)


def spaces_text(spaces: Sequence[Space]) -> str:
    """Render a list of spaces, one per line."""
    if not spaces:
        return "No spaces yet."
    lines = []
    for space in spaces:
        line = f"- `{space.path}`"
        if space.description:
            line += f" — {space.description}"
        if space.mounts:
            line += " (mounts: " + ", ".join(f"`{m}`" for m in space.mounts) + ")"
        lines.append(line)
    return "\n".join(lines)
