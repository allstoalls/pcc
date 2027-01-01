"""The actual raw final release and counted heap dispose agree."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_raw_unregister_lifetime as extract

PROOF=Path(extract.__file__).parent


def test_actual_terminal_release_source():
    assert extract.translate()==(PROOF/"raw_unregister_lifetime_source.py").read_text()


def test_independent_raw_terminal_heap_agreement(tmp_path):
    cert=tmp_path/"raw-terminal-agreement.cert"
    for command in (
        ["-m","pcc.proof","export",str(cert),str(PROOF/"gc_raw_terminal_heap_agreement.py")],
        ["-m","pcc.proof.recheck",str(cert)],
    ):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1800)
        assert result.returncode==0,(result.stdout,result.stderr)
