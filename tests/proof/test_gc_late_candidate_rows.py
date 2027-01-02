"""Actual per-row weak target query/store projection and source rejection."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_late_candidate_rows as extract

PROOF=Path(extract.__file__).parent


def test_late_candidate_rows_source():
    assert extract.translate()==(PROOF/'gc_late_candidate_rows_source.py').read_text()


@pytest.mark.parametrize('old,new',[
    ('target = load_ptr(wr, _WEAKREF_TARGET)\n        if (ptr_is_null(target) == 0 and is_tagged_int(target) == 0\n                and pcc_gc_cycle_is_weak_candidate(target) != 0):\n            store_ptr(wr, _WEAKREF_TARGET, null())\n            pcc_diagnostics_runtime_log_event_code(4, 2, 0, load_i32(target, 8), target)\n            count += 1',
     'target = load_ptr(wr, _WEAKREF_TARGET)\n        if (ptr_is_null(target) == 0 and is_tagged_int(target) == 0\n                and pcc_gc_cycle_is_weak_candidate(wr) != 0):\n            store_ptr(wr, _WEAKREF_TARGET, null())\n            pcc_diagnostics_runtime_log_event_code(4, 2, 0, load_i32(target, 8), target)\n            count += 1'),
    ('store_ptr(wr, _WEAKREF_TARGET, null())\n            pcc_diagnostics_runtime_log_event_code(4, 2, 0, load_i32(target, 8), target)\n            count += 1',
     'store_ptr(wr, _WEAKREF_TARGET, target)\n            pcc_diagnostics_runtime_log_event_code(4, 2, 0, load_i32(target, 8), target)\n            count += 1'),
    ('tail = wr\n        wr = load_ptr(wr, _WEAKREF_NEXT)\n    if ptr_is_null(tail_out) == 0:',
     'tail = wr\n        wr = load_ptr(wr, _WEAKREF_PREV)\n    if ptr_is_null(tail_out) == 0:'),
])
def test_late_candidate_rows_reject_changed_source(tmp_path,old,new):
    for name in ('freestanding_gc_cycle_collector.py','py_weakref.py'):
        source=(extract.ROOT/name).read_text()
        if name=='py_weakref.py':
            assert source.count(old)==1
            source=source.replace(old,new)
        (tmp_path/name).write_text(source)
    with pytest.raises(ValueError,match='unsupported late weak source'):
        extract.translate(tmp_path)


def test_independent_late_candidate_rows(tmp_path):
    cert=tmp_path/'late-candidate-rows.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(cert),str(PROOF/'gc_late_candidate_rows.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(cert)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=3600)
        assert result.returncode==0,(result.stdout,result.stderr)
