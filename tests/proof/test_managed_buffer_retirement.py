from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_managed_buffer_retirement as source


def test_source_current():
    assert source.translate() == Path("pcc/proof/managed_buffer_retirement_source.py").read_text()


@pytest.mark.parametrize("filename,old,new",[
    ("py_abi_constants.py","PY_TYPE_MANAGED_BUFFER = 36","PY_TYPE_MANAGED_BUFFER = 37"),
    ("py_capi_buffer_runtime.py",'PyBuffer_Release = extern("PyBuffer_Release", (c_ptr,), c_void)','PyBuffer_Release = extern("PyBuffer_Release", (c_ptr,), c_int64)'),
    ("py_capi_buffer_runtime.py","store_ptr(base, 16, load_ptr(buffer, 8))","store_ptr(base, 16, obj)"),
    ("py_capi_buffer_runtime.py","store_ptr(base, 16, null())","pass"),
    ("py_capi_buffer_runtime.py","PyBuffer_Release(buffer)\n        PyMem_Free(buffer)","PyMem_Free(buffer)"),
    ("freestanding_gc_cycle_collector.py","store_ptr(view, 32, null())\n                store_ptr(view, 16, null())","store_ptr(view, 16, null())"),
    ("freestanding_gc_cycle_collector.py","store_ptr(view, 16, null())\n                py_decref(base)","store_ptr(view, 16, null())"),
    ("freestanding_gc_cycle_collector.py","depth: i64 = pcc_thread_world_release_held()\n            pcc_capi_managed_buffer_drop_record(buffer)","pcc_capi_managed_buffer_drop_record(buffer)\n            depth: i64 = pcc_thread_world_release_held()"),
    ("freestanding_gc_cycle_collector.py","elif _managed_buffer_views_admitted(unreachable, count, base) != 0:","else:"),
    ("freestanding_gc_cycle_collector.py","_recheck_batch_mode(unreachable, count, 0)\n            collection_stw_start = _settle_late_finalizers(records","collection_stw_start = _settle_late_finalizers(records"),
    ("freestanding_gc_cycle_collector.py",'if load_i32(obj, 8) == abi_constant("object.type.managed_buffer"):\n                managed_buffers = 1','if False:\n                managed_buffers = 1'),
    ("freestanding_gc_object_slots.py",'or tag == abi_constant("object.type.managed_buffer")',''),
    ("py_capi_buffer_runtime.py","if ptr_is_null(load_ptr(obj, PYMEMORYVIEWOBJECT_START_OFFSET)):\n        _value_error","if False:\n        _value_error"),
])
def test_resource_source_mutation(tmp_path,filename,old,new):
    for path in source.ROOT.glob("*.py"):
        shutil.copyfile(path,tmp_path/path.name)
    p=tmp_path/filename
    text=p.read_text()
    assert old in text
    p.write_text(text.replace(old,new,1))
    with pytest.raises(ValueError):
        source.translate(tmp_path)


def test_independent(tmp_path):
    cert=tmp_path/"managed.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(cert),
                    "pcc/proof/managed_buffer_retirement.py"],check=True)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(cert)],check=True)
