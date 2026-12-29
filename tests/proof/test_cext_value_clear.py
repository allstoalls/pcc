"""Exact source bindings, independent proof checks and negative controls."""
from pathlib import Path
import subprocess
import sys

import pytest
from pcc.proof import extract_cext_value_edges as value
from pcc.proof import extract_cext_clear_scope as clear

PROOF = Path(value.__file__).parent

@pytest.mark.parametrize("projection,name",[(value,"cext_value_edges"),(clear,"cext_clear_scope")])
def test_current_projection(projection,name):
    assert projection.translate()==(PROOF/(name+"_source.py")).read_text()

@pytest.mark.parametrize("name",["cext_value_edges","cext_clear_scope"])
def test_independent_certificate(tmp_path,name):
    cert=tmp_path/(name+".cert")
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/(name+".py"))],
                 ["-m","pcc.proof.recheck",str(cert)]):
        r=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=120)
        assert r.returncode==0,(r.stdout,r.stderr)

@pytest.mark.parametrize("old,new",[
    ("pcc_capi_clear_cext_object(load_ptr(record, _CALLBACK_OBJECT))","pcc_capi_clear_cext_object(obj)"),
    ("pcc_thread_world_reacquire_held(depth)","pcc_thread_world_reacquire_held(0)"),
    ("pcc_gc_backend0_cext_edge_mode(0)","pcc_gc_backend0_cext_edge_mode(1)"),
    ("if _pending_finalizer_index(unreachable, count, 0) < count:","if _pending_finalizer_index(unreachable, count, 0) >= count:"),
    ("py_weakref_clear_gc0_candidates_open()","py_weakref_clear_gc0_candidates()"),
    ("and (load_i32(node, 16) & _COLLECTOR_HELD) != 0):","and (load_i32(node, 16) & _COLLECTOR_HELD) == 0):"),
])
def test_changed_clear_scope_rejected(tmp_path,old,new):
    file="freestanding_gc_backend0_collector.py"
    for p in clear.ROOT.glob("*.py"):
        if p.name!=file:
            (tmp_path/p.name).symlink_to(p)
    s=(clear.ROOT/file).read_text()
    assert old in s
    (tmp_path/file).write_text(s.replace(old,new,1))
    with pytest.raises(ValueError,match="unsupported extension clear scope"):
        clear.translate(tmp_path)

def test_value_must_not_dispatch_writable_slot(tmp_path):
    source=value.SOURCE.read_text()
    old="call_void_ptr2(load_ptr(arg, 0), obj, load_ptr(arg, 8))"
    assert old in source
    path=tmp_path/value.SOURCE.name
    path.write_text(source.replace(old,"call_void_ptr_i64_ptr(load_ptr(arg, 0), obj, 1, load_ptr(arg, 8))",1))
    with pytest.raises(ValueError,match="unsupported C-extension edge bridge"):
        value.translate(path)
