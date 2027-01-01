"""The fresh disposal assembly follows the actual collector phase order."""
import ast
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function

PROOF=Path(extract.__file__).parent
SOURCE=Path(extract.RUNTIME)/"freestanding_gc_cycle_collector.py"


def test_actual_fresh_disposal_order():
    assert extract.translate()==(PROOF/"collector_source.py").read_text()
    assert extract.translate_disposal()==(PROOF/"collector_disposal_source.py").read_text()
    fn=function(ast.parse(SOURCE.read_text()),"_collect")
    anchors=("count = _filter_exported_views(unreachable, count)",
             "store_i32(node, 16, load_i32(node, 16) | _COLLECTOR_WEAK_CANDIDATE)",
             "py_incref(obj)",
             "store_i32(node, 16, load_i32(node, 16) | _COLLECTOR_HELD)",
             "py_weakref_clear_gc0_candidates()",
             "pcc_gc_cycle_clear_referents(obj)",
             "survivors = malloc((count + 1) * 8)")
    body=ast.unparse(fn)
    positions=[body.index(anchor) for anchor in anchors]
    assert positions==sorted(positions) and len(set(positions))==len(positions)


def test_independent_fresh_prepared(tmp_path):
    cert=tmp_path/"fresh-prepared.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_disposal_fresh_prepared.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
