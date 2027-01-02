"""Selected actual node-owner survivor store and finite Named array words."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_survivor_array_store as extract

PROOF=Path(extract.__file__).parent


def test_survivor_store_source():
    assert extract.translate()==(PROOF/'gc_survivor_array_store_source.py').read_text()


@pytest.mark.parametrize('old,new',[
    ('store_ptr(survivors, survivor_count * 8, load_ptr(node, 0))','store_ptr(survivors, survivor_count * 8, node)'),
    ('_mark_cext_survivor(cext_pending, count + 1, survivor_count)\n            survivor_count = survivor_count + 1',
     '_mark_cext_survivor(cext_pending, count + 1, survivor_count)\n            survivor_count = survivor_count + 2'),
])
def test_survivor_store_rejects_changed_source(tmp_path,old,new):
    source=(extract.ROOT/'freestanding_gc_cycle_collector.py').read_text()
    assert source.count(old)==1
    (tmp_path/'freestanding_gc_cycle_collector.py').write_text(source.replace(old,new))
    with pytest.raises(ValueError,match='changed collector|changed survivor'):
        extract.translate(tmp_path)


def test_independent_survivor_store_history(tmp_path):
    certificate=tmp_path/'survivor-store-history.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),str(PROOF/'gc_survivor_array_store_history.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=3600)
        assert result.returncode==0,(result.stdout,result.stderr)
