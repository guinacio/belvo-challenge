"""Chart MCP server package.

The FastMCP server lives in :mod:`chart_mcp.server`; the Streamlit-side renderers
in :mod:`chart_mcp.render`. Import those submodules directly -- the package root
intentionally performs **no eager imports** so the server can run with a lean
dependency set (no ``altair`` / ``prefab_ui``) in its Docker image, while the UI
imports ``chart_mcp.render`` in the full environment.
"""
