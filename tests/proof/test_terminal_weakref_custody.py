"""Reject loss of the terminal queue transfer or common graph admission."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_terminal_weakref_custody as source
from pcc.proof import extract_lock_handoff
from pcc.proof.session import CheckError, Session

PROOF = Path(source.__file__).parent

def test_source_current():
    assert (PROOF/'terminal_weakref_custody_source.py').read_text()==source.translate()

@pytest.mark.parametrize('filename,old,new',[
    ('py_weakref.py','callback = pcc_gc_take_slot(ptr_add(wr, _WEAKREF_CALLBACK))',
     'callback = load_ptr(wr, _WEAKREF_CALLBACK)'),
    ('py_weakref.py','_detach_terminal_callbacks(pending)\n    pcc_py_gc_minor_graph_unlock()',
     'pcc_py_gc_minor_graph_unlock()\n    _detach_terminal_callbacks(pending)'),
    ('py_weakref.py','_PENDING_WEAK_CALLBACK: int = 24','_PENDING_WEAK_CALLBACK: int = 16'),
    ('py_weakref.py','py_decref(callback)\n        py_decref(load_ptr(entry, _PENDING_WEAK_ROOT))',
     'py_decref(load_ptr(entry, _PENDING_WEAK_ROOT))'),
    ('freestanding_gc_cycle_incremental.py','    pcc_py_gc_minor_graph_lock()\n    outcome: i64 = 0',
     '    outcome: i64 = 0'),
    ('freestanding_runtime_high_substrate.py','pcc_thread_graph_lock_acquire_for(global_addr("g_pcc_py_gc_minor_graph_lock"), 0)',
     'pcc_thread_graph_lock_acquire_for(global_addr("different_lock"), 0)'),
])
def test_mutated_runtime_rejected(tmp_path,filename,old,new):
    for file in {*source.PINS,*extract_lock_handoff.FILES}:
        shutil.copy2(source.ROOT/file,tmp_path/file)
    target=tmp_path/filename
    code=target.read_text()
    assert old in code
    target.write_text(code.replace(old,new,1))
    with pytest.raises(ValueError):
        source.translate(tmp_path)

def test_terminal_transfer_is_not_copy():
    with pytest.raises(CheckError):
        Session().check_source('false_terminal_copy','''
from pcc.proof.terminal_weakref_custody_source import Prepared, detach, field
from pcc.proof.prelude import Eq, Refl
def false_copy() -> Eq[field(detach(Prepared())),1]:
    return Refl()
''')

def test_independent(tmp_path):
    cert=tmp_path/'weak-custody.cert'
    for args in (['-m','pcc.proof','export',str(cert),str(PROOF/'terminal_weakref_custody.py'),
        str(PROOF/'weak_metadata_reads.py')],['-m','pcc.proof.recheck',str(cert)]):
        result=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=240)
        assert result.returncode==0,(result.stdout,result.stderr)
