"""stdio MCP server for the ltspice_lab tools.

Run with ``ltspice-lab-mcp`` or ``python -m ltspice_lab.mcp_server``. It needs
the ``mcp`` package (``pip install "ltspice-lab[mcp]"``). The tools live in
:mod:`ltspice_lab.mcp_tools`; set ``LTSPICE_LAB_MCP_CASE_TOOLS=0`` to list
only ``circuit_case_list``/``circuit_case_check`` instead of each drill.
"""
from __future__ import annotations

from typing import Any

from .mcp_tools import SERVER_NAME, tool_functions


def _fastmcp_class() -> Any:
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError:  # mcp 2.x renamed the high-level server
        from mcp.server.mcpserver import MCPServer as FastMCP
    return FastMCP


def build_server(include_case_tools: bool | None = None) -> Any:
    """Create the server and register every lab tool on it."""
    server = _fastmcp_class()(SERVER_NAME)
    for fn in tool_functions(include_case_tools).values():
        server.tool()(fn)
    return server


def main() -> None:
    build_server().run()


if __name__ == "__main__":
    main()
