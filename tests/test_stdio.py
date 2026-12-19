"""End-to-end: launch ``python -m ham serve`` and talk to it over stdio with the MCP SDK."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp_helpers import field, is_error, text_of

from ham import HAM

TIMEOUT_SECONDS = 60


def test_stdio_server_round_trip(tmp_path: Path) -> None:
    home = tmp_path / "home"
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "ham", "serve"],
        env={"HAM_HOME": str(home), "HAM_CLIENT": "stdio-test", "HAM_SPACE": "e2e/project"},
        cwd=str(tmp_path),
    )

    async def scenario() -> None:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                initialized = await session.initialize()
                assert field(initialized, "server_info", "serverInfo").name == "ham"
                assert "ham_context" in (initialized.instructions or "")

                listed = await session.list_tools()
                assert {tool.name for tool in listed.tools} >= {
                    "ham_remember",
                    "ham_recall",
                    "ham_context",
                }

                remembered = await session.call_tool(
                    "ham_remember",
                    {"content": "The e2e suite talks to a real subprocess", "kind": "fact"},
                )
                assert not is_error(remembered), text_of(remembered)

                recalled = await session.call_tool("ham_recall", {"query": "real subprocess"})
                assert not is_error(recalled)
                assert "The e2e suite talks to a real subprocess" in text_of(recalled)

    asyncio.run(asyncio.wait_for(scenario(), TIMEOUT_SECONDS))

    with HAM(home / "ham.db") as store:
        memory = store.recall("e2e/project", "subprocess")[0].memory
    assert memory.source_client == "stdio-test"
    assert memory.space == "e2e/project"
