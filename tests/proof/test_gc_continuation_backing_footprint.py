"""The continuation owns the fresh raw chunk and slot buffer."""
import ast
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_core_slot_slices
from pcc.proof.extract_primary_side_index import function

PROOF=Path(extract.__file__).parent


def test_actual_continuation_backing_source():
    assert extract_core_slot_slices.translate()==(PROOF/"core_slot_slices_source.py").read_text()
    tree=ast.parse((Path(extract.RUNTIME)/"py_coroutine.py").read_text())
    create=ast.unparse(function(tree,"_py_continuation_new_with_abi"))
    assert create.index("chunk = calloc(1, 32)")<create.index("chunk_slots = calloc(n_slots, 8)")<create.index("store_ptr(chunk, 16, chunk_slots)")<create.index("store_ptr(cont, 24, chunk)")<create.index("py_gc_track(cont)")
    dispose=ast.unparse(function(tree,"py_dealloc_continuation"))
    assert dispose.index("slots = load_ptr(chunk, 16)")<dispose.index("free(slots)")<dispose.index("free(chunk)")<dispose.index("store_ptr(o, 24, null())")<dispose.index("pcc_gc_free_object_memory(o)")
    visitor=ast.unparse(function(ast.parse((Path(extract.RUNTIME)/"freestanding_gc_object_slots.py").read_text()),"pcc_gc_visit_object_slots_slice"))
    assert "slot_base = load_ptr(chunk, 16)" in visitor and "slot_offset = cursor * 8" in visitor


def test_independent_continuation_backing_footprint(tmp_path):
    cert=tmp_path/"continuation-backing-footprint.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_continuation_backing_footprint.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1200)
        assert result.returncode==0,(result.stdout,result.stderr)
