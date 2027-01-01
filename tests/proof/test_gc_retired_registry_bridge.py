"""Physical retirement and final managed-pointer lookup agree."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract, extract_managed_pointer_rehash, extract_managed_pointer_remove

PROOF = Path(extract.__file__).parent


def test_current_retirement_and_registry_sources():
    assert extract.translate_disposal() == (PROOF / "collector_disposal_source.py").read_text()
    assert extract_managed_pointer_rehash.translate() == (PROOF / "managed_pointer_rehash_source.py").read_text()
    assert extract_managed_pointer_remove.translate() == (PROOF / "managed_pointer_remove_source.py").read_text()


def test_independent_retired_registry_bridge(tmp_path):
    certificate = tmp_path / "retired-registry.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_retired_registry_bridge.py")],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
