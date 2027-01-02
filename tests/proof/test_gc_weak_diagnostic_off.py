"""Exact disabled diagnostic source and rejecting early-return change."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_weak_diagnostic_off as extract

PROOF=Path(extract.__file__).parent


def test_weak_diagnostic_off_source():
    assert extract.translate()==(PROOF/'gc_weak_diagnostic_off_source.py').read_text()


def test_weak_diagnostic_off_rejects_changed_guard(tmp_path):
    for name in ('py_runtime_log.py','py_weakref.py','freestanding_gc_cycle_collector.py'):
        text=(extract.ROOT/name).read_text()
        if name=='py_runtime_log.py':
            old='global_addr("pcc_diagnostics_runtime_log_fast_state"), 0, "relaxed"\n    ) == 0:\n        return\n    pcc_diagnostics_runtime_log_event_code_enabled(category, event, value0, value1, pointer)'
            assert text.count(old)==1
            text=text.replace(old,old.replace(') == 0:',') != 0:'))
        (tmp_path/name).write_text(text)
    with pytest.raises(ValueError,match='changed diagnostic disabled source'):
        extract.translate(tmp_path)


def test_independent_weak_diagnostic_off(tmp_path):
    cert=tmp_path/'weak-diagnostic-off.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(cert),str(PROOF/'gc_weak_diagnostic_off.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(cert)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=3600)
        assert result.returncode==0,(result.stdout,result.stderr)
