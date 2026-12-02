"""knowhow tool: offline circuit know-how ops from the know-how package.

One tool with an ``op`` argument: ``op="list"`` names every op with its
signature and summary, and any other op calls that function with ``args``.
Published ops work on the text they are given and start no simulator. A
checkout with a private ``internal/`` folder adds its ops, marked
``source: "internal"`` (the package's ``internal`` module); those may run
LTspice.

The server holds every op to its own rules on arguments (``_PATH_ARGS``,
``_PATH_LIST_ARGS``, ``_WITHHELD_ARGS``, ``_EXECUTABLE_SUFFIX``): a path is resolved through the
session's sandbox like any other tool's, and an argument that would write a
file or choose an executable is not served.
"""

from __future__ import annotations

import asyncio
import inspect
import json
from pathlib import Path
from typing import Any

from mcp import types
from pydantic import Field

from ltspice_mcp.errors import KnowhowOpError
from ltspice_mcp.state import SessionState
from ltspice_mcp.tools._base import format_response, registry
from ltspice_mcp.tools._schema import ToolInput

LIST_OP = "list"

#: Arguments naming one file or folder the op reads: resolved like every
#: other tool's ``path`` (``state.resolve_path``), so ``allowed_paths`` holds.
_PATH_ARGS = frozenset({"raw_file", "raw_dir", "cir_file", "image_path", "root"})
#: Arguments naming a list of folders the op reads.
_PATH_LIST_ARGS = frozenset({"asy_search_dirs"})
#: Arguments the tool does not serve, with the reason a refusal gives. Each op
#: returns its whole report in the reply, so nothing is lost without them.
_WITHHELD_ARGS = {
    "save_dir": "knowhow writes no files; the report is in the reply",
}
#: Any argument ending in ``_exe`` names an executable to run; the tool runs
#: only what the op finds itself.
_EXECUTABLE_SUFFIX = "_exe"
#: Library functions the tool does not serve at all.
_WITHHELD_OPS = {
    "schemdraw_to_netlist": "it executes the Schemdraw script as Python",
}


class KnowhowInput(ToolInput):
    op: str = Field(
        default=LIST_OP,
        description="The op to run; 'list' (the default) names every op with its arguments.",
    )
    args: dict[str, Any] = Field(
        default_factory=dict,
        description="Keyword arguments of the op, as op='list' shows them; paths obey allowed_paths.",
    )


KNOWHOW_OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "op": {"type": "string", "description": "The op that ran."},
        "source": {
            "type": "string",
            "enum": ["published", "internal"],
            "description": "internal: an op from this machine's private internal folder.",
        },
        "result": {
            "description": (
                "The op's answer. Text holding a JSON object or array is sent decoded; "
                "any other value as the op returned it."
            ),
        },
        "ops": {
            "type": "array",
            "description": "On op='list': every op.",
            "x-cut": "items",
            "items": {
                "type": "object",
                "properties": {
                    "op": {"type": "string"},
                    "source": {"type": "string", "enum": ["published", "internal"]},
                    "signature": {"type": "string"},
                    "summary": {"type": "string"},
                },
                "required": ["op", "source", "signature"],
            },
        },
        "internal": {
            "type": "object",
            "description": (
                "On op='list': whether a private folder is configured, how many ops it "
                "gave, and why it gave none when it gave none."
            ),
            "properties": {
                "configured": {"type": "boolean"},
                "ops": {"type": "integer"},
                "error": {"type": "string"},
            },
        },
    },
}


def _ops() -> dict[str, tuple[str, Any]]:
    from ltspice_knowhow.ops import all_ops

    return {name: entry for name, entry in all_ops().items() if name not in _WITHHELD_OPS}


def _withheld(arg: str) -> str | None:
    """Why the tool does not serve ``arg``, or None when it does."""
    if arg in _WITHHELD_ARGS:
        return _WITHHELD_ARGS[arg]
    if arg.endswith(_EXECUTABLE_SUFFIX):
        return "knowhow runs only the executable the op finds itself"
    return None


def _served_signature(fn: Any) -> inspect.Signature:
    """The op's signature without the arguments the tool does not serve."""
    signature = inspect.signature(fn)
    kept = [p for p in signature.parameters.values() if _withheld(p.name) is None]
    return signature.replace(parameters=kept)


def _listing() -> dict[str, Any]:
    from ltspice_knowhow.internal import internal_ops

    rows = []
    for name, (source, fn) in _ops().items():
        doc = inspect.getdoc(fn) or ""
        rows.append(
            {
                "op": name,
                "source": source,
                "signature": str(_served_signature(fn)),
                "summary": doc.splitlines()[0] if doc else "",
            }
        )
    private = internal_ops()
    internal: dict[str, Any] = {
        "configured": private.folder is not None,
        "ops": sum(1 for row in rows if row["source"] == "internal"),
    }
    if private.error:
        internal["error"] = private.error
    return {"op": LIST_OP, "ops": rows, "internal": internal}


def _as_json_value(value: Any) -> Any:
    if isinstance(value, str) and value.lstrip().startswith(("{", "[")):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    if isinstance(value, tuple):
        return list(value)
    return value


def _resolve(state: SessionState | None, value: str) -> Path:
    if state is None:
        raise KnowhowOpError("a path argument needs a server session to resolve it")
    return state.resolve_path(value)


def _checked_args(name: str, args: dict[str, Any], state: SessionState | None) -> dict[str, Any]:
    """``args`` with each path resolved through the session's sandbox.

    Raises ``KnowhowOpError`` for a withheld argument; a path outside
    ``allowed_paths`` raises the sandbox's own error.
    """
    checked = dict(args)
    for key, value in args.items():
        reason = _withheld(key)
        if reason is not None:
            raise KnowhowOpError(f"op {name!r} is not served with {key!r}: {reason}.")
        if key in _PATH_ARGS and isinstance(value, str) and value.strip():
            checked[key] = str(_resolve(state, value))
        elif key in _PATH_LIST_ARGS and isinstance(value, list):
            checked[key] = [
                str(_resolve(state, item)) if isinstance(item, str) and item.strip() else item
                for item in value
            ]
    return checked


def run_op(op: str, args: dict[str, Any], state: SessionState | None = None) -> dict[str, Any]:
    """Run one op synchronously and return the reply payload."""
    name = op.strip().removeprefix("circuit_")
    if name == LIST_OP:
        if args:
            raise KnowhowOpError(f"op 'list' takes no args; got {sorted(args)}.")
        return _listing()
    if name in _WITHHELD_OPS:
        raise KnowhowOpError(f"op {name!r} is not served: {_WITHHELD_OPS[name]}.")
    entry = _ops().get(name)
    if entry is None:
        raise KnowhowOpError(f"knowhow has no op {op!r}; op='list' names every op.")
    source, fn = entry
    checked = _checked_args(name, args, state)
    served = _served_signature(fn)
    try:
        served.bind(**checked)
    except TypeError as exc:
        raise KnowhowOpError(f"op {name!r} takes {served}: {exc}") from exc
    return {"op": name, "source": source, "result": _as_json_value(fn(**checked))}


@registry.tool(
    name="knowhow",
    title="Circuit Know-How",
    description=(
        "Offline circuit know-how, called by op with keyword args: ASC/CIR/Schemdraw "
        "conversion, lint and info, node-name-invariant topology comparison, .measure "
        "log summaries, operation reading of a netlist (blocks, probe coverage, "
        "waveform-shape checks, review and EDA handoff packets), solver-neutral "
        "review gates and drills, design seeds and forge drills, prior-art search "
        "plans, Lcapy symbolic analysis, and SPICE simulator theory with MNA demos. "
        "op='list' (the default) names every op with its signature. Published ops "
        "start no simulator and write no files; ops from this machine's private "
        "internal folder (source: internal) may run LTspice. Path args obey "
        "allowed_paths."
    ),
    input_model=KnowhowInput,
    annotations=types.ToolAnnotations(
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=False,
        open_world_hint=False,
    ),
    output_schema=KNOWHOW_OUTPUT_SCHEMA,
)
async def handle_knowhow(args: KnowhowInput, state: SessionState) -> types.CallToolResult:
    payload = await asyncio.to_thread(run_op, args.op, dict(args.args), state)
    return format_response(payload)
