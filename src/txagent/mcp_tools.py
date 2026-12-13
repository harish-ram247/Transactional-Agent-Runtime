"""Four local MCP tool servers with memory and stdio transports."""

import argparse
import asyncio
import os
import sys
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.shared.exceptions import McpError
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import Tool
from pydantic import Field

from .domain import ALL_SERVICES, SERVICES, TOOLS, Call, Effect, StrictModel, workflow_for
from .storage import Rejected, ServiceStore


class Lookup(StrictModel):
    key: str = Field(min_length=1)


class TransportError(Exception):
    """The client cannot determine what effect, if any, was applied."""


def request_timeout() -> timedelta:
    """Read the MCP request deadline, including in a fresh crash worker."""
    variable = "TXAGENT_MCP_REQUEST_TIMEOUT_SECONDS"
    message = f"{variable} must be an integer from 1 to 300"
    try:
        seconds = int(os.environ.get(variable, "10"))
    except ValueError as exc:
        raise ValueError(message) from exc
    if not 1 <= seconds <= 300:
        raise ValueError(message)
    return timedelta(seconds=seconds)


def service_server(service: str, root: Path) -> Server:
    store = ServiceStore(root / f"{service}.sqlite")
    names = [name for name, spec in TOOLS.items() if spec.service == service]
    status = f"{service}_status"
    server: Server = Server(service)

    @server.list_tools()
    async def list_tools() -> list[Tool]:
        return [
            Tool(
                name=name,
                description=f"Simulated {name} operation",
                inputSchema=Call.model_json_schema(),
            )
            for name in names
        ] + [
            Tool(
                name=status,
                description="Look up a durable effect by key",
                inputSchema=Lookup.model_json_schema(),
            )
        ]

    @server.call_tool()
    async def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name == status:
            effect = store.lookup(Lookup.model_validate(arguments).key)
            return {"effect": effect.model_dump(mode="json") if effect else None}
        if name not in names:
            raise ValueError(f"Unknown {service} tool: {name}")
        call = Call.model_validate(arguments)
        workflow = workflow_for(call.order)
        if name not in (*workflow.steps, *workflow.compensations):
            return {"rejected": "Tool is outside the request's workflow"}
        if name == "stock":
            return {"available": store.stock()}
        try:
            return {"effect": store.apply(name, call).model_dump(mode="json")}
        except Rejected as exc:
            return {"rejected": str(exc)}

    return server


class ToolClient:
    def __init__(self, sessions: dict[str, ClientSession]) -> None:
        self.sessions = sessions

    async def invoke(self, tool: str, call: Call) -> dict[str, Any]:
        return await self.request(TOOLS[tool].service, tool, call.model_dump(mode="json"))

    async def lookup(self, tool: str, key: str) -> Effect | None:
        spec = TOOLS[tool]
        if spec.status_lookup is None:
            raise ValueError(f"{tool} has no status lookup")
        data = await self.request(spec.service, spec.status_lookup, {"key": key})
        effect = Effect.model_validate(data["effect"]) if data["effect"] is not None else None
        return effect

    async def request(self, service: str, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            result = await self.sessions[service].call_tool(tool, arguments)
        except (McpError, OSError) as exc:
            raise TransportError(str(exc)) from exc
        if result.isError or result.structuredContent is None:
            raise TransportError(f"{service}/{tool}: {result.content}")
        if "rejected" in result.structuredContent:
            raise Rejected(result.structuredContent["rejected"])
        return result.structuredContent


@asynccontextmanager
async def connect(
    root: Path, transport: str, services: tuple[str, ...] = SERVICES
) -> AsyncIterator[ToolClient]:
    sessions = {}
    timeout = request_timeout()
    execution_error: Exception | None = None
    async with AsyncExitStack() as stack:
        for service in services:
            if transport == "memory":
                context = create_connected_server_and_client_session(
                    service_server(service, root), read_timeout_seconds=timeout
                )
                session = await stack.enter_async_context(context)
            elif transport == "stdio":
                parameters = StdioServerParameters(
                    command=sys.executable,
                    args=["-m", "txagent.mcp_tools", service, str(root.resolve())],
                )
                read, write = await stack.enter_async_context(stdio_client(parameters))
                session = await stack.enter_async_context(
                    ClientSession(read, write, read_timeout_seconds=timeout)
                )
                await session.initialize()
            else:
                raise ValueError(f"Unknown transport: {transport}")
            sessions[service] = session
        try:
            yield ToolClient(sessions)
        except Exception as exc:
            # Let the transport task groups close normally before raising an executor error.
            execution_error = exc
    if execution_error is not None:
        raise execution_error


async def serve(service: str, root: Path) -> None:
    server = service_server(service, root)
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("service", choices=ALL_SERVICES)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    asyncio.run(serve(args.service, args.root))
