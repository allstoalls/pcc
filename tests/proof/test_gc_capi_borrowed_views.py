"""Caller-owned buffer and strong weak-reference promotion source cuts."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_capi_borrowed_views as extract

PROOF=Path(extract.__file__).parent


def test_current_borrowed_view_source():
    assert extract.translate()==(PROOF/"capi_borrowed_views_source.py").read_text()


def test_reject_owner_retention_in_caller_record(tmp_path):
    for name in {file for file,_ in extract.PINS}:
        (tmp_path/name).write_text((extract.ROOT/name).read_text())
    p=tmp_path/"py_capi_buffer_runtime.py"
    text=p.read_text()
    old="store_ptr(buffer, 8, null())"
    # This store must be checked in the actual FromBuffer function.
    start=text.index("def PyMemoryView_FromBuffer(")
    assert old in text[start:]
    p.write_text(text[:start]+text[start:].replace(old,"store_ptr(buffer, 8, load_ptr(view, 8))",1))
    with pytest.raises(ValueError,match="unsupported caller-owned C API source"):
        extract.translate(tmp_path)


def test_independent_borrowed_view_ownership(tmp_path):
    cert=tmp_path/"borrowed-view-ownership.cert"
    for command in (
        ["-m","pcc.proof","export",str(cert),str(PROOF/"gc_capi_borrowed_views.py")],
        ["-m","pcc.proof.recheck",str(cert)],
    ):
        r=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=900)
        assert r.returncode==0,(r.stdout,r.stderr)
