"""Root-slot protection witnesses use the actual counted/borrowed ABI."""
import ast
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_root_handoff,extract_native_root_thread_snapshot
from pcc.proof.extract_primary_side_index import function

PROOF=Path(extract.__file__).parent


def test_root_protection_source():
    assert extract_root_handoff.translate()==(PROOF/"root_handoff_source.py").read_text()
    extract_native_root_thread_snapshot.validate()
    tree=ast.parse((Path(extract.RUNTIME)/"py_obj.py").read_text())
    returned=ast.unparse(function(tree,"pcc_gc_store_return_root"))
    assert "store_ptr(slot, 0, value)" in returned
    assert "py_incref(" not in returned and "py_decref(" not in returned
    fresh=ast.unparse(function(tree,"pcc_gc_temp_root_enter_fresh"))
    assert "store_ptr(slot, 0, value)" in fresh and "pcc_gc_store_root(slot, value)" in fresh


def test_independent_root_owner_witnesses(tmp_path):
    cert=tmp_path/"root-owner-witnesses.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_root_owner_witnesses.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1200)
        assert result.returncode==0,(result.stdout,result.stderr)
