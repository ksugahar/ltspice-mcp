from copy import deepcopy

from ltspice_lab.replay.rotation_source_gate import EXPECTED, review_rotation_source


def _positive(capability_id: str) -> dict:
    generation = "rotation-source-test"
    row = {"generation": generation, "result_generation": generation, "source_sha256": EXPECTED[capability_id], "result_sha256": "a" * 64}
    if capability_id.endswith("v63"):
        row.update(analysis="ac", complex_response=True, frequency_hz=[1.0, 2.0, 3.0])
    elif capability_id.endswith("v64"):
        row.update(startup_excluded=True, times_s=[0.1, 0.2, 0.3], measurement_window_s=[0.1, 0.3])
    else:
        row.update(step_labels=["R=1", "R=2"], waveform_ids=["w1", "w2"], raw_owner="ltspice/raw:v65")
    return row


def test_three_source_artifacts_accept_positive_and_reject_two_frozen_failures() -> None:
    for capability_id in EXPECTED:
        positive = _positive(capability_id)
        assert review_rotation_source(capability_id, positive)["status"] == "ok"
        stale = deepcopy(positive); stale["source_sha256"] = "0" * 64
        assert review_rotation_source(capability_id, stale)["status"] == "needs_attention"
        broken = deepcopy(positive); broken["result_generation"] = "stale"
        assert review_rotation_source(capability_id, broken)["status"] == "needs_attention"


def test_json_entry_rejects_malformed_json_and_calls_gate() -> None:
    import json

    from ltspice_lab.replay.rotation_source_gate import rotation_source_gate_json

    assert rotation_source_gate_json("ltspice.source.ac_raw_identity.v63", "{")["status"] == "invalid_input"
    capability_id = "ltspice.source.ac_raw_identity.v63"
    assert rotation_source_gate_json(capability_id, json.dumps(_positive(capability_id)))["status"] == "ok"
