"""Check the actual incremental admission-age projection and epoch ledger."""
from pathlib import Path
import ast
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_admission_age as extract

PROOF=Path(extract.__file__).parent


def test_current_admission_age_source():
    assert extract.translate()==(PROOF/"gc_admission_age_source.py").read_text()


@pytest.mark.parametrize("file,name,old,new",[
    ("freestanding_gc_tracking.py","_young_kept_in_middle","pcc_gc_full_phase","pcc_gc_full_view_active"),
    ("freestanding_gc_young_sieve.py","_keep","& ~young","| young"),
    ("freestanding_gc_cycle_incremental.py","_add","== 1:",">= 0:"),
])
def test_admission_age_rejects_changed_source(tmp_path,file,name,old,new):
    for filename in extract.PINS:
        (tmp_path/filename).write_text((extract.ROOT/filename).read_text())
    p=tmp_path/file
    lines=p.read_text().splitlines(keepends=True)
    f=next(n for n in ast.parse("".join(lines)).body if isinstance(n,ast.FunctionDef) and n.name==name)
    body="".join(lines[f.lineno-1:f.end_lineno])
    assert old in body
    p.write_text("".join(lines[:f.lineno-1])+body.replace(old,new,1)+"".join(lines[f.end_lineno:]))
    with pytest.raises(ValueError,match="unsupported full admission age source"):
        extract.translate(tmp_path)


def test_independent_admission_age(tmp_path):
    cert=tmp_path/"admission-age.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_admission_age.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=900)
        assert result.returncode==0,(result.stdout,result.stderr)
