"""Node range size is sourced from actual GC node storage."""
import ast
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract

PROOF=Path(extract.__file__).parent
RUNTIME=Path(extract.RUNTIME)


def test_node_storage_extent_source():
    tracking=ast.parse((RUNTIME/"freestanding_gc_tracking.py").read_text())
    text=ast.unparse(tracking)
    assert "_NODE_BYTES: i64 = 40" in text
    assert "malloc(_NODE_BYTES)" in text
    records=ast.parse((RUNTIME/"freestanding_gc_object_nodes.py").read_text())
    declaration=next(n for n in records.body if isinstance(n,ast.Assign) and
        any(isinstance(t,ast.Name) and t.id=="OBJECT_NODE_RECORD_BYTES" for t in n.targets))
    assert ast.literal_eval(declaration.value)>=40


def test_independent_candidate_address_bound(tmp_path):
    cert=tmp_path/"candidate-address-bound.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_candidate_address_bounds.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
