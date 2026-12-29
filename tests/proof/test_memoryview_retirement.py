from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_memoryview_retirement as source


def test_source_current():
    assert source.translate() == Path("pcc/proof/memoryview_retirement_source.py").read_text()


@pytest.mark.parametrize("filename,old,new",[
    ("py_memoryview_runtime.py","py_gc_track(view)","pass"),
    ("py_memoryview_runtime.py","pcc_gc_store_field_ptr(view, slot, null())","pcc_gc_store_ptr(view, slot, null())"),
    ("py_memoryview_runtime.py","store_i64(storage, PYBYTEARRAYOBJECT_EXPORTS_OFFSET, exports - 1)","pass"),
    ("freestanding_gc_backend0_collector.py","count = _filter_exported_views(unreachable, count)","pass"),
    ("freestanding_gc_backend0_collector.py","_prepare_memoryview_exports(unreachable, count)","pass"),
    ("freestanding_gc_backend0_collector.py","count = _filter_exported_views(unreachable, count)\n    raw_seen: i64 = pcc_gc_backend0_cext_edge_mode(0)", "raw_seen: i64 = pcc_gc_backend0_cext_edge_mode(0)\n    count = _filter_exported_views(unreachable, count)"),
    ("freestanding_gc_backend0_collector.py","pcc_gc_backend0_mark_reachable(obj)\n                    result = -1","result = -1"),
    ("freestanding_gc_backend0_incremental.py",'or tag == abi_constant("object.type.memoryview")',''),
    ("py_capi_buffer_runtime.py","return pcc_memoryview_over_strided_items(","return py_memoryview_over_items("),
])
def test_source_mutation(tmp_path,filename,old,new):
    for path in source.ROOT.glob("*.py"):
        shutil.copyfile(path,tmp_path/path.name)
    p=tmp_path/filename
    text=p.read_text()
    assert old in text
    p.write_text(text.replace(old,new,1))
    with pytest.raises(ValueError):
        source.translate(tmp_path)


def test_independent(tmp_path):
    cert=tmp_path/"memoryview.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(cert),
                    "pcc/proof/memoryview_retirement.py"],check=True)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(cert)],check=True)
