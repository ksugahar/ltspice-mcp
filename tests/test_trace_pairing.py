"""Which instance a trace's name stands for, and which traces of two results are one.

The question is which instance path a trace's name names
(``device_names.trace_keys``), and from it which trace of one result is which
trace of another (``device_names.pair_traces``, behind the Python API's
``compare``). A schematic's export writes a part given a Prefix of X as ``X``
and its reference, and LTspice writes that part by its reference (recorded:
``export/hier_plain_top_run``, ``export/sheet_part_names``).
"""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path
from typing import Any

import pytest

from ltspice_mcp.lib.device_names import trace_keys
from ltspice_mcp.lib.raw_header import preflight_raw
from ltspice_mcp.lib.trace_names import from_schematic
from ltspice_mcp.state import SessionState
from tests import _ltspice_recorded as rec
from tests._ngspice_decks import run_ngspice
from tests.conftest import SyncApi


def _signals(build: str, case_id: str) -> list[str]:
    (plot,) = preflight_raw(rec.recorded(build, f"{case_id}.raw"), limits=rec.RAW_LIMITS).plots
    axis = 1 if plot.variables[0].declared_type in ("time", "frequency") else 0
    return [variable.name for variable in plot.variables[axis:]]


async def _compare(state: SessionState, here: Path, there: Path) -> dict[str, Any]:
    api = SyncApi(state)

    def compared() -> dict[str, Any]:
        return api.load_raw(here).compare(api.load_raw(there))

    return await asyncio.to_thread(compared)


@pytest.mark.parametrize("build", rec.BUILDS)
@pytest.mark.parametrize(
    ("case_id", "user"),
    [
        ("export/sheet_part_names", "Id(mb1:M1)"),
        ("export/sheet_part_names", "Id(xmb2:M1)"),
        ("export/sheet_part_names", "Ix(mb1:d)"),
        ("export/hier_plain_top_run", "Ix(x1:in)"),
    ],
)
def test_the_name_a_user_writes_is_a_key_of_the_trace(build: str, case_id: str, user: str):
    """The user's name is one of the keys of the trace LTspice wrote for it,
    and of no other trace."""
    (plot,) = preflight_raw(rec.recorded(build, f"{case_id}.raw"), limits=rec.RAW_LIMITS).plots
    assert from_schematic(plot)
    (asked,) = trace_keys(user, schematic=False)
    found = [
        variable.name
        for variable in plot.variables
        if asked in trace_keys(variable.name, schematic=True)
    ]
    assert len(found) == 1, (user, found)


def test_two_ngspice_runs_pair_every_trace(state_no_sim: SessionState, tmp_path: Path):
    """ngspice names a path with dots and keeps every X, one reading of
    each instance: two runs of the grid's deck pair every trace, and a name a
    user writes for LTspice is a key of the trace it finds."""
    first = run_ngspice(rec.INPUTS / "raw/trace_grid_tran.cir", tmp_path / "a", text=False)
    second = run_ngspice(rec.INPUTS / "raw/trace_grid_tran.cir", tmp_path / "b", text=True)
    api = SyncApi(state_no_sim)
    ours = api.load_raw(first, dialect="ngspice")
    theirs = api.load_raw(second, dialect="ngspice")
    result = ours.compare(theirs)
    assert not result.get("only_here") and not result.get("only_there"), result
    assert not result.get("ambiguous"), result
    assert len(result["signals"]) == len(ours.signals) - 1
    (asked,) = trace_keys("V(xa:xin:mid)", schematic=False)
    assert asked in trace_keys("v(xa.xin.mid)", schematic=False)


@pytest.mark.asyncio
async def test_a_device_of_a_sheet_run_is_selected_by_the_sheets_name(
    state_no_sim: SessionState, work_dir: Path
):
    """The operating point of part MB1 is selected as ``mb1``, the name the
    sheet and LTspice give it (``export/sheet_part_names``)."""
    from tests.conftest import dispatched

    staged = rec.stage_run("ltspice26", "export/sheet_part_names", work_dir / "ltspice26")
    reply = await dispatched(
        state_no_sim,
        "analyze_results",
        sources=[{"path": str(staged), "label": "dut"}],
        recipes=[{"key": "k", "metric": "operating_point", "device": "mb1"}],
    )
    assert not reply.get("failures"), reply
    (value,) = [entry["value"] for entry in reply["results"]["k"]["values"]]
    held = {name.lower() for name in value["currents"]}
    assert "id(mb1:m1)" in held and "id(mb2:m1)" not in held, held
    assert not any("xmb2" in name for name in held), held


#: The scopes that read a trace's keys, each with why: a deck's names, read
#: with no schematic, have one key, which a scope may take as the key.
_KEY_READERS = {
    ("lib/device_names.py", "_deck_key"): "a deck's own names: one reading",
    ("lib/result_observations.py", "saves_not_stored"): "a deck's .save names: one reading",
    ("lib/result_observations.py", "subcircuit_nodes_not_saved"): "a deck's cards: one reading",
    ("lib/trace_names.py", "_respelled"): "names read literally, then told apart by an X",
    ("api/_primitives.py", "RawResult._keyed_traces"): "every key, for pair_traces",
}
#: The scopes that pair two results' traces.
_PAIRERS = {("api/_primitives.py", "RawResult.compare"): "the Python API's compare"}
#: The scopes that read a name's instances (``instance_readings``).
_READERS = {
    ("lib/device_names.py", "_param_owner"): "a device-table name",
    ("lib/device_names.py", "_trace_paths"): "a trace's or a current's name",
}


def test_one_place_reads_a_names_instances_and_one_pairs_two_results():
    """Which instances a name stands for is read only by ``instance_readings``
    and its two readers; ``trace_keys`` is called only by the scopes named,
    and only with no schematic where a scope takes one key; two results'
    traces are paired only by ``pair_traces``. A caller that took the first
    of several keys, or paired traces by name itself, is how a trace comes to
    name another instance in silence."""
    from tests._source_scan import modules, scopes

    calls: dict[str, set[tuple[str, str]]] = {
        "trace_keys": set(),
        "pair_traces": set(),
        "instance_readings": set(),
    }
    single: set[tuple[str, str]] = set()
    for path, tree in modules().items():
        for scope, nodes in scopes(tree):
            for node in nodes:
                if not isinstance(node, ast.Call):
                    continue
                # A bare name or an attribute (``device_names.trace_keys``) alike.
                called = (
                    node.func.id
                    if isinstance(node.func, ast.Name)
                    else node.func.attr
                    if isinstance(node.func, ast.Attribute)
                    else None
                )
                if called in calls:
                    calls[called].add((path, scope))
                if called == "trace_keys":
                    schematic = next(k.value for k in node.keywords if k.arg == "schematic")
                    if not (isinstance(schematic, ast.Constant) and schematic.value is False):
                        single.add((path, scope))
    assert calls["trace_keys"] <= set(_KEY_READERS), sorted(
        calls["trace_keys"] - set(_KEY_READERS)
    )
    assert calls["pair_traces"] <= set(_PAIRERS), sorted(calls["pair_traces"])
    assert calls["instance_readings"] <= set(_READERS), sorted(calls["instance_readings"])
    # Only the pairing's own reader reads a result's names with their schematic
    # flag; every other caller reads a deck's names, which have one key.
    assert single <= {("api/_primitives.py", "RawResult._keyed_traces")}, sorted(single)
    for path, scope in _KEY_READERS:
        tree = modules()[path]
        (nodes,) = [n for s, n in scopes(tree) if s == scope]
        for node in nodes:
            if (
                isinstance(node, ast.Subscript)
                and isinstance(node.value, ast.Call)
                and (
                    (isinstance(node.value.func, ast.Name) and node.value.func.id == "trace_keys")
                    or (
                        isinstance(node.value.func, ast.Attribute)
                        and node.value.func.attr == "trace_keys"
                    )
                )
            ):
                pytest.fail(f"{path}:{node.lineno} takes one of trace_keys' keys")


# One instance a name, never two ----------------------------------------------


async def _bias(state: SessionState, raw: Path, **recipe: Any) -> dict[str, Any]:
    from tests.conftest import dispatched

    return await dispatched(
        state,
        "analyze_results",
        sources=[{"path": str(raw), "label": "dut"}],
        recipes=[{"key": "k", "metric": "operating_point", **recipe}],
    )


#: The card's spellings of an instance inside a subcircuit in a recorded
#: deck (``subckt-device-names``); LTspice prints the device table under
#: logopinfo, which ``log/subckt_names`` carries.
_DECK_SPELLINGS = ("xin", "xin:mtail", "xin.mtail")


@pytest.mark.asyncio
async def test_the_cards_spellings_select_alike_on_a_recorded_deck(
    state_no_sim: SessionState, work_dir: Path
):
    """The instance and the device inside it are selected by the card's
    spelling, with colons or dots alike, under every parent."""
    raw = rec.stage_run("ltspice26", "log/subckt_names", work_dir / "ltspice26")
    mine: dict[str, frozenset[str]] = {}
    for device in _DECK_SPELLINGS:
        reply = await _bias(state_no_sim, raw, device=device)
        assert not reply.get("failures"), (device, reply)
        (value,) = [entry["value"] for entry in reply["results"]["k"]["values"]]
        held = frozenset(
            name for bucket in ("currents", "device_op_points") for name in value[bucket]
        )
        assert held, (device, value)
        mine[device] = held
    for spelled in _DECK_SPELLINGS[1:]:
        assert mine[spelled] == mine[_DECK_SPELLINGS[1]], (spelled, mine)


_SHORTHAND_CASES = [
    ("ltspice26", "export/hier_device_logopinfo", ["u1.d1.id", "xu1.d1.id"], "@u1:d1[id]"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(("build", "case_id", "spellings", "table"), _SHORTHAND_CASES)
async def test_a_devices_parameter_is_read_by_either_reading_of_its_block_on_a_sheet_run(
    build: str,
    case_id: str,
    spellings: list[str],
    table: str,
    state_no_sim: SessionState,
    work_dir: Path,
):
    """The ``dev.param`` shorthand reads a part's device-table value by the
    sheet's name and by its card, as the device selector does: one reading
    of the instances for both (``device_names.instance_readings``)."""
    from tests.conftest import dispatched

    raw = rec.stage_run(build, case_id, work_dir / "run")
    for expr in spellings:
        reply = await dispatched(
            state_no_sim,
            "analyze_results",
            sources=[{"path": str(raw), "label": "dut"}],
            recipes=[{"key": "k", "metric": "value", "expr": expr}],
        )
        assert not reply.get("failures"), (expr, reply)
        (value,) = reply["results"]["k"]["values"]
        assert value["value"]["signal"].lower() == table, (expr, value)


@pytest.mark.asyncio
@pytest.mark.parametrize("device", ["u1", "xu1"])
async def test_a_block_on_an_ltspice_26_sheet_selects_its_table_values_and_its_currents(
    device: str, state_no_sim: SessionState, work_dir: Path
):
    """LTspice 26 writes block U1 (exported ``X§U1``) ``u1`` in its device
    table and its raw alike (``export/hier_device_logopinfo``): a name that
    selects D1's table values selects U1's port currents too, by the sheet's
    name or the card's."""
    raw = rec.stage_run("ltspice26", "export/hier_device_logopinfo", work_dir / "run")
    reply = await _bias(state_no_sim, raw, device=device)
    assert not reply.get("failures"), reply
    (value,) = [entry["value"] for entry in reply["results"]["k"]["values"]]
    assert set(value["currents"]) == {"Ix(u1:in)", "Ix(u1:out)"}, value
    assert {name.lower() for name in value["device_op_points"]} >= {"@u1:d1[id]"}, value


def _op_runs() -> list[Any]:
    """Every recorded run of each build whose raw is an operating point."""
    runs = []
    for build in rec.BUILDS:
        for case_id, entry in sorted(rec.manifest(build)["cases"].items()):
            if f"{case_id}.raw" not in entry["outputs"]:
                continue
            try:
                (plot, *_) = preflight_raw(
                    rec.recorded(build, f"{case_id}.raw"), limits=rec.RAW_LIMITS
                ).plots
            except Exception:
                continue
            if plot.plot_name.lower().startswith("operating point"):
                runs.append(pytest.param(build, case_id, id=f"{build}/{case_id}"))
    return runs


@pytest.mark.parametrize(("build", "case_id"), _op_runs())
def test_a_names_spelling_does_not_change_what_the_selector_selects(build: str, case_id: str):
    """For every instance and device of every recorded operating point, the
    card's spelling (``xa:xin``) and the result's own select the same, for the whole path and every part of it, and a device's
    own name selects it under every parent that has it
    (``device_names.device_query``). Every name that selects any of a
    device's values, its currents or its table's, selects all of them. A
    refusal is a difference too."""
    from ltspice_mcp.lib.device_names import _owner, device_query
    from ltspice_mcp.lib.log_parser import read_device_op_points
    from ltspice_mcp.lib.trace_names import plot_names_sheet_parts

    (plot, *_) = preflight_raw(rec.recorded(build, f"{case_id}.raw"), limits=rec.RAW_LIMITS).plots
    schematic = plot_names_sheet_parts(plot)
    names = [variable.name for variable in plot.variables]
    if rec.has(build, f"{case_id}.log"):
        names += list(read_device_op_points(rec.recorded(build, f"{case_id}.log")))
    owners = [
        (name, owner) for name in names if (owner := _owner(name, schematic=schematic)) is not None
    ]

    def selected(device: str) -> frozenset[str]:
        try:
            chosen = device_query(device, schematic=schematic, among=names)
        except ValueError as refused:
            return frozenset({f"refused: {refused}"})
        return frozenset(name for name in names if chosen(name))

    differ = []
    for name, owner in owners:
        # Every part of the path, from any instance to any below it: ``xin``
        # as well as ``xa:xin`` and ``xa:xin:mtail``.
        for start in range(len(owner.path)):
            for end in range(start + 1, len(owner.path) + 1):
                card = ":".join(owner.path[start:end])
                written = ":".join(owner.written[start:end])
                if selected(card) != selected(written) or name not in selected(card):
                    differ.append(
                        (name, card, written, sorted(selected(card)), sorted(selected(written)))
                    )
        if not owner.port:
            leaf = owner.path[-1]
            under = {n for n, o in owners if not o.port and o.path[-1] == leaf}
            if not under <= selected(leaf):
                differ.append((name, leaf, sorted(under - selected(leaf))))
    # A device is one identity, whether its table's name or its currents'
    # names carry it: every name that selects any of a device's values selects
    # all of them, the table's split spelling (``in:tail`` for ``Mtail``)
    # among the names asked.
    devices: dict[tuple[str, ...], set[str]] = {}
    for name, owner in owners:
        if not owner.port:
            devices.setdefault(owner.path, set()).add(name)
    asked: set[str] = set()
    for _, owner in owners:
        forms = [owner.path, owner.written]
        if not owner.port and len(owner.written[-1]) > 1:
            forms.append((*owner.written[:-1], owner.written[-1][1:]))
        for form in forms:
            for start in range(len(form)):
                for end in range(start + 1, len(form) + 1):
                    asked.add(":".join(form[start:end]))
    for spelled in sorted(asked):
        chosen = selected(spelled)
        for path, values in devices.items():
            if chosen & values and not values <= chosen:
                differ.append((spelled, ":".join(path), sorted(values - chosen)))
    assert not differ, differ
