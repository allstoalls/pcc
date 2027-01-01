"""The deferred drain's actual word sequence and its finite observed history."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_deferred_drop_scope

PROOF = Path(extract_deferred_drop_scope.__file__).parent


def test_actual_deferred_drain_source():
    assert extract_deferred_drop_scope.translate() == (PROOF/'deferred_drop_scope_source.py').read_text()


def test_independent_fifo_history(tmp_path):
    cert = tmp_path / 'deferred-fifo-history.cert'
    for command in ([sys.executable, '-m', 'pcc.proof', 'export', str(cert), str(PROOF/'gc_deferred_fifo_run.py')],
                    [sys.executable, '-m', 'pcc.proof.recheck', str(cert)]):
        result = subprocess.run(command, capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
