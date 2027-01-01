"""The actual one-allocation bound method publishes counted ownership."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract_kept_method

PROOF = Path(extract_kept_method.__file__).parent


def test_current_method_publication_source():
    assert extract_kept_method.translate() == (PROOF / "kept_method_source.py").read_text()


def test_independent_gc_bound_method_publication(tmp_path):
    certificate = tmp_path / "gc-bound-method-publication.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_bound_method_publication.py")],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
