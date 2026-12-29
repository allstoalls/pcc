from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_cext_stop_resume as extract

def test_source_current():
    assert extract.translate()==Path("pcc/proof/gc_cext_stop_resume_source.py").read_text()

@pytest.mark.parametrize("before,after",[
    ("return _SLOT_NEEDS_STOP","return _SLOT_DONE"),
    ("store_ptr(state, _STATE_MARK_NODE, scanning)\n                outcome = _PASS_NEEDS_STOP","store_ptr(state, _STATE_MARK_NODE, null())\n                outcome = _PASS_NEEDS_STOP"),
    ("_stop(0)\n            waited = 0","pass\n            waited = 0"),
])
def test_cursor_loss_refused(tmp_path,before,after):
    s=extract.SOURCE.read_text()
    assert before in s
    p=tmp_path/"changed.py"
    p.write_text(s.replace(before,after,1))
    with pytest.raises(ValueError):
        extract.translate(p)

def test_checked_and_independent(tmp_path):
    cert=tmp_path/"stop-resume.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(cert),"pcc/proof/gc_cext_stop_resume.py"],check=True)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(cert)],check=True)
