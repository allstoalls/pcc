"""The normal survivor prefix and dropped-hold suffix share one release."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_callback_hold_ownership

PROOF=Path(extract.__file__).parent


def test_actual_callback_release_suffix_source():
    assert extract.translate_disposal()==(PROOF/"collector_disposal_source.py").read_text()
    assert extract_callback_hold_ownership.translate()==(PROOF/"callback_hold_ownership_source.py").read_text()


def test_independent_callback_release_suffix(tmp_path):
    cert=tmp_path/"callback-release-suffix.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_callback_release_suffix.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=600)
        assert result.returncode==0,(result.stdout,result.stderr)
