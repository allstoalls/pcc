"""Bind the preallocated physical candidate array to the actual marker."""
import ast
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_materialized_census

PROOF=Path(extract.__file__).parent


def test_actual_candidate_allocation_before_mark():
    assert extract.translate_disposal()==(PROOF/"collector_disposal_source.py").read_text()
    assert extract_materialized_census.translate()==(PROOF/"materialized_census_source.py").read_text()
    runtime=Path(extract.RUNTIME)/"freestanding_gc_cycle_collector.py"
    tree=ast.parse(runtime.read_text())
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="_collect")
    positions={}
    for node in fn.body:
        text=ast.unparse(node)
        if text=="unreachable = malloc(tracked * 8)":
            positions["allocate"]=node.lineno
        elif text=="_recompute_reachability()":
            positions["mark"]=node.lineno
        elif text.startswith("if materialization_owned != 0 or materialized > tracked:"):
            assert "tracked = materialized" in text
            positions["tracked"]=node.lineno
    assert positions["tracked"]<positions["allocate"]<positions["mark"]
    tracking=Path(extract.RUNTIME)/"freestanding_gc_tracking.py"
    source=ast.parse(tracking.read_text())
    materialize=next(n for n in source.body if isinstance(n,ast.FunctionDef) and n.name=="pcc_gc_tracked_materialize")
    texts=[ast.unparse(n) for n in materialize.body]
    assert "if small_cap < 0 or large_cap < 0:\n    return -1" in texts
    assert "if small_cap > 1152921504606846975 - large_cap:\n    return -1" in texts
    assert "capacity: i64 = small_cap + large_cap" in texts
    assert "objects = malloc(capacity * 8)" in texts


def test_independent_candidate_before_mark(tmp_path):
    cert=tmp_path/"candidate-before-mark.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_candidate_judged_selection.py"),str(PROOF/"gc_candidate_space.py"),str(PROOF/"gc_candidate_select_entry.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
