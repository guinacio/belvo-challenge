"""Factories for MCP transports and Pydantic AI server handles.

Two consumers:

* :func:`build_belvo_client` returns a raw ``fastmcp.Client`` used by the
  data-access layer to call the Belvo MCP directly and parse responses.
* :func:`build_belvo_server` / :func:`build_chart_server` return Pydantic AI
  ``MCPServerStreamableHTTP`` toolsets to attach to the agent (later phases).
"""

from __future__ import annotations

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from pydantic_ai.mcp import MCPServerStreamableHTTP

from finance_agent.config import Settings


def _bearer_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def build_belvo_transport(settings: Settings) -> StreamableHttpTransport:
    """Build a Streamable HTTP transport to the Belvo MCP with bearer auth."""
    return StreamableHttpTransport(
        url=settings.belvo_mcp_url,
        headers=_bearer_headers(settings.belvo_mcp_token),
    )


def build_belvo_client(settings: Settings) -> Client[StreamableHttpTransport]:
    """Build a ``fastmcp.Client`` for the authenticated Belvo MCP."""
    return Client(build_belvo_transport(settings))


def build_belvo_server(settings: Settings) -> MCPServerStreamableHTTP:
    """Build the Pydantic AI Belvo MCP toolset (Streamable HTTP + bearer auth)."""
    return MCPServerStreamableHTTP(
        settings.belvo_mcp_url,
        headers=_bearer_headers(settings.belvo_mcp_token),
    )


def build_chart_server(settings: Settings) -> MCPServerStreamableHTTP:
    """Build the Pydantic AI chart MCP toolset (no auth)."""
    return MCPServerStreamableHTTP(settings.chart_mcp_url)
