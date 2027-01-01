"""Actual quiet-path hold loop and its inverse count equation."""
import ast
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function

PROOF=Path(extract.__file__).parent
SOURCE=Path(extract.RUNTIME)/"freestanding_gc_cycle_collector.py"


def test_actual_hold_increments_once_per_live_row():
    assert extract.translate_disposal()==(PROOF/"collector_disposal_source.py").read_text()
    body=ast.unparse(function(ast.parse(SOURCE.read_text()),"_collect"))
    assert body.count("py_incref(obj)")==1
    assert "store_i32(node, 16, load_i32(node, 16) | _COLLECTOR_HELD)" in body
    assert body.index("count = _filter_exported_views")<body.index("py_incref(obj)")
    assert body.index("py_incref(obj)")<body.index("if weak_callbacks > 0 or user_code != 0:")


def test_independent_quiet_hold_exact(tmp_path):
    cert=tmp_path/"quiet-held-exact.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_disposal_quiet_hold_exact.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
