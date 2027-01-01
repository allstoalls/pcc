"""Both prepared field-store commit paths and the terminal queue scope."""
import ast
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_deferred_drop_scope
from pcc.proof.extract_primary_side_index import function
from tests.proof.test_gc_counted_root_moves import test_counted_retain_and_transfer_source

PROOF=Path(extract.__file__).parent


def test_prepared_commit_source():
    test_counted_retain_and_transfer_source()
    assert extract_deferred_drop_scope.translate()==(PROOF/"deferred_drop_scope_source.py").read_text()
    tree=ast.parse((Path(extract.RUNTIME)/"py_obj.py").read_text())
    src=ast.unparse(function(tree,"pcc_gc_store_field_ptr"))
    src=src[src.index("plan = stack_alloc(128)"):]
    assert src.index("pcc_container_lock(owner)")<src.index("pcc_gc_store_ptr_plan_commit_locked(plan, owner, slot, value)")<src.index("pcc_container_unlock(owner)")
    assert src.index("pcc_py_gc_minor_graph_lock_for(3)")<src.rindex("pcc_gc_store_ptr_plan_commit_locked(plan, owner, slot, value)")<src.index("pcc_py_gc_minor_graph_unlock()")<src.index("pcc_gc_store_ptr_plan_finish(plan)")


def test_independent_field_store_plan_moves(tmp_path):
    cert=tmp_path/"field-store-plan-moves.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_field_store_plan_moves.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=600)
        assert result.returncode==0,(result.stdout,result.stderr)
