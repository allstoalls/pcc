"""Physical reachable-storage postcondition and current collector projection."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract

PROOF = Path(extract.__file__).parent


def test_current_physical_reachability_sources():
    assert extract.translate() == (PROOF / "collector_source.py").read_text()
    assert extract.translate_disposal() == (PROOF / "collector_disposal_source.py").read_text()


def test_independent_physical_reachability(tmp_path):
    certificate = tmp_path / "physical-reachability.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_physical_reachability.py")],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
