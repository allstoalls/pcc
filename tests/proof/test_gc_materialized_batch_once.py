"""Fresh census uniqueness reaches the physical disposal batch."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract, extract_materialized_census

PROOF=Path(extract.__file__).parent


def test_actual_census_and_selection_projections():
    assert extract_materialized_census.translate()==(PROOF/"materialized_census_source.py").read_text()
    assert extract.translate_disposal()==(PROOF/"collector_disposal_source.py").read_text()


def test_independent_whole_callback_batch_once(tmp_path):
    cert=tmp_path/"batch-once.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_whole_callback_batch_once.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
