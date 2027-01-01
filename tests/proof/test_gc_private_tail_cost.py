"""Structural costs of the actual post-world-release FIFO and survivor loops."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract_private_tail_cost
from pcc.proof.private_tail_cost_source import fifo_reads, fifo_releases, fifo_frees, survivor_loads, survivor_releases, private_frees

PROOF = Path(extract_private_tail_cost.__file__).parent


def test_source():
    assert extract_private_tail_cost.translate() == (PROOF / "private_tail_cost_source.py").read_text()


def test_structural_controls():
    assert (fifo_reads(3), fifo_releases(3), fifo_frees(3)) == (7, 3, 3)
    rows = [True, False, True]
    assert (survivor_loads(False, rows), survivor_loads(True, rows), survivor_releases(rows)) == (4, 9, 3)
    assert (private_frees(False), private_frees(True)) == (1, 2)


def test_independent_private_tail_cost(tmp_path):
    cert = tmp_path / "private-tail-cost.cert"
    for args in (["-m", "pcc.proof", "export", str(cert), str(PROOF / "gc_private_tail_cost.py")],
                 ["-m", "pcc.proof.recheck", str(cert)]):
        result = subprocess.run([sys.executable, *args], capture_output=True, text=True, timeout=1500)
        assert result.returncode == 0, (result.stdout, result.stderr)
