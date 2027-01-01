"""Pin the exact raw-rearm helper projected by the bounded memory loop."""
import ast
import hashlib
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized
from tests.proof.test_gc_raw_rearm_flags import test_raw_rearm_actual_flag_truth_table as raw_truth_table

PROOF=Path(extract.__file__).parent


def test_raw_rearm_memory_source():
    source=Path(extract.RUNTIME)/"freestanding_gc_cycle_collector.py"
    tree=ast.parse(source.read_text())
    assert hashlib.sha256(normalized(function(tree,"_rearm_raw_weak_candidates")).encode()).hexdigest()=="c536e2cdd95e6300fb61d9a0b7710e7322a7f2af4197d517f3fb12c4a5f1c21f"
    raw_truth_table()


def test_independent_raw_rearm_memory(tmp_path):
    cert=tmp_path/"raw-rearm-memory.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_raw_rearm_memory.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=900)
        assert result.returncode==0,(result.stdout,result.stderr)
