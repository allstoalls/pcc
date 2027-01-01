"""Check physical deferred FIFO words and frame across record release."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract_deferred_drop_scope

PROOF = Path(extract_deferred_drop_scope.__file__).parent


def test_independent_deferred_queue_rows(tmp_path):
    cert = tmp_path / "deferred-queue-rows.cert"
    for args in (["-m", "pcc.proof", "export", str(cert), str(PROOF / "gc_deferred_queue_physical_rows.py"),str(PROOF / "gc_deferred_owner_heap_overlay.py"),str(PROOF / "gc_deferred_queue_debit.py")],
                 ["-m", "pcc.proof.recheck", str(cert)]):
        result = subprocess.run([sys.executable, *args], capture_output=True, text=True, timeout=1500)
        assert result.returncode == 0, (result.stdout, result.stderr)
