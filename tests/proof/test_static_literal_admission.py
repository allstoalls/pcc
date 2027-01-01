"""Checked result-fold and publication ordering in generated literal init."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_static_literal_admission as extract

PROOF=Path(extract.__file__).parent

def test_projection():
    assert extract.translate()==(PROOF/"static_literal_admission_source.py").read_text()

def test_early_publication_rejected(tmp_path):
    p=tmp_path/"literal_lowering.py"
    s=extract.SOURCE.read_text()
    old='builder.store_atomic(ir.Constant(_I32, 1), guard, "release", 4)'
    assert old in s
    s=s.replace(old,'builder.store(ir.Constant(_I32, 1), guard)')
    p.write_text(s)
    with pytest.raises(ValueError):
        extract.translate(p)

def test_independent_literal_admission(tmp_path):
    cert=tmp_path/"literal-admission.cert"
    for cmd in (["-m","pcc.proof","export",str(cert),str(PROOF/"static_literal_admission.py")],
                ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*cmd],capture_output=True,text=True,timeout=180)
        assert result.returncode==0,(result.stdout,result.stderr)
