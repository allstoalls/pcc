"""Exact source annotation for conditional absent terminal scan work."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_terminal_scan_work as extract

PROOF=Path(extract.__file__).parent


def test_terminal_scan_work_source():
    assert extract.translate()==(PROOF/'gc_terminal_scan_work_source.py').read_text()


def test_terminal_scan_work_rejects_removed_main_walk(tmp_path):
    text=(extract.ROOT/'py_weakref.py').read_text()
    old='_gc0_hold_target_callbacks(global_load_ptr("py_weakref_head"), target, pending_cell)\n        _gc0_clear_target(global_load_ptr("py_weakref_head"), target)'
    assert text.count(old)==1
    (tmp_path/'py_weakref.py').write_text(text.replace(old,'_gc0_clear_target(global_load_ptr("py_weakref_head"), target)'))
    with pytest.raises(ValueError,match='unsupported late weak source'):
        extract.translate(tmp_path)


def test_independent_terminal_scan_work(tmp_path):
    cert=tmp_path/'terminal-scan-work.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(cert),str(PROOF/'gc_terminal_scan_work.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(cert)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=3600)
        assert result.returncode==0,(result.stdout,result.stderr)
