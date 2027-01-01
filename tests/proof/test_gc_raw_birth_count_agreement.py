"""The raw successful birth initializes the real ordinary header count."""
from pathlib import Path
import subprocess
import sys
import pytest

from pcc.proof import extract_raw_birth_header as extract
from pcc.proof.extract_raw_alloc_rollback import PINS

PROOF=Path(extract.__file__).parent


def test_current_raw_birth_header_source():
    assert extract.translate()==(PROOF/"raw_birth_header_source.py").read_text()


def test_raw_birth_rejects_changed_initial_count(tmp_path):
    names={file for file,_ in PINS}
    names.add("py_abi_constants.py")
    for name in names:
        (tmp_path/name).write_text((extract.ROOT/name).read_text())
    path=tmp_path/"py_obj.py"
    text=path.read_text()
    old="store_i64(obj, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)"
    assert old in text
    path.write_text(text.replace(old,"store_i64(obj, PYOBJECTHEADER_REFCOUNT_OFFSET, 2)",1))
    with pytest.raises(ValueError,match="unsupported raw allocation rollback source"):
        extract.translate(tmp_path)


def test_independent_raw_birth_header(tmp_path):
    cert=tmp_path/"raw-birth-header.cert"
    for command in (
        ["-m","pcc.proof","export",str(cert),str(PROOF/"gc_raw_birth_count_agreement.py")],
        ["-m","pcc.proof.recheck",str(cert)],
    ):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=900)
        assert result.returncode==0,(result.stdout,result.stderr)
