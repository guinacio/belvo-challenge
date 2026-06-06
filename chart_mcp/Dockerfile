# Chart MCP server — a standalone FastMCP + Prefab service, symmetric with the
# provided Belvo MCP container. Build context is the repo root:
#   docker build -f chart_mcp/Dockerfile -t belvo-chart-mcp .
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app

# Reproducible, byte-compiled installs; copy (not link) into the image layer.
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

# Dependency layer: only the manifests + the installable package source, so this
# layer is cached unless deps or the finance_agent package change.
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
# Install ONLY the lean base deps (no agent/ui/dev groups) — the chart server
# needs just fastmcp + pydantic-settings. This keeps the image small.
RUN uv sync --frozen --no-default-groups

# Application code (the server itself).
COPY chart_mcp ./chart_mcp

# Bind to all interfaces inside the container so the published port is reachable.
ENV BELVO_CHART_MCP_HOST=0.0.0.0 \
    BELVO_CHART_MCP_PORT=8001

EXPOSE 8001

# Liveness check against the custom /health route (mirrors the Belvo MCP).
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
    CMD python -c "import sys,urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=2).status == 200 else 1)"

CMD ["uv", "run", "--frozen", "--no-default-groups", "python", "-m", "chart_mcp.server"]
