"""Actual dictionary metadata stores and source-bound finite typed loop."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_dict_clear_metadata as extract
from pcc.proof import extract_dict_slots

PROOF=Path(extract.__file__).parent


def test_actual_dict_metadata_source():
    assert extract.translate()==(PROOF/'gc_dict_clear_metadata_source.py').read_text()
    assert extract_dict_slots.translate()==(PROOF/'dict_slots_source.py').read_text()


@pytest.mark.parametrize('old,new',[
    ('store_i64(entries, index * 24, 0)','store_i64(entries, index * 8, 0)'),
    ('store_i64(indices, index * 8, -1)','store_i64(indices, index * 8, 0)'),
    ('_DICT_NO_TABLES = 1','_DICT_NO_TABLES = 2'),
    ('\n        store_i64(obj, 48, 0)','\n        store_i64(obj, 40, 0)'),
])
def test_reject_metadata_source_change(tmp_path,old,new):
    for name in ('freestanding_gc_sweep_slots.py','py_abi_constants.py'):
        p=Path(extract.ROOT)/name
        source=p.read_text()
        if name=='freestanding_gc_sweep_slots.py':
            assert source.count(old)==1
            source=source.replace(old,new)
        (tmp_path/name).write_text(source)
    with pytest.raises(ValueError,match='dictionary metadata branch|no-tables sentinel'):
        extract.translate(tmp_path)


def test_independent_dict_clear_metadata_reads(tmp_path):
    certificate=tmp_path/'dict-metadata-reads.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),str(PROOF/'gc_dict_clear_metadata_reads.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=2400)
        assert result.returncode==0,(result.stdout,result.stderr)
