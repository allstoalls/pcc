"""The actual rechecked and rearmed memory image supplies the Ready cut."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract, extract_callback_hold_ownership, extract_late_weakref

PROOF = Path(extract.__file__).parent


def test_actual_ready_sources():
    assert extract.translate() == (PROOF/'collector_source.py').read_text()
    assert extract.translate_disposal() == (PROOF/'collector_disposal_source.py').read_text()
    assert extract_callback_hold_ownership.translate() == (PROOF/'callback_hold_ownership_source.py').read_text()
    assert extract_late_weakref.translate() == (PROOF/'late_weakref_source.py').read_text()


def test_independent_actual_ready(tmp_path):
    cert = tmp_path / 'actual-ready.cert'
    for command in ([sys.executable, '-m', 'pcc.proof', 'export', str(cert), str(PROOF/'gc_ready_observed_late_image.py'),str(PROOF/'gc_callback_ready_from_revalidation_split.py')],
                    [sys.executable, '-m', 'pcc.proof.recheck', str(cert)]):
        result = subprocess.run(command, capture_output=True, text=True, timeout=5400)
        assert result.returncode == 0, (result.stdout, result.stderr)
