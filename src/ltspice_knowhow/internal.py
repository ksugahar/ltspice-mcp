"""Optional private tools kept outside the published repository.

A checkout may hold a folder ``internal/`` at its root (git ignores it) with a
``circuit`` package whose ``circuit.tools`` module defines ``circuit_*``
functions. Those functions become extra ``knowhow`` ops on this machine
only. ``LTSPICE_KNOWHOW_INTERNAL_DIR`` points at another folder instead, and an
empty value turns the lookup off. Nothing here is required: without the folder
the ops are the published ones.
"""
from __future__ import annotations

import importlib
import inspect
import os
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

ENV = "LTSPICE_KNOWHOW_INTERNAL_DIR"


@dataclass(frozen=True)
class InternalOps:
    """What the internal folder offered: its ops, or why there are none."""

    folder: str | None
    ops: dict[str, Callable[..., Any]] = field(default_factory=dict)
    error: str | None = None


_lock = threading.Lock()
_cache: dict[str | None, InternalOps] = {}


def internal_dir() -> Path | None:
    """The folder to read private tools from, or None when there is none."""
    configured = os.environ.get(ENV)
    if configured is not None:
        return Path(configured) if configured.strip() else None
    candidate = Path(__file__).resolve().parents[2] / "internal"
    return candidate if candidate.is_dir() else None


def _load(folder: Path) -> InternalOps:
    if not (folder / "circuit" / "tools.py").is_file():
        return InternalOps(str(folder), error="no circuit/tools.py in the internal folder")
    text = str(folder)
    if text not in sys.path:
        sys.path.insert(0, text)
    try:
        tools = importlib.import_module("circuit.tools")
        shared = importlib.import_module("circuit._shared")
        ensure = getattr(shared, "_ensure_parser_on_path", None)
        if callable(ensure):
            ensure()
    except Exception as exc:  # a broken private folder must not stop the server
        return InternalOps(text, error=f"{type(exc).__name__}: {exc}")
    ops = {
        name: value
        for name, value in sorted(vars(tools).items())
        if name.startswith("circuit_") and inspect.isfunction(value)
    }
    return InternalOps(text, ops)


def internal_ops() -> InternalOps:
    """The internal folder's ``circuit_*`` functions, loaded once per folder."""
    folder = internal_dir()
    key = str(folder) if folder is not None else None
    with _lock:
        if key not in _cache:
            _cache[key] = InternalOps(None) if folder is None else _load(folder)
        return _cache[key]
