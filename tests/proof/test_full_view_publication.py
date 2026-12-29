"""Actual full-view side-word publication, lifetime and memory-order controls."""
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from pcc.proof import extract_full_view_publication as projection

PROOF=Path(projection.__file__).parent


def test_actual_full_view_source():
    assert (PROOF/"full_view_publication_source.py").read_text()==projection.translate()


@pytest.mark.parametrize("file,old,new",[
    ("freestanding_gc_index_table.py",'atomic_store_i64(side, 0, ptr_diff(node, null()), "release")',
     'store_ptr(side, 0, node)'),
    ("freestanding_gc_index_table.py",'atomic_store_i64(side, 0, 0, "release")',
     'store_ptr(side, 0, null())'),
    ("freestanding_gc_backend0_incremental.py",'atomic_load_i64(side, 0, "acquire")',
     'load_i64(side, 0)'),
    ("freestanding_gc_backend0_incremental.py",'atomic_load_i64(node, _NODE_OBJECT, "acquire")',
     'load_i64(node, _NODE_OBJECT)'),
    ("freestanding_gc_tracking.py",'atomic_store_i64(node, _NODE_OBJECT, 0, "release")',
     'store_ptr(node, _NODE_OBJECT, null())'),
    ("freestanding_gc_backend0_incremental.py",'atomic_load_i32(node, _NODE_BITS, "acquire")',
     'load_i32(node, _NODE_BITS)'),
    ("freestanding_gc_backend0_incremental.py",'atomic_load_i32(obj, 12, "acquire")\n                    if (flags & _TRACKED)',
     'load_i32(obj, 12)\n                    if (flags & _TRACKED)'),
    ("freestanding_gc_backend0_incremental.py",'store_i64(node, _NODE_GC_REFS, atomic_load_i64(obj, 0, "acquire"))',
     'store_i64(node, _NODE_GC_REFS, load_i64(obj, 0))'),
])
def test_wrong_publication_refused(tmp_path,file,old,new):
    for name in projection.FILES:
        shutil.copy2(projection.ROOT/name,tmp_path/name)
    p=tmp_path/file
    text=p.read_text()
    assert old in text
    p.write_text(text.replace(old,new,1))
    with pytest.raises(ValueError):
        projection.translate(tmp_path)


def test_independent_publication_certificate(tmp_path):
    cert=tmp_path/"full-view-publication.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(PROOF/"full_view_publication.py")],
                 ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*args],cwd=PROOF.parents[1],capture_output=True,text=True,timeout=300)
        assert result.returncode==0,(result.stdout,result.stderr)


def test_actual_aarch64_side_word_acquire_release(tmp_path):
    from pcc.frontends.python.pipeline import compile_python
    from pcc.backend.self_backend_dispatch import emit_self_asm
    from pcc.tools.ir_to_obj import emit_object
    triple="aarch64-unknown-linux-gnu"
    ir=tmp_path/"side-index.ll"
    compile_python(str(projection.ROOT/"freestanding_gc_index_table.py"),str(ir),
                   emit_llvm_only=True,python_library=True,backend="self",target_triple=triple)
    text=ir.read_text()
    assembly=emit_self_asm(text)
    obj=emit_object(text,target_triple=triple)
    assert obj[:4]==b"\x7fELF" and int.from_bytes(obj[18:20],"little")==183
    for name in ("py_gc_index_find","py_gc_index_insert","py_gc_index_remove"):
        fn=assembly.split("\n"+name+":\n",1)[1].split("\n.globl ",1)[0]
        assert "ldar " in fn
        if name!="py_gc_index_find":
            assert "stlr " in fn
