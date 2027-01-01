"""The combined callback release yields concrete counts and a Sound heap."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract, extract_callback_hold_ownership, extract_callback_append_release

PROOF = Path(extract.__file__).parent


def test_current_callback_post_release_source():
    assert extract.translate_disposal() == (PROOF / "collector_disposal_source.py").read_text()
    assert extract_callback_hold_ownership.translate() == (PROOF / "callback_hold_ownership_source.py").read_text()
    assert extract_callback_append_release.translate() == (PROOF / "callback_append_release_source.py").read_text()


def test_independent_actual_callback_post_release(tmp_path):
    certificate = tmp_path / "actual-callback-post-release.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_actual_callback_post_release.py"), str(PROOF / "gc_disposal_pre_release.py"), str(PROOF / "gc_disposal_pre_release_model.py"),str(PROOF / "gc_disposal_prefix_agreement.py"),str(PROOF / "gc_release_registry_storage_frame.py"),str(PROOF / "gc_callback_actual_append_release_run.py"),str(PROOF / "gc_disposal_prefix_object_live.py"),str(PROOF / "gc_rechecked_ready_prefix.py"),str(PROOF / "gc_callback_append_certified_decisions.py"),str(PROOF / "gc_combined_release_observation.py"),str(PROOF / "gc_actual_callback_count_entry.py"),str(PROOF / "gc_disposal_cell_registry_frame.py"),str(PROOF / "gc_disposal_prefix_registry_absence.py")],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
