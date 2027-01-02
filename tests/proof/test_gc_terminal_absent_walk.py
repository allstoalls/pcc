"""Exact terminal absent scans and rejecting source changes."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_terminal_absent_walk as extract

PROOF=Path(extract.__file__).parent


def test_terminal_absent_walk_source():
    assert extract.translate()==(PROOF/'gc_terminal_absent_walk_source.py').read_text()


@pytest.mark.parametrize('old,new',[
    ('def _gc0_hold_target_callbacks(wr, target, pending_cell) -> None:\n    while ptr_is_null(wr) == 0:\n        if ptr_eq(load_ptr(wr, _WEAKREF_TARGET), target) != 0 and _callback_can_run(wr) != 0:',
     'def _gc0_hold_target_callbacks(wr, target, pending_cell) -> None:\n    while ptr_is_null(wr) == 0:\n        if ptr_eq(load_ptr(wr, _WEAKREF_TARGET), target) == 0 and _callback_can_run(wr) != 0:'),
    ('_gc0_hold_target_callbacks(global_load_ptr("py_weakref_head"), target, pending_cell)\n        _gc0_clear_target(global_load_ptr("py_weakref_head"), target)',
     '_gc0_clear_target(global_load_ptr("py_weakref_head"), target)\n        _gc0_hold_target_callbacks(global_load_ptr("py_weakref_head"), target, pending_cell)'),
])
def test_terminal_absent_walk_rejects_source_change(tmp_path,old,new):
    source=(extract.ROOT/'py_weakref.py').read_text()
    assert source.count(old)==1
    (tmp_path/'py_weakref.py').write_text(source.replace(old,new))
    with pytest.raises(ValueError,match='unsupported late weak source'):
        extract.translate(tmp_path)


def test_independent_terminal_absent_walk(tmp_path):
    cert=tmp_path/'terminal-absent-walk.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(cert),str(PROOF/'gc_terminal_absent_walk.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(cert)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=3600)
        assert result.returncode==0,(result.stdout,result.stderr)
