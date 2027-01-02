"""Actual selected channel metadata source and typed loop frames."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_set_channel_metadata as extract

PROOF=Path(extract.__file__).parent


def test_actual_set_channel_metadata_source():
    assert extract.translate()==(PROOF/'gc_set_channel_metadata_source.py').read_text()


@pytest.mark.parametrize('old,new',[
    ('store_ptr(entries, index * 16 + 8, null())','store_ptr(entries, index * 16, null())'),
    ('store_i64(entries, index * 16, 0)','store_i64(entries, index * 24, 0)'),
    ('            store_i64(obj, 40, 0)','            store_i64(obj, 24, 0)'),
    ('            store_i64(obj, 32, 1)','            store_i64(obj, 32, 0)'),
])
def test_reject_set_channel_metadata_source_change(tmp_path,old,new):
    for name in ('freestanding_gc_sweep_slots.py','py_abi_constants.py'):
        source=(Path(extract.ROOT)/name).read_text()
        if name=='freestanding_gc_sweep_slots.py':
            assert source.count(old)==1
            source=source.replace(old,new)
        (tmp_path/name).write_text(source)
    with pytest.raises(ValueError,match='set/channel metadata branch'):
        extract.translate(tmp_path)


def test_independent_channel_metadata_reads(tmp_path):
    certificate=tmp_path/'channel-metadata-reads.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),str(PROOF/'gc_channel_metadata_reads.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=2400)
        assert result.returncode==0,(result.stdout,result.stderr)
