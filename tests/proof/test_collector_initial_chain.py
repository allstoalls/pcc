"""Source-bound census to marking and selected row to actual flag/hold."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract, extract_materialized_census as census

PROOF = Path(extract.__file__).parent


def test_initial_chain_sources():
    assert (PROOF / "materialized_census_source.py").read_text() == census.translate()
    assert (PROOF / "collector_source.py").read_text() == extract.translate()
    assert (PROOF / "collector_disposal_source.py").read_text() == extract.translate_disposal()


def test_initial_chain_independent_certificate(tmp_path):
    cert = tmp_path / "initial-chain.cert"
    for args in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "collector_census_recompute.py"),
         str(PROOF / "collector_selection_hold.py"), str(PROOF / "collector_whole_hold.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1],
                                capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
