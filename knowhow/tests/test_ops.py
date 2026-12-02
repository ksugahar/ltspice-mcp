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


@pytest.fixture
def clean_circuit_modules(monkeypatch):
    """Undo what loading an internal folder adds to ``sys.modules`` and ``sys.path``."""
    import sys

    def ours(key):
        return key == "circuit" or key.startswith("circuit.")

    before_path = list(sys.path)
    saved = {k: sys.modules.pop(k) for k in [k for k in sys.modules if ours(k)]}
    yield
    for key in [k for k in sys.modules if ours(k)]:
        del sys.modules[key]
    sys.modules.update(saved)
    sys.path[:] = before_path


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


def test_internal_folder_adds_ops_without_shadowing(tmp_path, monkeypatch, clean_circuit_modules):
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


# --- the server's argument policy -------------------------------------------


def _write_internal(root, body):
    pkg = root / "circuit"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "_shared.py").write_text("", encoding="utf-8")
    (pkg / "tools.py").write_text(body, encoding="utf-8")


def _sandboxed_state(root):
    from ltspice_mcp.config import ServerConfig
    from ltspice_mcp.state import SessionState

    return SessionState.create(
        ServerConfig(working_dir=root, allowed_paths=[root], run_code=False), available={}
    )


def test_tool_withholds_python_execution_and_file_writes(no_internal):
    from ltspice_mcp.errors import KnowhowOpError
    from ltspice_mcp.tools.knowhow import run_op

    names = {row["op"] for row in run_op("list", {})["ops"]}
    assert "schemdraw_to_netlist" not in names
    with pytest.raises(KnowhowOpError, match="executes the Schemdraw script"):
        run_op("schemdraw_to_netlist", {"script": "x = 1"})
    with pytest.raises(KnowhowOpError, match="writes no files"):
        run_op("forge_topology_contract_drill", {"max_cases": 1, "save_dir": "out"})
    listed = {row["op"]: row["signature"] for row in run_op("list", {})["ops"]}
    assert "save_dir" not in listed["forge_topology_contract_drill"]
    assert "use_ltspice" not in listed["asc_to_netlist"]


def test_list_takes_no_args(no_internal):
    from ltspice_mcp.errors import KnowhowOpError
    from ltspice_mcp.tools.knowhow import run_op

    with pytest.raises(KnowhowOpError, match="takes no args"):
        run_op("list", {"verbose": True})


def test_executable_arguments_are_withheld():
    from ltspice_mcp.tools import knowhow as tool

    assert tool._withheld("ngspice_exe")
    assert tool._withheld("netlist") is None


def test_every_published_path_argument_is_classified(no_internal):
    """A new op argument that names a file, folder or executable must be either
    resolved through the sandbox or withheld; this fails until it is."""
    import inspect
    import re

    from ltspice_mcp.tools import knowhow as tool

    known = tool._PATH_ARGS | tool._PATH_LIST_ARGS
    looks_like_path = re.compile(r"(^|_)(file|dir|dirs|path|root|exe)$")
    unclassified = {
        (name, param)
        for name, (_, fn) in ops.all_ops().items()
        for param in inspect.signature(fn).parameters
        if looks_like_path.search(param) and param not in known and tool._withheld(param) is None
    }
    assert not unclassified


def test_path_arguments_obey_allowed_paths(tmp_path, no_internal):
    from ltspice_mcp.errors import PathSecurityError
    from ltspice_mcp.tools.knowhow import run_op

    inside = tmp_path / "work"
    inside.mkdir()
    state = _sandboxed_state(inside)
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    with pytest.raises(PathSecurityError):
        run_op("netlist_to_asc", {"netlist": RC, "asy_search_dirs": [str(outside)]}, state)
    asc = run_op("netlist_to_asc", {"netlist": RC, "asy_search_dirs": [str(inside)]}, state)
    assert asc["result"].startswith("Version")


def test_as_json_value_decodes_only_objects_and_arrays():
    from ltspice_mcp.tools.knowhow import _as_json_value

    assert _as_json_value("") == ""
    assert _as_json_value("   ") == "   "
    assert _as_json_value("42") == "42"
    assert _as_json_value(' {"a": 1}') == {"a": 1}
    assert _as_json_value("[1, 2") == "[1, 2"
    assert _as_json_value((1, 2)) == [1, 2]


def test_listing_reply_names_no_folder_or_exception_text(tmp_path, monkeypatch, clean_circuit_modules):
    from ltspice_mcp.tools.knowhow import run_op

    _write_internal(tmp_path, "raise RuntimeError('secret detail at C:/private/place')\n")
    monkeypatch.setenv(internal.ENV, str(tmp_path))
    monkeypatch.setattr(internal, "_cache", {})
    reply = run_op("list", {})["internal"]
    assert reply["configured"] is True and reply["ops"] == 0
    assert "RuntimeError" in reply["error"]
    text = str(reply)
    assert str(tmp_path) not in text and "secret detail" not in text


def test_failed_internal_load_is_retried(tmp_path, monkeypatch, clean_circuit_modules):
    monkeypatch.setenv(internal.ENV, str(tmp_path))
    monkeypatch.setattr(internal, "_cache", {})
    assert internal.internal_ops().error  # no folder content yet
    _write_internal(tmp_path, "def circuit_late(x: int = 1):\n    '''Late.'''\n    return x\n")
    assert "circuit_late" in internal.internal_ops().ops and not internal.internal_ops().error


def test_a_circuit_package_from_elsewhere_is_not_taken_for_the_internal_one(
    tmp_path, monkeypatch, clean_circuit_modules
):
    import sys
    import types

    first = tmp_path / "first"
    second = tmp_path / "second"
    _write_internal(first, "def circuit_first():\n    '''First.'''\n    return 1\n")
    _write_internal(second, "def circuit_second():\n    '''Second.'''\n    return 2\n")
    monkeypatch.setattr(internal, "_cache", {})
    monkeypatch.setenv(internal.ENV, str(first))
    assert "circuit_first" in internal.internal_ops().ops
    monkeypatch.setenv(internal.ENV, str(second))
    found = internal.internal_ops()
    assert found.ops == {} and "restart" in (found.error or "")
    # A preloaded package of the same name from another project is refused too.
    for key in [k for k in sys.modules if k == "circuit" or k.startswith("circuit.")]:
        del sys.modules[key]
    stranger = types.ModuleType("circuit")
    stranger.__file__ = str(tmp_path / "other" / "circuit" / "__init__.py")
    monkeypatch.setitem(sys.modules, "circuit", stranger)
    monkeypatch.setattr(internal, "_cache", {})
    found = internal.internal_ops()
    assert found.ops == {} and "already loaded" in (found.error or "")


def test_guides_ship_inside_the_package():
    from pathlib import Path

    import ltspice_knowhow

    guides = Path(ltspice_knowhow.__file__).parent / "guides"
    for topic in ("conversion_gates", "ltspice_format", "pyltspice_api", "schemdraw"):
        text = ops.circuit_guide(topic)
        assert not text.startswith(("Topics:", "Guide ")), topic
    assert (guides / "schemdraw_guide.md").is_file()
