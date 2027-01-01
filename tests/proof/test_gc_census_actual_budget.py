"""Actual outer/inner census count, including the last outer increment."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_gc_census_actual_budget as extract
from pcc.proof.gc_census_actual_budget_source import Counts,cells,table

PROOF=Path(extract.__file__).parent


def test_current_source():
    assert extract.translate()==(PROOF/"gc_census_actual_budget_source.py").read_text()


def test_budget_boundary_and_return_capacity():
    # 511 empty slots, then one valid span with one untracked cell:
    # 512 inner+outer progress units followed by the last outer increment.
    assert table([[]]*511+[[False]],0,0,512,64)==Counts(513,0,[])
    assert table([[]]*512,0,0,512,64)==Counts(512,0,[])
    assert table([[True]*100,[True]],0,0,512,64)==Counts(65,64,[])
    remaining=cells([False]*514,0,0,512,64)
    assert remaining==Counts(512,0,[False,False])
    assert table([[False]*514,[True]],0,0,512,64)==Counts(513,0,[])
    # A resumed span contributes only its remaining cells, then recharges
    # the containing physical table slot for this slice.
    assert table([[False]*2,[],[True]],509,0,512,64)==Counts(512,0,[])
    assert table([[True]],0,0,0,64)==Counts(0,0,[])


def test_independent(tmp_path):
    cert=tmp_path/"census-actual-budget.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_census_actual_budget.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=900)
        assert result.returncode==0,(result.stdout,result.stderr)
