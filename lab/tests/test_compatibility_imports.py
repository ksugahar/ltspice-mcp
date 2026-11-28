"""ltspice_lab must stay standalone: no Radia, radia-mcp or upstream ltspice_mcp imports."""
import os
from pathlib import Path
import subprocess
import sys


def test_ltspice_lab_import_is_standalone():
    source = Path(__file__).resolve().parents[1] / "src"
    code = (
        "import sys; from ltspice_lab import topology_signature; "
        r"assert topology_signature('R1 a 0 1k\n.end\n'); "
        "bad = [m for m in sys.modules if m.split('.')[0] in "
        "{'radia', 'radia_simulink', 'radia_mcp', 'ltspice_mcp'}]; "
        "assert not bad, bad"
    )
    env = dict(os.environ, PYTHONPATH=str(source))
    subprocess.run([sys.executable, "-c", code], env=env, check=True, capture_output=True, text=True)
