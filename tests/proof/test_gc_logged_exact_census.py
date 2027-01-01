"""Actual logged/handover view uses current identity and exact stopped marks."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract_logged_materialization as extract

PROOF = Path(extract.__file__).parent


def test_logged_materialization_source_current():
    assert extract.translate() == (PROOF / "logged_materialization_source.py").read_text()


def test_independent_logged_exact_census(tmp_path):
    cert = tmp_path / "logged-census.cert"
    for command in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "gc_logged_exact_census.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=3600)
        assert result.returncode == 0, (result.stdout, result.stderr)
