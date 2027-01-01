"""Source-order contracts for private and fast shared pointer stores."""
import ast
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function

PROOF=Path(extract.__file__).parent
SOURCE=Path(extract.RUNTIME)/"py_obj.py"


def test_private_and_fast_shared_store_order():
    tree=ast.parse(SOURCE.read_text())
    private=ast.unparse(function(tree,"pcc_gc_store_ptr"))
    assert private.index("if ptr_eq(old, value) != 0:") < private.index("py_incref(value)")
    assert private.index("py_incref(value)")<private.index("store_ptr(slot, 0, value)")<private.index("py_decref(old)")
    shared=ast.unparse(function(tree,"pcc_gc_store_field_ptr"))
    assert shared.index("py_incref(value)")<shared.index("pcc_container_lock(owner)")
    assert shared.index("pcc_container_lock(owner)")<shared.index("displaced = load_ptr(slot, 0)")<shared.index("store_ptr(slot, 0, value)")<shared.index("pcc_container_unlock(owner)")<shared.index("py_decref(displaced)")
    assert "atomic_rmw_i64('add', value, PYOBJECTHEADER_REFCOUNT_OFFSET, 1, 'relaxed')" in shared
    assert "atomic_cas_i64(displaced, PYOBJECTHEADER_REFCOUNT_OFFSET, count, count - 1, 'release', 'relaxed')" in shared


def test_independent_mutator_field_moves(tmp_path):
    cert=tmp_path/"mutator-field-moves.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_mutator_field_moves.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
