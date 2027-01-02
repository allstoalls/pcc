"""Exact stopped source debit and private FIFO routes; early rows are not re-overlaid."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract, extract_gc_deferred_clear_branch, extract_gc_instance_class_deferred

PROOF = Path(extract.__file__).parent


def test_stopped_overlay_source():
    assert extract.translate_disposal() == (PROOF / 'collector_disposal_source.py').read_text()
    assert extract_gc_deferred_clear_branch.translate() == (PROOF / 'gc_deferred_clear_branch_source.py').read_text()
    assert extract_gc_instance_class_deferred.translate() == (PROOF / 'gc_instance_class_deferred_source.py').read_text()


def test_source_rejects_non_owned_clear(tmp_path):
    for path in extract_gc_deferred_clear_branch.ROOT.glob('*.py'):
        target = tmp_path / path.name
        if path.name != 'freestanding_gc_sweep_slots.py':
            target.symlink_to(path.resolve())
            continue
        source = path.read_text()
        # Preserve the comment in the source and change just the admission.
        old = "if role != 1:  # only owned references are cleared/decref'd"
        assert source.count(old) == 1
        target.write_text(source.replace(old, old.replace('!= 1', '!= 2')))
    with pytest.raises(ValueError, match='pcc_gc_cycle_clear_slot'):
        extract_gc_deferred_clear_branch.translate(tmp_path)


def test_independent_stopped_overlay_words(tmp_path):
    certificate = tmp_path / 'stopped-overlay.cert'
    for cmd in ([sys.executable, '-m', 'pcc.proof', 'export', str(certificate),
                 str(PROOF / 'gc_stopped_overlay_header_words.py'),
                 str(PROOF / 'gc_stopped_queue_late_append.py')],
                [sys.executable, '-m', 'pcc.proof.recheck', str(certificate)]):
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=2400)
        assert result.returncode == 0, (result.stdout, result.stderr)
