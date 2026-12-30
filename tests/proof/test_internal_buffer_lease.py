from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_internal_buffer_lease as source


def test_source_current():
    assert source.translate() == Path("pcc/proof/internal_buffer_lease_source.py").read_text()


@pytest.mark.parametrize("file,old,new",[
    ("py_capi_buffer_runtime.py","meta = PyMem_Malloc(48)","meta = PyMem_Malloc(40)"),
    ("py_capi_buffer_runtime.py","if ptr_eq(meta, internal):","if True:"),
    ("py_capi_buffer_runtime.py","if ptr_eq(load_ptr(meta, 24), owner):","if True:"),
    ("py_capi_buffer_runtime.py","py_gc_track(base)\n    _adopt_internal_view_lease(base, buffer)","_adopt_internal_view_lease(base, buffer)\n    py_gc_track(base)"),
    ("py_capi_buffer_runtime.py",'atomic_store_i64(meta, 40, 0, "release")',"pass"),
    ("freestanding_gc_cycle_collector.py",'if atomic_load_i64(meta, 40, "acquire") == 0:',"if False:"),
    ("freestanding_gc_cycle_collector.py","_retain_external_buffer_views() == 0","_retain_exported_views(unreachable, count) >= 0"),
    ("freestanding_gc_cycle_collector.py","if pcc_memoryview_gc_has_exports(view) != 0:\n                    return 0","if False:\n                    return 0"),
    ("freestanding_gc_cycle_collector.py","index = _pending_managed_buffer(unreachable, count, index + 1)","index = _pending_managed_buffer(unreachable, count, 0)"),
    ("freestanding_gc_cycle_collector.py","_retain_external_buffer_views()\n            attempts = attempts + 1","attempts = attempts + 1"),
])
def test_reject_changed_source(tmp_path,file,old,new):
    for p in source.ROOT.glob("*.py"):shutil.copyfile(p,tmp_path/p.name)
    p=tmp_path/file
    s=p.read_text();assert old in s
    p.write_text(s.replace(old,new,1))
    with pytest.raises(ValueError):source.translate(tmp_path)


def test_independent(tmp_path):
    c=tmp_path/"internal.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(c),
                    "pcc/proof/internal_buffer_lease.py"],check=True)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(c)],check=True)
