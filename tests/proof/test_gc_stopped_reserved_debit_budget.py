"""Ready counted graph reserves external owners across stopped debit lists."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_gc_deferred_clear_branch

PROOF=Path(extract.__file__).parent


def test_reserved_debit_inventory_source():
    assert extract.translate_disposal()==(PROOF/'collector_disposal_source.py').read_text()
    assert extract_gc_deferred_clear_branch.translate()==(PROOF/'gc_deferred_clear_branch_source.py').read_text()


def test_independent_reserved_debit_inventory(tmp_path):
    certificate=tmp_path/'reserved-debit.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),str(PROOF/'gc_stopped_reserved_debit_budget.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=2400)
        assert result.returncode==0,(result.stdout,result.stderr)
