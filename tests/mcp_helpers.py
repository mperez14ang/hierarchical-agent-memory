"""Small helpers that let the MCP tests run against SDK 2.x and, on Python 3.10, SDK 1.x."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from ham.server import MCP_SDK_MAJOR


@asynccontextmanager
async def connect_in_process(server: Any) -> AsyncIterator[Any]:
    """Yield a client session connected to ``server`` in memory (no subprocess)."""
    if MCP_SDK_MAJOR >= 2:
        from mcp import Client

        async with Client(server) as client:
            yield client
    else:  # pragma: no cover - SDK 1.x
        from mcp.shared.memory import create_connected_server_and_client_session

        async with create_connected_server_and_client_session(server) as session:
            yield session


def field(model: Any, snake: str, camel: str) -> Any:
    """Read a field that SDK 2.x names in snake_case and SDK 1.x in camelCase."""
    return getattr(model, snake) if hasattr(model, snake) else getattr(model, camel)


def text_of(result: Any) -> str:
    return "\n".join(block.text for block in result.content)


def is_error(result: Any) -> bool:
    return bool(field(result, "is_error", "isError"))
