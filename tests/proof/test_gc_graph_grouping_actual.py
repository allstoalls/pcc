"""Actual per-owner graph groups conserve source census edge multiplicities."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract, extract_materialized_census

PROOF = Path(extract.__file__).parent


def test_current_graph_grouping_sources():
    assert extract.translate() == (PROOF / "collector_source.py").read_text()
    assert extract_materialized_census.translate() == (PROOF / "materialized_census_source.py").read_text()


def test_independent_gc_graph_grouping_actual(tmp_path):
    certificate = tmp_path / "gc-graph-grouping-actual.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_graph_grouping_actual.py")],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
