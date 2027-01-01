"""The maintained ownership model and collector are bound to actual source."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_compiled

PROOF=Path(extract.__file__).parent


def test_relevant_source_projections():
    assert extract.translate()==(PROOF/"collector_source.py").read_text()
    assert extract_compiled.translate()==(PROOF/"collector_counted_code.py").read_text()


def test_independent_snapshot_owner_agreement(tmp_path):
    cert=tmp_path/"snapshot-owner-agreement.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_snapshot_owner_agreement.py"),str(PROOF/"gc_snapshot_physical_agreement.py"),str(PROOF/"gc_snapshot_ordinary_history.py"),str(PROOF/"gc_lifecycle_snapshot.py"),str(PROOF/"gc_mixed_hold_snapshot.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1800)
        assert result.returncode==0,(result.stdout,result.stderr)
