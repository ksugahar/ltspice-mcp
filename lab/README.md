# ltspice-lab

LTspice/SPICE know-how kept beside the upstream `ltspice_mcp` server in
this fork. The upstream server at the repository root is unchanged; everything
added by the fork lives under `lab/`, so rebasing on upstream stays cheap.

| Part | Path | What it is |
|---|---|---|
| Python library | `src/ltspice_lab/` | ASC / CIR / Schemdraw conversion, node-rename-invariant topology identity, `.measure` log summaries, circuit-quality gates, design seeds |
| Python tests | `tests/` | 532 offline tests with small author-made fixtures |
| MATLAB client | `matlab/+ltspice/` | Native MATLAB RAW/log readers, netlist and ASC editors, LTspice runners, transient-state handoff |
| MATLAB tests | `matlab/tests/` | RAW data-safety and transient-state contract tests |
| Validation | `matlab/validation/` | Interval-handoff error growth study and its recorded result |
| Documents | `docs/` | Usage, conversion-gate methodology, PyLTSpice API reference, MATLAB parity inventory |

`ltspice_lab` is standalone. It does not import Radia, radia-mcp or the
upstream `ltspice_mcp` package, and the upstream package does not import it.
`tests/test_compatibility_imports.py` checks the first half of that rule.

## Use

`ltspice-lab` is not published on PyPI (the `ltspice-mcp` name belongs to the
upstream author). Install from a checkout:

```bash
cd lab
python -m pip install -e ".[test]"
python -m pytest -q
ltspice-lab --check --strict circuit.asc
```

MATLAB:

```matlab
addpath("lab/matlab")
r = ltspice.run("circuit.cir");
runtests("lab/matlab/tests")
```

LTspice itself is not redistributed. Install it separately; the runners find
`LTspice.exe` in the usual install locations or take an explicit path.

## Licence

The files under `lab/` are MIT (`LICENSE-MIT`, Copyright 2026 Kengo Sugahara).
The repository as a whole, including the upstream `ltspice_mcp` package, is
GPL-3.0 (`../LICENSE`).

## Origin

The code came from Radia at commit
`150c3decbe8425f401e2ee2e900ee8648df7dd01`. `PROVENANCE.md` lists what moved,
what was renamed and what stayed behind; `PROVENANCE.tsv` maps every moved
file to its source path.
