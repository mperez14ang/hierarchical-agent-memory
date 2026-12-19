"""MCP server that exposes HAM to agents over stdio (``ham serve``).

The server registers eight tools, all prefixed ``ham_``. Their descriptions are written
for the agent that reads them: each one says *when* to call the tool, not only what it
does. Tool results are plain text or Markdown, the format agents read best.

Provenance: every memory written through the server records ``source_client`` from the
``HAM_CLIENT`` environment variable (``mcp`` if unset) and a ``source_session`` id that
is generated once per server process, i.e. once per agent session.

The server targets the official MCP Python SDK 2.x (``MCPServer``). On Python 3.10,
where only SDK 1.x is available, it falls back to the equivalent ``FastMCP`` class.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, NamedTuple

from mcp.types import ToolAnnotations

from ham._version import __version__
from ham.config import mcp_source_client, resolve_space
from ham.core import HAM
from ham.errors import HAMError
from ham.ids import new_id
from ham.models import Kind
from ham.paths import validate_space_path
from ham.render import hits_text, spaces_text

try:  # MCP Python SDK 2.x
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError

    MCP_SDK_MAJOR = 2
except ModuleNotFoundError:  # pragma: no cover - SDK 1.x, the only line for Python 3.10
    from mcp.server.fastmcp import FastMCP as MCPServer  # type: ignore[no-redef]
    from mcp.server.fastmcp.exceptions import ToolError  # type: ignore[no-redef]

    MCP_SDK_MAJOR = 1

__all__ = ["MCPServer", "HamTools", "ToolError", "create_server", "serve"]

SERVER_NAME = "ham"
MAX_RECALL_LIMIT = 50

SERVER_INSTRUCTIONS = """\
HAM (Hierarchical Agent Memory) is persistent memory shared by every agent and session \
of this user. Agents are ephemeral; context persists.

- At the start of every task, call ham_context and follow the instructions and \
preferences it returns.
- Before deciding something that may have been decided before, or when the user refers \
to an earlier session, call ham_recall.
- When you learn something durable (a decision and its reason, a user preference, a \
standing instruction, a project fact), store it with ham_remember. Do not store \
chit-chat, progress of the current task or secrets.
- When a stored memory is wrong or outdated, call ham_supersede instead of storing a \
contradicting duplicate.

Memory lives in spaces addressed by slash paths such as work/acme/api. Recall in a space \
also sees its ancestors (work/acme, work) and the spaces it mounts. Omit `space` to use \
this project's default space."""

_SPACE_ARG = (
    "- space: space path such as `work/acme/api`. Omit it to use this project's default "
    "space (currently `{default_space}`)."
)

CONTEXT_DESCRIPTION = f"""\
Load the memory briefing for a space: pinned memories, standing instructions, \
preferences and decisions from the space, its ancestors and its mounts, plus the most \
recent facts and notes. Call this once at the start of every task or session, before \
planning, and again if you move to a different space. Follow the instructions and \
preferences it contains unless the user says otherwise. Each memory shows its id for \
ham_supersede and ham_forget.

Arguments:
{_SPACE_ARG}"""

REMEMBER_DESCRIPTION = f"""\
Store one durable memory so that future sessions and other agents can use it. Call it \
when you learn something that will still matter later: a decision and its reason, a \
preference of the user, a standing instruction or convention, or a fact about the \
project or environment. Do not store chit-chat, step-by-step progress of the current \
task, information that is already in the repository, or secrets (passwords, tokens, \
keys). Keep each memory short and self-contained so that a different agent understands \
it months later. If it corrects or updates an existing memory, call ham_supersede with \
that memory's id instead; if unsure whether it is already stored, check with ham_recall \
first.

Arguments:
- content: the memory, one idea per memory, at most 8000 characters.
- kind: `instruction` (a rule to follow), `preference` (how the user likes things \
done), `decision` (a choice that was made, ideally with the reason), `fact` (something \
true about the project or environment) or `note` (anything else; the default).
- tags: optional short keywords that will help find the memory later.
- pinned: true only for the few memories that must appear in every briefing.
{_SPACE_ARG} Store knowledge that applies to many projects in an ancestor space \
(for example `work` or `personal`).

Returns the id of the new memory."""

RECALL_DESCRIPTION = f"""\
Search memory by keywords. Searches the space, its ancestors and the spaces it mounts; \
better text matches and closer spaces rank first. Call it before making a decision that \
may already have been made, when the user refers to something from an earlier session, \
and before ham_remember to avoid storing a duplicate. Results include ids for \
ham_supersede and ham_forget.

Arguments:
- query: keywords such as "database migrations". Pass an empty string to list the \
most recent memories in scope.
{_SPACE_ARG}
- limit: maximum number of results, 1 to {MAX_RECALL_LIMIT} (default 10).
- kinds: only return these kinds, for example ["decision", "instruction"].
- tags: only return memories that have all of these tags."""

SUPERSEDE_DESCRIPTION = """\
Correct or update a memory. Stores new_content as a new memory in the same space, with \
the same kind, tags and pinned flag, and marks the old memory as superseded: it is \
hidden from recall and briefings but kept as history. Use this whenever a stored memory \
is wrong, outdated or incomplete, instead of storing a second memory that contradicts \
the first.

Arguments:
- id: id of the memory to replace (shown by ham_context and ham_recall).
- new_content: the complete corrected memory, not a description of the change.

Returns the id of the new memory."""

FORGET_DESCRIPTION = """\
Remove a memory that is no longer relevant and has no replacement. By default the \
memory is archived: hidden from recall and briefings but kept in the database. Use \
hard=true only when the content must not be kept at all, for example a secret stored by \
mistake; deletion cannot be undone. To correct a memory, use ham_supersede instead.

Arguments:
- id: id of the memory.
- hard: delete permanently instead of archiving (default false)."""

SPACES_DESCRIPTION = """\
List memory spaces with their descriptions and mounts. Call it to discover which spaces \
exist before storing or searching outside the default space, or when the user mentions \
another project or area of their life.

Arguments:
- prefix: only list this space and the spaces below it, for example "work"."""

CREATE_SPACE_DESCRIPTION = """\
Create a space and any missing parent spaces, or update the description of an existing \
space. You rarely need this, because ham_remember creates spaces automatically; use it \
to describe what belongs in a space so that future agents store memories in the right \
place.

Arguments:
- path: lowercase slash path such as "work/acme/api": letters, digits, '.', '_' and \
'-', at most 8 levels.
- description: one sentence about what the space is for."""

MOUNT_DESCRIPTION = """\
Mount another space read-only into a space, so that recall and briefings in `space` \
also include the memories stored directly in `target` (ranked like a grandparent \
space). Use it to share a common set of conventions, such as "shared/python-style", \
with an unrelated project. Only mount when the user asks for it or clearly wants that \
knowledge shared. Mounts are not transitive and cycles are rejected.

Arguments:
- space: the space that gains read access; created if missing.
- target: the existing space to mount."""


@contextmanager
def _tool_errors() -> Iterator[None]:
    """Turn HAM validation and lookup errors into MCP tool errors the agent can read."""
    try:
        yield
    except (HAMError, ValueError) as exc:
        raise ToolError(str(exc)) from exc


class HamTools:
    """The implementation of the MCP tools, independent of the transport.

    Each public method is one tool. Methods return text for the agent and raise
    :class:`ToolError` with a readable message when a call is invalid.
    """

    def __init__(
        self,
        ham: HAM,
        *,
        default_space: str,
        source_client: str = "mcp",
        source_session: str | None = None,
    ) -> None:
        self.ham = ham
        self.default_space = validate_space_path(default_space)
        self.source_client = source_client
        self.source_session = source_session

    def _space(self, space: str | None) -> str:
        return validate_space_path(space) if space else self.default_space

    def context(self, space: str | None = None) -> str:
        with _tool_errors():
            return self.ham.context(self._space(space)).to_markdown()

    def remember(
        self,
        content: str,
        kind: Kind = "note",
        tags: list[str] | None = None,
        pinned: bool = False,
        space: str | None = None,
    ) -> str:
        with _tool_errors():
            memory = self.ham.remember(
                self._space(space),
                content,
                kind=kind,
                tags=tags or (),
                pinned=pinned,
                source_client=self.source_client,
                source_session=self.source_session,
            )
        pinned_note = " It is pinned." if memory.pinned else ""
        return f"Remembered {memory.id} in `{memory.space}` as {memory.kind}.{pinned_note}"

    def recall(
        self,
        query: str,
        space: str | None = None,
        limit: int = 10,
        kinds: list[Kind] | None = None,
        tags: list[str] | None = None,
    ) -> str:
        with _tool_errors():
            resolved = self._space(space)
            hits = self.ham.recall(
                resolved,
                query,
                limit=max(1, min(limit, MAX_RECALL_LIMIT)),
                kinds=kinds,
                tags=tags,
            )
        return hits_text(hits, query=query, space=resolved)

    def supersede(self, id: str, new_content: str) -> str:
        with _tool_errors():
            memory = self.ham.supersede(
                id,
                new_content,
                source_client=self.source_client,
                source_session=self.source_session,
            )
        return (
            f"Superseded {id} with {memory.id} in `{memory.space}`. "
            "The old memory is kept as history and hidden from recall."
        )

    def forget(self, id: str, hard: bool = False) -> str:
        with _tool_errors():
            if hard:
                self.ham.delete(id)
                return f"Deleted {id} permanently."
            memory = self.ham.archive(id)
        if memory.status == "archived":
            return (
                f"Archived {id}. It is hidden from recall and briefings but kept in the database."
            )
        return f"Memory {id} is {memory.status}, so it was left unchanged."

    def spaces(self, prefix: str | None = None) -> str:
        with _tool_errors():
            return spaces_text(self.ham.list_spaces(prefix or None))

    def create_space(self, path: str, description: str | None = None) -> str:
        with _tool_errors():
            space = self.ham.create_space(path, description)
        about = f": {space.description}" if space.description else ""
        return f"Space `{space.path}` is ready{about}."

    def mount(self, space: str, target: str) -> str:
        with _tool_errors():
            updated = self.ham.mount(space, target)
        return (
            f"Mounted `{target}` into `{updated.path}` read-only. Recall and briefings in "
            f"`{updated.path}` now include memories stored in `{target}`."
        )


class ToolSpec(NamedTuple):
    name: str
    title: str
    function: Callable[..., str]
    description: str
    annotations: ToolAnnotations


def _annotations(
    *, read_only: bool, destructive: bool = False, idempotent: bool = False
) -> ToolAnnotations:
    return ToolAnnotations(
        readOnlyHint=read_only,
        destructiveHint=destructive,
        idempotentHint=idempotent,
        openWorldHint=False,
    )


def tool_specs(tools: HamTools) -> list[ToolSpec]:
    """Describe every MCP tool: name, title, implementation, description, hints."""
    space_hint = {"default_space": tools.default_space}
    read_only = _annotations(read_only=True, idempotent=True)
    return [
        ToolSpec(
            "ham_context",
            "Load memory briefing",
            tools.context,
            CONTEXT_DESCRIPTION.format(**space_hint),
            read_only,
        ),
        ToolSpec(
            "ham_remember",
            "Remember",
            tools.remember,
            REMEMBER_DESCRIPTION.format(**space_hint),
            _annotations(read_only=False),
        ),
        ToolSpec(
            "ham_recall",
            "Search memory",
            tools.recall,
            RECALL_DESCRIPTION.format(**space_hint),
            read_only,
        ),
        ToolSpec(
            "ham_supersede",
            "Correct a memory",
            tools.supersede,
            SUPERSEDE_DESCRIPTION,
            _annotations(read_only=False),
        ),
        ToolSpec(
            "ham_forget",
            "Forget a memory",
            tools.forget,
            FORGET_DESCRIPTION,
            _annotations(read_only=False, destructive=True, idempotent=True),
        ),
        ToolSpec("ham_spaces", "List spaces", tools.spaces, SPACES_DESCRIPTION, read_only),
        ToolSpec(
            "ham_create_space",
            "Create or describe a space",
            tools.create_space,
            CREATE_SPACE_DESCRIPTION,
            _annotations(read_only=False, idempotent=True),
        ),
        ToolSpec(
            "ham_mount",
            "Mount a space",
            tools.mount,
            MOUNT_DESCRIPTION,
            _annotations(read_only=False, idempotent=True),
        ),
    ]


def _server_options() -> dict[str, Any]:
    options: dict[str, Any] = {
        "name": SERVER_NAME,
        "instructions": SERVER_INSTRUCTIONS,
        "log_level": "WARNING",
    }
    if MCP_SDK_MAJOR >= 2:
        options["version"] = __version__
    return options


def create_server(
    ham: HAM | None = None,
    *,
    default_space: str | None = None,
    source_client: str | None = None,
    source_session: str | None = None,
) -> MCPServer:
    """Build the MCP server.

    Args:
        ham: The memory store; defaults to ``HAM()`` (``$HAM_HOME/ham.db``).
        default_space: Space used when a tool call omits ``space``. Resolved with
            :func:`ham.config.resolve_space` (``HAM_SPACE``, ``.ham.toml``, ``default``).
        source_client: Provenance label; defaults to ``$HAM_CLIENT`` or ``mcp``.
        source_session: Session id recorded on new memories; a new id by default.
    """
    tools = HamTools(
        HAM() if ham is None else ham,
        default_space=resolve_space(default_space),
        source_client=source_client or mcp_source_client(),
        source_session=source_session or new_id(),
    )
    server = MCPServer(**_server_options())
    for spec in tool_specs(tools):
        server.add_tool(
            spec.function,
            name=spec.name,
            title=spec.title,
            description=spec.description,
            annotations=spec.annotations,
            structured_output=False,
        )
    return server


def serve(space: str | None = None) -> None:
    """Run the MCP server over stdio until the client disconnects."""
    with HAM() as ham:
        create_server(ham, default_space=space).run("stdio")
