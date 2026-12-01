"""The ltspice_lab MCP server: registry, wrappers, case dispatch and stdio."""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

from ltspice_lab import mcp_tools

RC = """* rc
V1 in 0 1
R1 in out 1k
C1 out 0 1u
.tran 1m
.end
"""

RC_RENAMED = """* rc renamed
V1 a 0 1
R1 a b 1k
C1 b 0 1u
.tran 1m
.end
"""

RL = """* rl
V1 in 0 1
R1 in out 1k
L1 out 0 1m
.tran 1m
.end
"""


def test_registry_has_wrappers_and_library_tools():
    tools = mcp_tools.tool_functions(include_case_tools=True)
    for name in (
        "circuit_lab_status",
        "circuit_netlist_to_asc",
        "circuit_asc_to_netlist",
        "circuit_check_circuit",
        "circuit_compare_topology",
        "circuit_explain_operation",
        "circuit_run_operation_block_drill",
        "circuit_case_list",
        "circuit_case_check",
    ):
        assert name in tools
    assert "circuit_evaluate_mutation_trial" not in tools
    assert all(callable(f) and f.__doc__ for f in tools.values())


def test_hiding_case_tools_removes_only_drills():
    full = mcp_tools.tool_functions(include_case_tools=True)
    slim = mcp_tools.tool_functions(include_case_tools=False)
    dropped = set(full) - set(slim)
    assert len(dropped) >= 10
    assert all(n.startswith("circuit_run_") and n.endswith("_drill") for n in dropped)
    assert {"circuit_case_list", "circuit_case_check"} <= set(slim)


def test_case_tools_env(monkeypatch):
    monkeypatch.setenv(mcp_tools.LEGACY_ENV, "0")
    assert mcp_tools.case_tools_listed() is False
    monkeypatch.setenv(mcp_tools.LEGACY_ENV, "1")
    assert mcp_tools.case_tools_listed() is True


def test_round_trip_keeps_topology():
    asc = mcp_tools.circuit_netlist_to_asc(RC)
    assert asc.startswith("Version")
    back = mcp_tools.circuit_asc_to_netlist(asc)
    assert mcp_tools.circuit_compare_topology(RC, back)["equivalent"] is True


def test_compare_topology_ignores_names_but_not_parts():
    assert mcp_tools.circuit_compare_topology(RC, RC_RENAMED)["equivalent"] is True
    assert mcp_tools.circuit_compare_topology(RC, RL)["equivalent"] is False


def test_check_and_info():
    report = mcp_tools.circuit_check_circuit(RC, "cir")
    assert report["ok"] is True and report["warnings"] == []
    info = mcp_tools.circuit_info_circuit(RC, ".cir")
    assert info["format"] == "cir"
    with pytest.raises(ValueError, match="format must be one of"):
        mcp_tools.circuit_check_circuit(RC, "spice")


def test_theory_and_guides():
    assert "nodal" in mcp_tools.circuit_simulator_principles("mna").lower()
    assert mcp_tools.circuit_mna_micro_demo("all")
    assert mcp_tools.circuit_lab_guide().startswith("Topics:")
    assert "schemdraw" in mcp_tools.circuit_lab_guide("schemdraw").lower()


def test_case_check_runs_a_drill_and_refuses_unknown():
    listing = mcp_tools.circuit_case_list()
    ids = {c["case_id"] for c in listing["cases"]}
    assert "operation_block_drill" in ids
    result = mcp_tools.circuit_case_check("operation_block_drill", {"max_cases": 1})
    assert isinstance(result, dict) and result.get("ok") is True
    same = mcp_tools.circuit_case_check("circuit_run_operation_block_drill", {"max_cases": 1})
    assert same.get("ok") is True
    missing = mcp_tools.circuit_case_check("no_such_case")
    assert missing["ok"] is False and missing["error"] == "unknown_case_id"


def test_stdio_server_lists_and_calls_tools(tmp_path):
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    src = Path(mcp_tools.__file__).resolve().parents[1]
    env = dict(os.environ, PYTHONPATH=str(src), LTSPICE_LAB_MCP_CASE_TOOLS="0")
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "ltspice_lab.mcp_server"], env=env, cwd=str(tmp_path)
    )

    async def session_run():
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listed = await session.list_tools()
                names = {t.name for t in listed.tools}
                result = await session.call_tool(
                    "circuit_compare_topology", {"netlist_a": RC, "netlist_b": RC_RENAMED}
                )
                return names, result

    names, result = asyncio.run(asyncio.wait_for(session_run(), 120))
    expected = set(mcp_tools.tool_functions(include_case_tools=False))
    assert names == expected
    assert not result.isError
    payload = json.loads(result.content[0].text)
    assert payload["equivalent"] is True
