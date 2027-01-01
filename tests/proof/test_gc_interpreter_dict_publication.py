"""Shared interpreter dictionary ownership is tied to actual locked source."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_interpreter_dict_publication as extract

PROOF=Path(extract.__file__).parent


def test_current_interpreter_publication_source():
    assert extract.translate()==(PROOF/"interpreter_dict_publication_source.py").read_text()


@pytest.mark.parametrize("old,new",[
    ("store_ptr(slot, 0, candidate)","store_ptr(slot, 0, current)"),
    ("py_decref(candidate)","py_decref(current)"),
])
def test_reject_wrong_interpreter_credit(tmp_path,old,new):
    for name in {file for file,_ in extract.PINS}:
        (tmp_path/name).write_text((extract.ROOT/name).read_text())
    p=tmp_path/extract.MISC
    text=p.read_text()
    assert old in text
    p.write_text(text.replace(old,new,1))
    with pytest.raises(ValueError,match="unsupported interpreter publication source"):
        extract.translate(tmp_path)


def test_independent_interpreter_publication(tmp_path):
    cert=tmp_path/"interpreter-publication.cert"
    for command in (
        ["-m","pcc.proof","export",str(cert),str(PROOF/"gc_interpreter_dict_publication.py")],
        ["-m","pcc.proof.recheck",str(cert)],
    ):
        r=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=900)
        assert r.returncode==0,(r.stdout,r.stderr)
