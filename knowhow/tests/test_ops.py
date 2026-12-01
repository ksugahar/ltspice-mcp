"""The knowhow ops and the server's knowhow tool."""
from __future__ import annotations

import pytest

from ltspice_knowhow import internal, ops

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


@pytest.fixture
def no_internal(monkeypatch):
    monkeypatch.setenv(internal.ENV, "")


def test_published_ops_include_wrappers_and_library_functions():
    tools = ops.tool_functions()
    for name in (
        "circuit_netlist_to_asc",
        "circuit_asc_to_netlist",
        "circuit_check_circuit",
        "circuit_compare_topology",
        "circuit_explain_operation",
        "circuit_run_operation_block_drill",
        "circuit_guide",
    ):
        assert name in tools
    assert "circuit_evaluate_mutation_trial" not in tools
    assert all(callable(f) and f.__doc__ for f in tools.values())


def test_all_ops_without_internal_are_the_published_ones(no_internal):
    every = ops.all_ops()
    assert {source for source, _ in every.values()} == {"published"}
    assert set(every) == {ops.op_name(n) for n in ops.tool_functions()}


def test_round_trip_keeps_topology():
    asc = ops.circuit_netlist_to_asc(RC)
    assert asc.startswith("Version")
    back = ops.circuit_asc_to_netlist(asc)
    assert ops.circuit_compare_topology(RC, back)["equivalent"] is True


def test_compare_topology_ignores_names_but_not_parts():
    assert ops.circuit_compare_topology(RC, RC_RENAMED)["equivalent"] is True
    assert ops.circuit_compare_topology(RC, RL)["equivalent"] is False


def test_check_and_info():
    report = ops.circuit_check_circuit(RC, "cir")
    assert report["ok"] is True and report["warnings"] == []
    assert ops.circuit_info_circuit(RC, ".cir")["format"] == "cir"
    with pytest.raises(ValueError, match="format must be one of"):
        ops.circuit_check_circuit(RC, "spice")


def test_theory_and_guides():
    assert "nodal" in ops.circuit_simulator_principles("mna").lower()
    assert ops.circuit_mna_micro_demo("all")
    assert ops.circuit_guide().startswith("Topics:")
    assert "schemdraw" in ops.circuit_guide("schemdraw").lower()


def test_internal_folder_adds_ops_without_shadowing(tmp_path, monkeypatch):
    pkg = tmp_path / "circuit"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "_shared.py").write_text("", encoding="utf-8")
    (pkg / "tools.py").write_text(
        "def circuit_private_probe(x: int = 1):\n"
        "    '''A private op.'''\n"
        "    return {'x': x, 'ok': False}\n"
        "def circuit_compare_topology(a, b):\n"
        "    '''Shadowed by the published op.'''\n"
        "    return 'internal'\n",
        encoding="utf-8",
    )
    monkeypatch.setenv(internal.ENV, str(tmp_path))
    monkeypatch.delitem(__import__("sys").modules, "circuit", raising=False)
    monkeypatch.delitem(__import__("sys").modules, "circuit.tools", raising=False)
    monkeypatch.delitem(__import__("sys").modules, "circuit._shared", raising=False)
    monkeypatch.setattr(internal, "_cache", {})
    every = ops.all_ops()
    assert every["private_probe"][0] == "internal"
    assert every["compare_topology"][0] == "published"


def test_missing_internal_folder_is_reported(tmp_path, monkeypatch):
    monkeypatch.setenv(internal.ENV, str(tmp_path))
    monkeypatch.setattr(internal, "_cache", {})
    found = internal.internal_ops()
    assert found.ops == {}
    assert "no circuit/tools.py" in (found.error or "")


async def test_server_tool_lists_and_runs_ops(no_internal):
    from ltspice_mcp.tools import get_tools

    _, dispatch = get_tools()
    tool = dispatch["knowhow"]
    state = None  # the knowhow tool reads no session state
    listed = await tool.handler({"op": "list"}, state)
    payload = listed.structured_content
    names = {row["op"] for row in payload["ops"]}
    assert "compare_topology" in names
    assert payload["internal"]["ops"] == 0

    ran = await tool.handler(
        {"op": "compare_topology", "args": {"netlist_a": RC, "netlist_b": RL}}, state
    )
    assert ran.structured_content["result"]["equivalent"] is False
    assert ran.structured_content["source"] == "published"


async def test_server_tool_refuses_unknown_op_and_bad_args(no_internal):
    from ltspice_mcp.errors import KnowhowOpError
    from ltspice_mcp.tools import get_tools

    _, dispatch = get_tools()
    tool = dispatch["knowhow"]
    state = None  # the knowhow tool reads no session state
    with pytest.raises(KnowhowOpError, match="no op"):
        await tool.handler({"op": "no_such_op"}, state)
    with pytest.raises(KnowhowOpError, match="takes"):
        await tool.handler({"op": "compare_topology", "args": {"wrong": 1}}, state)
