"""Actual instance class owner is the typed deallocator's role-2 debit."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_instance_class_deferred as extract
from pcc.proof import extract_core_slot_slices

PROOF=Path(extract.__file__).parent


def test_instance_class_debit_source():
    assert extract.translate()==(PROOF/'gc_instance_class_deferred_source.py').read_text()
    assert extract_core_slot_slices.translate(Path(extract.ROOT)/'freestanding_gc_object_slots.py')==(PROOF/'core_slot_slices_source.py').read_text()


def test_source_rejects_uncleared_class_word(tmp_path):
    for path in Path(extract.ROOT).glob('*.py'):
        target=tmp_path/path.name
        if path.name!='py_class_create.py':
            target.symlink_to(path.resolve())
            continue
        source=path.read_text()
        old='        store_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET, null())'
        assert source.count(old)==1
        target.write_text(source.replace(old,'        store_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET, owner_class)'))
    with pytest.raises(ValueError,match='py_instance_dealloc'):
        extract.translate(tmp_path)


def test_independent_instance_class_debit_route(tmp_path):
    certificate=tmp_path/'instance-class-debit.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),str(PROOF/'gc_instance_class_deferred_route.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=2400)
        assert result.returncode==0,(result.stdout,result.stderr)
