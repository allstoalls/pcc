"""The actual callback suffix returns its original counted hold once."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract, extract_callback_hold_ownership

PROOF = Path(extract.__file__).parent


def test_current_callback_release_sources():
    assert extract.translate_disposal() == (PROOF / "collector_disposal_source.py").read_text()
    assert extract_callback_hold_ownership.translate() == (PROOF / "callback_hold_ownership_source.py").read_text()


def test_independent_gc_callback_release_and_reclassification(tmp_path):
    certificate = tmp_path / "callback-release-and-reclassification.cert"
    modules = [str(PROOF / name) for name in (
        "gc_actual_callback_release_counts.py", "gc_callback_hold_reclassify.py",
    )]
    for command in (["-m", "pcc.proof", "export", str(certificate), *modules],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
