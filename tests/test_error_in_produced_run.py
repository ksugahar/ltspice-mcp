"""A run that wrote results after the simulator called a line of its log an
error says so on the job's receipt, not only on its row.

LTspice goes on after some errors: given a node with no DC path it writes
``ERROR: Node a is floating and connected to current source I1``, solves the
circuit anyway and exits 0 (recorded: ``log/err_floating_node``). The row's
status is ``produced``; the ``error_in_produced_run`` observation names the line
and the runs that wrote it. Built from recordings through the recorded-run
stand-in (``replaying_simulator``).
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest

from ltspice_mcp.state import SessionState
from tests import _ltspice_recorded as rec
from tests.conftest import LIVENESS_S, dispatched, replaying_simulator
from tests.ltspice_recorder import INPUTS

_FLOATING = "ERROR: Node a is floating and connected to current source I1"


def _recorded_run(
    build: str, case: str, raw_case: str, directory: Path
) -> tuple[Path, Path, Path]:
    name = Path(case).name
    deck = directory / f"{name}.cir"
    shutil.copyfile(INPUTS / f"{case}.cir", deck)
    log = directory / f"{name}.log"
    shutil.copyfile(rec.recorded(build, f"{case}.log"), log)
    raw = directory / f"{name}.raw"
    shutil.copyfile(rec.recorded(build, f"{raw_case}.raw"), raw)
    return deck, raw, log


async def _run(
    state: SessionState, deck: Path, request_id: str, part: str, cases: int
) -> dict[str, Any]:
    receipt = await dispatched(
        state,
        "run_experiments",
        request_id=request_id,
        circuits=[{"path": str(deck), "id": deck.stem}],
        variations=[{"kind": "assign", "assign": {part: [f"{n + 1}n" for n in range(cases)]}}],
        execution={"wait_s": LIVENESS_S},
        lint="off",
    )
    assert receipt["status"] == "completed", receipt
    return receipt


def _errors(receipt: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        item for item in receipt.get("observations", []) if item["code"] == "error_in_produced_run"
    ]


@pytest.mark.parametrize("build", rec.BUILDS)
async def test_a_floating_node_in_a_produced_run_is_named_on_the_receipt(
    build: str, state_with_sim: SessionState, work_dir: Path, monkeypatch: pytest.MonkeyPatch
):
    deck, raw, log = _recorded_run(
        build, "log/err_floating_node", "log/err_floating_node", work_dir
    )
    replaying_simulator(monkeypatch, raw, log)
    receipt = await _run(state_with_sim, deck, "floating-receipt", "C1", cases=3)
    rows = receipt["runs"]["items"]
    assert [row["status"] for row in rows] == ["produced"] * 3
    status = await dispatched(state_with_sim, "jobs", action="status", job_id=receipt["job_id"])
    for data in (receipt, status):
        (item,) = _errors(data)
        assert item["kind"] == "relay"
        assert item["evidence"] == {
            "diagnostic": "floating_node",
            "text": _FLOATING,
            "runs": [{"case_id": row["case_id"], "run_index": row["run_index"]} for row in rows],
            "count": 3,
            "severity": "ERROR",
        }
        assert _FLOATING in item["detail"]
        assert item["detail"].startswith("3 runs wrote results")


async def test_a_run_whose_log_holds_no_error_has_no_such_observation(
    state_with_sim: SessionState, work_dir: Path, monkeypatch: pytest.MonkeyPatch
):
    deck, raw, log = _recorded_run(
        "ltspice26", "log/meas_when_threshold_tran", "raw/tran_uncompressed", work_dir
    )
    replaying_simulator(monkeypatch, raw, log)
    receipt = await _run(state_with_sim, deck, "no-error-receipt", "C1", cases=1)
    assert _errors(receipt) == []
