"""Source-bound physical row categories and callback plan."""
import ast
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_callback_hold_ownership as source
from pcc.proof.extract_primary_side_index import function

PROOF=Path(source.__file__).parent


def test_actual_revalidation_rows():
    assert source.translate()==(PROOF/"callback_hold_ownership_source.py").read_text()
    body=ast.unparse(function(ast.parse(source.SOURCE.read_text()),"_revalidate_callback_holds"))
    for condition in ("ptr_is_null(node) == 0","ptr_eq(node, load_ptr(unreachable, i * 8)) != 0",
                      "ptr_eq(load_ptr(node, 0), obj) != 0","load_i32(node, 16) & _COLLECTOR_HELD"):
        assert condition in body
    assert body.count("store_ptr(unreachable, i * 8, null())")==2
    assert "store_i64(record, _CALLBACK_STATE, _CALLBACK_DROPPED)" in body


def test_independent_revalidated_plan(tmp_path):
    cert=tmp_path/"revalidated-plan.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_disposal_revalidated_plan.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
