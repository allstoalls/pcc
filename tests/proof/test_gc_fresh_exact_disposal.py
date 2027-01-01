"""The same source census verdict determines the source candidate row."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract, extract_materialized_census

PROOF = Path(extract.__file__).parent


def test_current_fresh_exact_disposal_source():
    assert extract.translate() == (PROOF / "collector_source.py").read_text()
    assert extract.translate_disposal() == (PROOF / "collector_disposal_source.py").read_text()
    assert extract_materialized_census.translate() == (
        PROOF / "materialized_census_source.py"
    ).read_text()


def test_independent_fresh_exact_physical_candidate(tmp_path):
    cert = tmp_path / "fresh-exact-candidate.cert"
    for command in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "gc_exact_physical_candidate.py"), str(PROOF / "gc_exact_observed_candidate.py"), str(PROOF / "gc_exact_observed_disposal_verdict.py"), str(PROOF / "gc_quiet_actual_selection_hold.py"), str(PROOF / "gc_quiet_from_exact_census.py"),str(PROOF / "gc_marker_selection_physical_frame.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=3600)
        assert result.returncode == 0, (result.stdout, result.stderr)
