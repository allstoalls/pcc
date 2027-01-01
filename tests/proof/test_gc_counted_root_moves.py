"""Root and StorePlan source-order contracts, including deferred debit."""
import ast
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function

PROOF=Path(extract.__file__).parent
SOURCE=Path(extract.RUNTIME)/"py_obj.py"


def test_counted_retain_and_transfer_source():
    tree=ast.parse(SOURCE.read_text())
    body=lambda name:ast.unparse(function(tree,name))
    for name in ("_pcc_gc_store_root_slow","pcc_gc_store_root_known"):
        src=body(name)
        retain="py_incref(value)" if name=="_pcc_gc_store_root_slow" else "pcc_gc_retain_known(value)"
        release="py_decref(old)" if name=="_pcc_gc_store_root_slow" else "pcc_gc_release_known(old)"
        assert src.index("if ptr_eq(old, value) != 0:")<src.index(retain)<src.index("store_ptr(slot, 0, value)")<src.index(release)
    for name,release in (("pcc_gc_store_root_take","py_decref(old)"),("pcc_gc_store_root_take_known","pcc_gc_release_known(old)")):
        src=body(name)
        assert src.index("old = load_ptr(slot, 0)")<src.index("store_ptr(slot, 0, value)")<src.index(release)
        assert "py_incref(value)" not in src and "pcc_gc_retain_known(value)" not in src
    fast=body("_pcc_gc_store_root_counted")
    assert fast.index("atomic_rmw_i64('add', value")<fast.index("store_ptr(slot, 0, value)")<fast.index("atomic_cas_i64(fast_old")
    commit=body("_pcc_gc_store_plan_commit_locked")
    assert commit.index("_py_incref_prepare(value, plan)")<commit.index("store_ptr(slot, 0, load_ptr(plan, 0))")<commit.index("_py_decref_prepare(old, ptr_add(plan, 56))")
    debit=body("_py_decref_prepare")
    assert debit.index("_defer_collector_last_owner(o)")<debit.index("pcc_refcount_decref(o)")
    finish=body("_pcc_gc_store_plan_finish")
    assert finish.index("if state & 1 == 0 or state & 4 != 0:")<finish.index("store_i32(plan, _STORE_PLAN_STATE, state | 4)")<finish.index("_py_decref_finish(ptr_add(plan, 56))")
    slow=body("_pcc_gc_store_root_slow")
    assert slow.index("pcc_py_gc_minor_graph_lock()")<slow.index("pcc_gc_store_root_plan_commit_locked")<slow.index("pcc_py_gc_minor_graph_unlock()")<slow.index("pcc_gc_store_root_plan_finish(plan)")


def test_independent_counted_root_moves(tmp_path):
    cert=tmp_path/"counted-root-moves.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_counted_root_moves.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
