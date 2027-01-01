"""A real counted root publication cannot spend a reserved private credit."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_root_publication_word as extract

PROOF = Path(extract.__file__).parent


def test_source_of_root_publication():
    assert extract.translate() == (PROOF / 'root_publication_word_source.py').read_text()


def test_independent_private_credit_root_ledger(tmp_path):
    cert = tmp_path / 'private-credit-root-ledger.cert'
    for command in (
        [sys.executable, '-m', 'pcc.proof', 'export', str(cert), str(PROOF/'gc_private_credit_root_ledger.py')],
        [sys.executable, '-m', 'pcc.proof.recheck', str(cert)],
    ):
        result = subprocess.run(command, capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
