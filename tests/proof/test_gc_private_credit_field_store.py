"""A real ordinary field replacement spends its own two physical credits."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_field_rebind_words as extract

PROOF = Path(extract.__file__).parent


def test_current_ordinary_field_source():
    assert extract.translate() == (PROOF / 'field_rebind_words_source.py').read_text()


def test_independent_private_credit_field_store(tmp_path):
    cert = tmp_path / 'private-credit-field-store.cert'
    for command in (
        [sys.executable, '-m', 'pcc.proof', 'export', str(cert), str(PROOF/'gc_private_credit_field_store.py')],
        [sys.executable, '-m', 'pcc.proof.recheck', str(cert)],
    ):
        result = subprocess.run(command, capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
