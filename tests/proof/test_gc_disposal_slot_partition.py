"""Source-bound reference partition for physical slot-based discovery."""
import ast
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_cext_slot_visit

PROOF=Path(extract.__file__).parent
RUNTIME=Path(extract.RUNTIME)


def function(tree,name):
    return next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name)


def test_actual_discovery_roles_and_clear_partition():
    assert extract.translate()==(PROOF/"collector_source.py").read_text()
    assert extract.translate_disposal()==(PROOF/"collector_disposal_source.py").read_text()
    assert extract_cext_slot_visit.translate()==(PROOF/"cext_slot_visit_source.py").read_text()
    slots=ast.parse((RUNTIME/"freestanding_gc_object_slots.py").read_text())
    calls=[n for n in ast.walk(slots) if isinstance(n,ast.Call) and
           isinstance(n.func,ast.Name) and n.func.id=="_visit_slot"]
    assert {ast.unparse(n.args[2]) for n in calls}=={"1","2","3","role"}
    direct_calls=[n for n in ast.walk(slots) if isinstance(n,ast.Call) and
                  isinstance(n.func,ast.Name) and n.func.id=="call_void_ptr_i64_ptr"]
    assert {ast.unparse(n.args[2]) for n in direct_calls}=={"1","2","role"}
    roles=function(slots,"pcc_gc_visit_object_slots_slice")
    assignments=[n.value for n in ast.walk(roles) if
        (isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="role" for t in n.targets))
        or (isinstance(n,ast.AnnAssign) and isinstance(n.target,ast.Name) and n.target.id=="role")]
    assert {ast.unparse(n) for n in assignments}=={"1","2","3"}
    cycle=ast.parse((RUNTIME/"freestanding_gc_cycle_slots.py").read_text())
    sweep=ast.parse((RUNTIME/"freestanding_gc_sweep_slots.py").read_text())
    assert "if role == 3:\n        return" in ast.unparse(function(cycle,"pcc_gc_cycle_subtract_slot"))
    assert "if role != 1:\n        return" in ast.unparse(function(sweep,"pcc_gc_cycle_clear_slot"))
    cext=ast.parse((RUNTIME/"py_capi_visit_runtime.py").read_text())
    assert "role: int = 1" in ast.unparse(function(cext,"pcc_capi_visit_slot"))
    assert "role = 2" in ast.unparse(function(cext,"pcc_capi_visit_slot"))
    # Explicitly separate direct-value traversal, which supplies no slot.
    assert "pcc_capi_visit_cext_object_edges(o, value_visitor, context)" in ast.unparse(
        function(slots,"pcc_gc_visit_object_readonly_edges"))


def test_independent_slot_and_disposal_side_conditions(tmp_path):
    cert=tmp_path/"slot-partition.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_disposal_slot_partition.py"),str(PROOF/"gc_disposal_derived_contracts.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
