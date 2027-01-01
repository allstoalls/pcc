"""The physical census verdict remains valid when graph edges are regrouped."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract, extract_materialized_census

PROOF = Path(extract.__file__).parent


def test_current_mark_graph_transport_sources():
    assert extract.translate() == (PROOF / "collector_source.py").read_text()
    assert extract_materialized_census.translate() == (PROOF / "materialized_census_source.py").read_text()


def test_independent_gc_mark_graph_transport(tmp_path):
    certificate = tmp_path / "gc-mark-graph-transport.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_mark_graph_transport.py")],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
