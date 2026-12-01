"""MCP tool functions for the ltspice_lab server.

This module only collects plain functions; it does not import the MCP SDK,
so it can be tested without it. :mod:`ltspice_lab.mcp_server` registers
every function returned by :func:`tool_functions`.

Every tool works offline on text you pass in. None of them starts LTspice:
for simulation use the upstream ``ltspice-mcp`` server in this repository.
"""
from __future__ import annotations

import inspect
import json
import os
from pathlib import Path
from typing import Any, Callable

from . import (
    eda_handoff,
    forge,
    knowledge,
    operation_drills,
    operation_reading,
    operation_waveforms,
)
from .conversion import asc_to_netlist, netlist_to_asc, schemdraw_to_netlist
from .conversion import netlist_to_schemdraw
from .measure import summarize_measure_log, summarize_stepped_measure_log
from .patentability import patentability_search_plan
from .simulator_theory import mna_micro_demo, simulator_principles, simulator_theory
from .topology import topology_equivalent, topology_signature

SERVER_NAME = "ltspice-lab"
LEGACY_ENV = "LTSPICE_LAB_MCP_CASE_TOOLS"

# Library functions named circuit_* that are not tools: they take Python
# objects (a trial-history store) that a tool call cannot pass.
_NOT_TOOLS = frozenset({"circuit_evaluate_mutation_trial"})

_LIBRARY_MODULES = (
    operation_reading,
    operation_drills,
    operation_waveforms,
    eda_handoff,
    forge,
    knowledge,
)

_FORMATS = ("asc", "cir", "py")
_GUIDES = {
    "conversion_gates": "CONVERSION_GATES.md",
    "ltspice_format": "ltspice_format_guide.md",
    "pyltspice_api": "pyltspice_api.md",
    "schemdraw": "schemdraw_guide.md",
}


def _format(fmt: str) -> str:
    value = str(fmt or "").strip().lower().lstrip(".")
    if value == "net":
        value = "cir"
    if value not in _FORMATS:
        raise ValueError(f"format must be one of {', '.join(_FORMATS)}, got {fmt!r}")
    return value


def circuit_lab_status() -> dict[str, Any]:
    """Describe this server: scope, tool count and whether case tools are listed."""
    return {
        "status": "ok",
        "server": SERVER_NAME,
        "scope": (
            "Offline SPICE/LTspice know-how: format conversion, linting, topology "
            "comparison, operation reading, solver-neutral review gates, forge "
            "drills and simulator theory. No tool starts LTspice."
        ),
        "tool_count": len(tool_functions()),
        "case_tools_listed": case_tools_listed(),
        "simulation": "use the upstream ltspice-mcp server for simulation",
    }


def circuit_netlist_to_asc(netlist: str, asy_search_dirs: list[str] | None = None) -> str:
    """Convert a SPICE netlist to LTspice .asc schematic text with automatic placement."""
    return netlist_to_asc(netlist, asy_search_dirs=asy_search_dirs)


def circuit_asc_to_netlist(
    asc_text: str,
    use_ltspice: bool = False,
    asy_search_dirs: list[str] | None = None,
) -> str:
    """Extract a SPICE netlist from LTspice .asc text.

    ``use_ltspice=False`` (default) uses the pure-Python extractor, which is
    deterministic. ``True`` asks an installed LTspice for its own netlist and
    falls back to Python when LTspice is missing.
    """
    return asc_to_netlist(asc_text, use_ltspice=bool(use_ltspice), asy_search_dirs=asy_search_dirs)


def circuit_netlist_to_schemdraw(netlist: str, name: str = "circuit") -> str:
    """Convert a SPICE netlist to a Schemdraw Python script."""
    return netlist_to_schemdraw(netlist, name)


def circuit_schemdraw_to_netlist(script: str, title: str = "circuit") -> str:
    """Convert a Schemdraw Python script back to a SPICE netlist."""
    return schemdraw_to_netlist(script, title)


def circuit_check_circuit(text: str, fmt: str = "cir", asy_search_dirs: list[str] | None = None) -> dict[str, Any]:
    """Lint .asc, .cir or Schemdraw text and check that a round trip keeps the topology.

    ``fmt`` is ``asc``, ``cir`` or ``py``. Returns ``info`` and ``warnings``;
    ``ok`` is true when there are no warnings.
    """
    from .cli import check_text

    info, warnings = check_text(text, _format(fmt), asy_search_dirs=asy_search_dirs, use_ltspice=False)
    return {"ok": not warnings, "format": _format(fmt), "info": list(info), "warnings": list(warnings)}


def circuit_info_circuit(text: str, fmt: str = "cir", asy_search_dirs: list[str] | None = None) -> dict[str, Any]:
    """Summarize .asc, .cir or Schemdraw text: components, nodes and directives."""
    from .cli import info_text

    return info_text(text, _format(fmt), asy_search_dirs=asy_search_dirs)


def circuit_compare_topology(netlist_a: str, netlist_b: str) -> dict[str, Any]:
    """Compare two netlists for the same connectivity, ignoring node names."""
    same, detail = topology_equivalent(netlist_a, netlist_b)
    return {
        "equivalent": bool(same),
        "signature_a": topology_signature(netlist_a),
        "signature_b": topology_signature(netlist_b),
        "detail": detail,
    }


def circuit_summarize_measure_log(log_text: str, stepped: bool = False) -> dict[str, Any]:
    """Read .measure results from LTspice log text; ``stepped`` for .step runs."""
    if stepped:
        return summarize_stepped_measure_log(log_text)
    return summarize_measure_log(log_text)


def circuit_patentability_search_plan(
    title: str,
    features: list[str],
    effects: list[str] | None = None,
    domains: list[str] | None = None,
    include_japanese: bool = True,
) -> dict[str, Any]:
    """Plan a prior-art search (queries and classes) for a circuit idea. It does not search."""
    return patentability_search_plan(
        title, features, effects=effects, domains=domains, include_japanese=include_japanese
    )


def circuit_symbolic_analysis(
    netlist: str,
    input_node: str = "1",
    output_node: str = "2",
    analysis_type: str = "transfer",
) -> str:
    """Closed-form transfer function, impedance or admittance with Lcapy (optional dependency)."""
    from .symbolic import symbolic_analysis

    return symbolic_analysis(netlist, input_node, output_node, analysis_type)


def circuit_simulator_principles(topic: str = "overview") -> str:
    """Guide to SPICE simulator internals: flow, mna, dc, transient, ac, stamps, nonlinear."""
    return simulator_principles(topic)


def circuit_sim_theory() -> str:
    """Formulation reference for SPICE-class simulators (MNA, integration, Newton)."""
    return simulator_theory()


def circuit_mna_micro_demo(case: str = "all") -> dict[str, Any]:
    """Run tiny MNA demos (DC divider, RC backward Euler, diode Newton) and return the matrices."""
    return mna_micro_demo(case)


def _docs_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "docs"


def circuit_lab_guide(topic: str = "") -> str:
    """Return a lab guide as Markdown. Topics: conversion_gates, ltspice_format, pyltspice_api, schemdraw."""
    key = str(topic or "").strip().lower()
    if key not in _GUIDES:
        return "Topics: " + ", ".join(sorted(_GUIDES))
    path = _docs_dir() / _GUIDES[key]
    if not path.is_file():
        return f"Guide {key!r} is not installed; it ships in lab/docs of the source tree."
    return path.read_text(encoding="utf-8")


# --- case tools ---------------------------------------------------------------

def case_tools_listed() -> bool:
    """True unless LTSPICE_LAB_MCP_CASE_TOOLS is 0/false/no/off."""
    value = os.environ.get(LEGACY_ENV, "1").strip().lower()
    return value not in ("0", "false", "no", "off")


def _is_case_tool(name: str) -> bool:
    return name.startswith("circuit_run_") and name.endswith("_drill")


def _case_id(name: str) -> str:
    return name[len("circuit_run_"):]


def _case_registry() -> dict[str, Callable[..., Any]]:
    return {_case_id(n): f for n, f in _library_tools().items() if _is_case_tool(n)}


def circuit_case_list() -> dict[str, Any]:
    """List the drill cases that circuit_case_check can run."""
    cases = []
    for case_id, fn in sorted(_case_registry().items()):
        doc = inspect.getdoc(fn) or ""
        cases.append({
            "case_id": case_id,
            "tool": fn.__name__,
            "signature": str(inspect.signature(fn)),
            "summary": doc.splitlines()[0] if doc else "",
        })
    return {"case_tools_listed": case_tools_listed(), "total_cases": len(cases), "cases": cases}


def circuit_case_check(case_id: str, inputs: dict[str, Any] | None = None) -> Any:
    """Run a drill by case_id (or its full tool name) with keyword ``inputs``."""
    target = str(case_id or "").strip()
    if target.startswith("circuit_run_"):
        target = _case_id(target)
    fn = _case_registry().get(target)
    if fn is None:
        return {"ok": False, "error": "unknown_case_id", "case_id": case_id,
                "hint": "Call circuit_case_list() for the valid case_id values."}
    result = fn(**dict(inputs or {}))
    if isinstance(result, str):
        try:
            return json.loads(result)
        except json.JSONDecodeError:
            return result
    return result


# --- registry -----------------------------------------------------------------

def _library_tools() -> dict[str, Callable[..., Any]]:
    tools: dict[str, Callable[..., Any]] = {}
    for module in _LIBRARY_MODULES:
        for name, value in vars(module).items():
            if (
                name.startswith("circuit_")
                and name not in _NOT_TOOLS
                and inspect.isfunction(value)
                and value.__module__ == module.__name__
            ):
                tools[name] = value
    return tools


def _local_tools() -> dict[str, Callable[..., Any]]:
    here = globals()
    return {
        name: value
        for name, value in here.items()
        if name.startswith("circuit_") and inspect.isfunction(value) and value.__module__ == __name__
    }


def tool_functions(include_case_tools: bool | None = None) -> dict[str, Callable[..., Any]]:
    """All tool functions by name. Drill tools are left out when case tools are hidden."""
    if include_case_tools is None:
        include_case_tools = case_tools_listed()
    tools = _library_tools()
    tools.update(_local_tools())
    if not include_case_tools:
        tools = {n: f for n, f in tools.items() if not _is_case_tool(n)}
    return dict(sorted(tools.items()))
