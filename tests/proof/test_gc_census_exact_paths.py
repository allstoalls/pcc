"""Check source-bound census verdict, exact selection and retained paths."""
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract, extract_materialized_census

PROOF = Path(extract.__file__).parent


def test_current_census_and_disposal_sources():
    assert extract.translate() == (PROOF / "collector_source.py").read_text()
    assert extract.translate_disposal() == (PROOF / "collector_disposal_source.py").read_text()
    assert extract_materialized_census.translate() == (
        PROOF / "materialized_census_source.py"
    ).read_text()


@pytest.mark.parametrize("module", [
    "gc_census_disposal_verdict",
    "gc_actual_selected_exact",
    "gc_reachable_paths_preserved",
])
def test_independent_census_exact_paths(module, tmp_path):
    cert = tmp_path / (module + ".cert")
    for command in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / (module + ".py"))],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run(
            [sys.executable, *command], capture_output=True, text=True, timeout=3600
        )
        assert result.returncode == 0, (result.stdout, result.stderr)
