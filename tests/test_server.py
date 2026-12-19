from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest
from mcp_helpers import connect_in_process, field, is_error, text_of

from ham import HAM, server
from ham.server import (
    MAX_RECALL_LIMIT,
    SERVER_INSTRUCTIONS,
    HamTools,
    ToolError,
    create_server,
    tool_specs,
)

ID_PATTERN = re.compile(r"\b[0-9A-HJKMNP-TV-Z]{26}\b")

EXPECTED_TOOLS = {
    "ham_context": {"space"},
    "ham_remember": {"content", "kind", "tags", "pinned", "space"},
    "ham_recall": {"query", "space", "limit", "kinds", "tags"},
    "ham_supersede": {"id", "new_content"},
    "ham_forget": {"id", "hard"},
    "ham_spaces": {"prefix"},
    "ham_create_space": {"path", "description"},
    "ham_mount": {"space", "target"},
}
REQUIRED_ARGUMENTS = {
    "ham_context": set(),
    "ham_remember": {"content"},
    "ham_recall": {"query"},
    "ham_supersede": {"id", "new_content"},
    "ham_forget": {"id"},
    "ham_spaces": set(),
    "ham_create_space": {"path"},
    "ham_mount": {"space", "target"},
}


@pytest.fixture
def tools(ham: HAM) -> HamTools:
    return HamTools(ham, default_space="work/acme", source_client="codex", source_session="sess")


def first_id(text: str) -> str:
    match = ID_PATTERN.search(text)
    assert match, text
    return match.group(0)


# -- tool implementations, called directly -----------------------------------------------


def test_remember_uses_default_space_and_provenance(tools: HamTools, ham: HAM) -> None:
    text = tools.remember("Use uv for environments", kind="instruction", tags=["python"])
    memory = ham.get(first_id(text))
    assert memory.space == "work/acme"
    assert (memory.source_client, memory.source_session) == ("codex", "sess")
    assert memory.kind == "instruction"
    assert "work/acme" in text

    pinned = tools.remember("Answer in English", pinned=True, space="personal")
    assert "pinned" in pinned
    assert ham.get(first_id(pinned)).space == "personal"


def test_recall_and_context_text(tools: HamTools) -> None:
    tools.remember("Deploys run on GitHub Actions", kind="fact", space="work")
    tools.remember("Use PostgreSQL 16", kind="decision")
    recall = tools.recall("github deploys")
    assert "Deploys run on GitHub Actions" in recall
    assert "ancestor" in recall
    assert "No memories matching" in tools.recall("nothing-matches-this")
    assert "No memories yet" in tools.recall("", space="empty/space")
    assert "most recent" in tools.recall("", limit=500)

    context = tools.context()
    assert context.startswith("# HAM context: `work/acme`")
    assert "Use PostgreSQL 16" in context
    assert "GitHub Actions" in tools.context("work")


def test_supersede_and_forget(tools: HamTools, ham: HAM) -> None:
    old_id = first_id(tools.remember("Port is 8000", kind="fact"))
    reply = tools.supersede(old_id, "Port is 9000")
    new_id = ID_PATTERN.findall(reply)[-1]
    assert ham.get(old_id).status == "superseded"
    assert ham.get(new_id).supersedes == old_id
    assert ham.get(new_id).source_client == "codex"

    assert "Archived" in tools.forget(new_id)
    assert ham.get(new_id).status == "archived"
    assert "left unchanged" in tools.forget(old_id)
    assert "Deleted" in tools.forget(new_id, hard=True)
    assert ham.get(new_id) is None


def test_spaces_create_space_and_mount(tools: HamTools, ham: HAM) -> None:
    assert tools.spaces() == "No spaces yet."
    assert "Python style" in tools.create_space("shared/python", "Python style")
    assert tools.create_space("plain") == "Space `plain` is ready."
    assert "read-only" in tools.mount("work/acme", "shared/python")
    listing = tools.spaces()
    assert "`shared/python` — Python style" in listing
    assert "(mounts: `shared/python`)" in listing
    assert "`plain`" not in tools.spaces("shared")
    assert ham.get_space("work/acme").mounts == ("shared/python",)


@pytest.mark.parametrize(
    "call",
    [
        lambda t: t.remember("x", space="Bad Space"),
        lambda t: t.remember("", kind="note"),
        lambda t: t.remember("x", kind="opinion"),
        lambda t: t.recall("x", kinds=["opinion"]),
        lambda t: t.context("/bad"),
        lambda t: t.supersede("missing", "x"),
        lambda t: t.forget("missing"),
        lambda t: t.forget("missing", hard=True),
        lambda t: t.mount("a", "missing"),
        lambda t: t.create_space("UPPER"),
        lambda t: t.spaces("Bad Prefix"),
    ],
)
def test_invalid_calls_raise_tool_errors(tools: HamTools, call) -> None:
    with pytest.raises(ToolError):
        call(tools)


def test_tool_descriptions_tell_agents_when_to_call(tools: HamTools) -> None:
    specs = {spec.name: spec for spec in tool_specs(tools)}
    assert set(specs) == set(EXPECTED_TOOLS)
    assert "start of every task" in specs["ham_context"].description
    remember = specs["ham_remember"].description
    assert "Do not store chit-chat" in remember
    assert "ham_supersede" in remember
    assert "secrets" in remember
    assert "instead of storing a second memory" in specs["ham_supersede"].description
    for spec in specs.values():
        assert spec.description.strip()
        assert "{default_space}" not in spec.description
    assert "`work/acme`" in specs["ham_remember"].description
    assert "ham_context" in SERVER_INSTRUCTIONS
    assert specs["ham_recall"].annotations.model_dump(by_alias=True)["readOnlyHint"] is True
    assert specs["ham_forget"].annotations.model_dump(by_alias=True)["destructiveHint"] is True


# -- through the MCP protocol, in process -------------------------------------------------


def test_tools_over_mcp_in_process(ham: HAM) -> None:
    mcp_server = create_server(ham, default_space="proj", source_client="claude-code")

    async def scenario() -> None:
        async with connect_in_process(mcp_server) as client:
            listed = await client.list_tools()
            schemas = {
                tool.name: field(tool, "input_schema", "inputSchema") for tool in listed.tools
            }
            assert set(schemas) == set(EXPECTED_TOOLS)
            for name, schema in schemas.items():
                assert set(schema["properties"]) == EXPECTED_TOOLS[name]
                assert set(schema.get("required", [])) == REQUIRED_ARGUMENTS[name]
            kinds = schemas["ham_remember"]["properties"]["kind"]
            assert kinds["enum"] == ["fact", "decision", "preference", "instruction", "note"]
            descriptions = {tool.name: tool.description for tool in listed.tools}
            assert "start of every task" in descriptions["ham_context"]

            result = await client.call_tool(
                "ham_remember",
                {"content": "Prefer small pull requests", "kind": "preference", "tags": ["git"]},
            )
            assert not is_error(result)
            memory_id = first_id(text_of(result))

            result = await client.call_tool("ham_recall", {"query": "pull requests"})
            assert memory_id in text_of(result)

            result = await client.call_tool("ham_context", {})
            assert "Prefer small pull requests" in text_of(result)

            result = await client.call_tool("ham_remember", {"content": "x", "space": "Nope!"})
            assert is_error(result)
            assert "Space path" in text_of(result)

    asyncio.run(scenario())
    stored = ham.recall("proj", "pull requests")[0].memory
    assert stored.source_client == "claude-code"
    assert stored.source_session  # one generated id per server process


def test_create_server_defaults(monkeypatch: pytest.MonkeyPatch, isolated_environment) -> None:
    monkeypatch.setenv("HAM_CLIENT", "codex")
    monkeypatch.setenv("HAM_SPACE", "from-env")

    async def scenario(store: HAM) -> None:
        async with connect_in_process(create_server(store)) as client:
            await client.call_tool("ham_remember", {"content": "env defaults"})

    with HAM() as store:
        asyncio.run(scenario(store))
        memory = store.recall("from-env", "env defaults")[0].memory
    assert memory.source_client == "codex"
    assert (Path(isolated_environment) / "ham.db").is_file()


def test_serve_runs_the_stdio_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    monkeypatch.setattr(
        server.MCPServer, "run", lambda self, transport="stdio": calls.append(transport)
    )
    server.serve(space="some/space")
    assert calls == ["stdio"]


def test_recall_limit_is_capped(tools: HamTools) -> None:
    for number in range(MAX_RECALL_LIMIT + 5):
        tools.remember(f"bulk note {number}")
    text = tools.recall("bulk", limit=1000)
    assert f"{MAX_RECALL_LIMIT} memories" in text
