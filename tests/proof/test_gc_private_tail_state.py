"""The survivor-array credit budget and actual row-debit/callback observations."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_private_tail_cost

PROOF = Path(extract_private_tail_cost.__file__).parent


def test_actual_survivor_release_source():
    assert extract_private_tail_cost.translate() == (PROOF/'private_tail_cost_source.py').read_text()


def test_independent_pending_survivor_state(tmp_path):
    cert = tmp_path / 'pending-survivor-state.cert'
    for command in ([sys.executable, '-m', 'pcc.proof', 'export', str(cert), str(PROOF/'gc_private_tail_initial_budget.py'),str(PROOF/'gc_private_tail_state.py')],
                    [sys.executable, '-m', 'pcc.proof.recheck', str(cert)]):
        result = subprocess.run(command, capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
