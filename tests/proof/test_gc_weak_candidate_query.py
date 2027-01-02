"""Actual weak-candidate query owner, active state and flag source gate."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_weak_candidate_query as extract

PROOF=Path(extract.__file__).parent


def test_weak_candidate_source():
    assert extract.translate()==(PROOF/'gc_weak_candidate_query_source.py').read_text()


@pytest.mark.parametrize('old,new',[
    ('if ptr_is_null(node) != 0 or ptr_eq(load_ptr(node, 0), obj) == 0:', 'if ptr_is_null(node) != 0:'),
    ('return 1 if (load_i32(node, 16) & _COLLECTOR_WEAK_CANDIDATE) != 0 else 0','return 1'),
])
def test_weak_candidate_rejects_changed_source(tmp_path,old,new):
    for name in ('freestanding_gc_cycle_collector.py','py_weakref.py'):
        source=(extract.ROOT/name).read_text()
        if name=='freestanding_gc_cycle_collector.py':
            assert source.count(old)==1
            source=source.replace(old,new)
        (tmp_path/name).write_text(source)
    with pytest.raises(ValueError,match='unsupported late weak source'):
        extract.translate(tmp_path)


def test_independent_weak_candidate_query(tmp_path):
    certificate=tmp_path/'weak-candidate-query.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),str(PROOF/'gc_weak_candidate_query.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=2400)
        assert result.returncode==0,(result.stdout,result.stderr)
