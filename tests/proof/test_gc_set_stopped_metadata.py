"""Actual set capacity source, post-null roster and physical stopped cut."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_set_channel_metadata as extract
from pcc.proof import extract_core_slot_slices

PROOF=Path(extract.__file__).parent


def test_actual_set_metadata_and_visitor_source():
    assert extract.translate()==(PROOF/'gc_set_channel_metadata_source.py').read_text()
    assert extract_core_slot_slices.translate()==(PROOF/'core_slot_slices_source.py').read_text()


def test_reject_set_capacity_source_change(tmp_path):
    for name in ('freestanding_gc_sweep_slots.py','py_abi_constants.py'):
        source=(Path(extract.ROOT)/name).read_text()
        if name=='freestanding_gc_sweep_slots.py':
            old='if ptr_is_null(entries) == 0:\n            capacity = load_i64(obj, 24)'
            assert source.count(old)==1
            source=source.replace(old,old.replace('24','16'))
        (tmp_path/name).write_text(source)
    with pytest.raises(ValueError,match='set/channel metadata branch'):
        extract.translate(tmp_path)


def test_reject_changed_set_dummy_visitor(tmp_path):
    path=Path(extract_core_slot_slices.SOURCE)
    source=path.read_text()
    old='key, global_load_ptr("py_set_dummy")'
    assert source.count(old)==1
    changed=tmp_path/path.name
    changed.write_text(source.replace(old,'key, global_load_ptr("py_None")'))
    with pytest.raises(ValueError,match='unsupported core slot slice source'):
        extract_core_slot_slices.translate(changed)


def test_independent_actual_set_stopped_cut(tmp_path):
    certificate=tmp_path/'set-stopped-metadata-cut.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),str(PROOF/'gc_set_stopped_metadata_cut.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=2400)
        assert result.returncode==0,(result.stdout,result.stderr)
