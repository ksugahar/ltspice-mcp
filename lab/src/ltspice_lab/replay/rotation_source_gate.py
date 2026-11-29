"""Pinned LTspice schematic/RAW gates for frozen rounds v63-v65."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence


_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")
EXPECTED = {
    "ltspice.source.ac_raw_identity.v63": "B7DDA8C0BB670387BB067B3A18F4A2C77FEC92DCA047B526B6E26F2383D2DCF0",
    "ltspice.source.transient_window.v64": "7BB7F8E10E10325AF0287FB78E9F4406757EC66387B8D6ABCD5EEE90C3F2F772",
    "ltspice.source.stepped_waveform.v65": "A5F1268565045B7F5C18444BC9B43A8CF57C4FD0171963EE4BD931F4BC9CE2FB",
}


def _increasing(value: object) -> bool:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return False
    try:
        values = [float(item) for item in value]
    except (TypeError, ValueError):
        return False
    return len(values) >= 2 and all(b > a for a, b in zip(values, values[1:]))


def review_rotation_source(capability_id: str, row: Mapping[str, object]) -> dict[str, object]:
    expected = EXPECTED.get(capability_id)
    if expected is None or not isinstance(row, Mapping):
        return {"policy": "ltspice.rotation-source.v1", "status": "invalid_input", "issues": ["capability_or_summary"]}
    generation = str(row.get("generation") or "")
    checks = {
        "source_seed_identity": str(row.get("source_sha256") or "").upper() == expected,
        "result_digest": bool(_SHA256.fullmatch(str(row.get("result_sha256") or ""))),
        "generation_closed": bool(generation) and row.get("result_generation") == generation,
    }
    if capability_id.endswith("v63"):
        checks.update(ac_analysis_bound=row.get("analysis") == "ac", complex_response=row.get("complex_response") is True, frequency_grid_strict=_increasing(row.get("frequency_hz")))
    elif capability_id.endswith("v64"):
        checks.update(startup_excluded=row.get("startup_excluded") is True, accepted_grid_strict=_increasing(row.get("times_s")), measurement_window_bound=bool(row.get("measurement_window_s")))
    else:
        labels = row.get("step_labels")
        waveforms = row.get("waveform_ids")
        checks.update(steps_labeled=isinstance(labels, Sequence) and not isinstance(labels, (str, bytes)) and bool(labels), waveform_binding=isinstance(waveforms, Sequence) and not isinstance(waveforms, (str, bytes)) and len(waveforms) == len(labels or []), raw_owner_bound=str(row.get("raw_owner") or "").startswith("ltspice/raw:"))
    return {"policy": "ltspice.rotation-source.v1", "capability_id": capability_id, "status": "ok" if all(checks.values()) else "needs_attention", "checks": checks, "issues": [name for name, passed in checks.items() if not passed]}


def rotation_source_gate_json(capability_id: str, summary_json: str) -> dict[str, object]:
    """Gate pinned schematic/RAW identities without launching the simulator."""
    try:
        summary = json.loads(summary_json)
    except (TypeError, json.JSONDecodeError) as exc:
        return {"policy": "ltspice.rotation-source.v1", "status": "invalid_input", "error": str(exc)}
    return review_rotation_source(capability_id, summary)
