"""Exact counted-owner custody and the physical deferred row's release."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import deferred_drop_scope_source, extract_deferred_drop_scope

PROOF = Path(deferred_drop_scope_source.__file__).parent


def test_actual_last_owner_custody_source_gate():
    assert (PROOF / 'deferred_drop_scope_source.py').read_text() == extract_deferred_drop_scope.translate()
    assert deferred_drop_scope_source.may_defer(True, True, 1)
    assert not deferred_drop_scope_source.may_defer(True, False, 1)
    assert not deferred_drop_scope_source.may_defer(False, True, 1)
    assert not deferred_drop_scope_source.may_defer(True, True, 2)


def test_independent_deferred_transfer(tmp_path):
    cert = tmp_path / 'deferred-transfer.cert'
    for args in (["-m", "pcc.proof", "export", str(cert), str(PROOF / 'gc_deferred_owner_transfer_exact.py'), str(PROOF / 'gc_deferred_queue_read_release.py')],
                 ["-m", "pcc.proof.recheck", str(cert)]):
        result = subprocess.run([sys.executable, *args], capture_output=True, text=True, timeout=1500)
        assert result.returncode == 0, (result.stdout, result.stderr)
