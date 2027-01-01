"""The exact abstract count equation is reconstructed from observed counts."""
import ast
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract

PROOF=Path(extract.__file__).parent
RUNTIME=Path(extract.RUNTIME)


def test_actual_collector_count_and_subtract_projection():
    assert extract.translate()==(PROOF/"collector_source.py").read_text()
    collector=ast.parse((RUNTIME/"freestanding_gc_cycle_collector.py").read_text())
    mark=next(n for n in collector.body if isinstance(n,ast.FunctionDef) and n.name=="_recompute_reachability")
    assert "store_i64(node, 8, load_i64(obj, 0) - held)" in ast.unparse(mark)
    recheck=next(n for n in collector.body if isinstance(n,ast.FunctionDef) and n.name=="_recheck_batch")
    assert "store_i64(node, 8, load_i64(load_ptr(node, 0), 0) - held)" in ast.unparse(recheck)
    slots=ast.parse((RUNTIME/"freestanding_gc_cycle_slots.py").read_text())
    value=next(n for n in slots.body if isinstance(n,ast.FunctionDef) and n.name=="_subtract_value")
    slot=next(n for n in slots.body if isinstance(n,ast.FunctionDef) and n.name=="pcc_gc_cycle_subtract_slot")
    assert "store_i64(node, 8, load_i64(node, 8) - 1)" in ast.unparse(value)
    assert "if role == 3:\n        return" in ast.unparse(slot)


def test_independent_observed_deal_count_equation(tmp_path):
    cert=tmp_path/"observed-deal.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_deal_observed_owners.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
