"""Exact stopped source debit and private FIFO routes; early rows are not re-overlaid."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract, extract_gc_deferred_clear_branch, extract_gc_instance_class_deferred, extract_gc_list_tuple_clear_metadata as metadata

PROOF = Path(extract.__file__).parent


def test_stopped_overlay_source():
    assert extract.translate_disposal() == (PROOF / 'collector_disposal_source.py').read_text()
    assert extract_gc_deferred_clear_branch.translate() == (PROOF / 'gc_deferred_clear_branch_source.py').read_text()
    assert extract_gc_instance_class_deferred.translate() == (PROOF / 'gc_instance_class_deferred_source.py').read_text()


def test_actual_metadata_source():
    assert metadata.translate()==(PROOF/'gc_list_tuple_clear_metadata_source.py').read_text()


def test_metadata_source_rejects_header_write(tmp_path):
    for name in ('freestanding_gc_sweep_slots.py','py_abi_constants.py'):
        source=(metadata.ROOT/name).read_text()
        if name=='freestanding_gc_sweep_slots.py':
            old='if tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE:\n        store_i64(obj, 16, 0)'
            assert source.count(old)==1
            source=source.replace(old,old.replace('16, 0','0, 0'))
        (tmp_path/name).write_text(source)
    with pytest.raises(ValueError,match='metadata branch'):
        metadata.translate(tmp_path)



def test_independent_stopped_overlay_steps(tmp_path):
    certificate = tmp_path / 'stopped-overlay-steps.cert'
    for cmd in ([sys.executable, '-m', 'pcc.proof', 'export', str(certificate),
                 str(PROOF / 'gc_stopped_overlay_exact_frames.py')],
                [sys.executable, '-m', 'pcc.proof.recheck', str(certificate)]):
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=2400)
        assert result.returncode == 0, (result.stdout, result.stderr)
