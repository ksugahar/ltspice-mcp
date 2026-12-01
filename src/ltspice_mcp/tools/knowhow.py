"""knowhow tool: offline circuit know-how ops from the know-how package.

One tool with an ``op`` argument: ``op="list"`` names every op with its
signature and summary, and any other op calls that function with ``args``.
Published ops work on the text they are given and start no simulator. A
checkout with a private ``internal/`` folder adds its ops, marked
``source: "internal"`` (the package's ``internal`` module).
"""

from __future__ import annotations

import asyncio
import inspect
import json
from typing import Any

from mcp import types
from pydantic import Field

from ltspice_mcp.errors import KnowhowOpError
from ltspice_mcp.state import SessionState
from ltspice_mcp.tools._base import format_response, registry
from ltspice_mcp.tools._schema import ToolInput

LIST_OP = "list"


class KnowhowInput(ToolInput):
    op: str = Field(
        default=LIST_OP,
        description="The op to run; 'list' (the default) names every op with its arguments.",
    )
    args: dict[str, Any] = Field(
        default_factory=dict,
        description="Keyword arguments of the op, as op='list' shows them.",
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
            "description": "The op's answer: JSON when it returns JSON text, else as returned.",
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
                "On op='list': the private folder read, and why it gave no ops when it gave none."
            ),
            "properties": {
                "folder": {"type": ["string", "null"]},
                "ops": {"type": "integer"},
                "error": {"type": "string"},
            },
        },
    },
}


def _ops() -> dict[str, tuple[str, Any]]:
    from ltspice_knowhow.ops import all_ops

    return all_ops()


def _listing() -> dict[str, Any]:
    from ltspice_knowhow.internal import internal_ops

    rows = []
    for name, (source, fn) in _ops().items():
        doc = inspect.getdoc(fn) or ""
        rows.append({
            "op": name,
            "source": source,
            "signature": str(inspect.signature(fn)),
            "summary": doc.splitlines()[0] if doc else "",
        })
    private = internal_ops()
    internal: dict[str, Any] = {
        "folder": private.folder,
        "ops": sum(1 for row in rows if row["source"] == "internal"),
    }
    if private.error:
        internal["error"] = private.error
    return {"op": LIST_OP, "ops": rows, "internal": internal}


def _as_json_value(value: Any) -> Any:
    if isinstance(value, str):
        text = value.strip()
        if text[:1] in "{[":
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return value
    if isinstance(value, tuple):
        return list(value)
    return value


def run_op(op: str, args: dict[str, Any]) -> dict[str, Any]:
    """Run one op synchronously and return the reply payload."""
    name = op.strip().removeprefix("circuit_")
    if name == LIST_OP:
        return _listing()
    entry = _ops().get(name)
    if entry is None:
        raise KnowhowOpError(f"knowhow has no op {op!r}; op='list' names every op.")
    source, fn = entry
    try:
        inspect.signature(fn).bind(**args)
    except TypeError as exc:
        raise KnowhowOpError(
            f"op {name!r} takes {inspect.signature(fn)}: {exc}"
        ) from exc
    return {"op": name, "source": source, "result": _as_json_value(fn(**args))}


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
        "start no simulator; run_experiments runs circuits."
    ),
    input_model=KnowhowInput,
    annotations=types.ToolAnnotations(
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
    output_schema=KNOWHOW_OUTPUT_SCHEMA,
)
async def handle_knowhow(args: KnowhowInput, state: SessionState) -> types.CallToolResult:
    del state  # no session state: every op works on its arguments
    payload = await asyncio.to_thread(run_op, args.op, dict(args.args))
    return format_response(payload)
