"""Bind the actual scalar memoryview prepare footprint and disposal bridge."""
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from pcc.proof import extract_view_prepare_frame as source

PROOF=Path(source.__file__).parent

def test_current_source():
    assert source.translate()==(PROOF/"view_prepare_frame_source.py").read_text()

@pytest.mark.parametrize("old,new",[
    ("store_i64(storage, PYBYTEARRAYOBJECT_EXPORTS_OFFSET, exports - 1)",
     "store_i64(storage, PYBYTEARRAYOBJECT_EXPORTS_OFFSET, exports - 2)"),
    ("store_ptr(view, PYMEMORYVIEWOBJECT_START_OFFSET, null())",
     "store_ptr(view, PYMEMORYVIEWOBJECT_BASE_OFFSET, null())"),
])
def test_wrong_scalar_write_rejected(tmp_path,old,new):
    names=set(source.retirement.PINS)|{"py_abi_constants.py"}
    for name in names:shutil.copy2(source.ROOT/name,tmp_path/name)
    path=tmp_path/"py_memoryview_runtime.py"
    text=path.read_text()
    # Mutate the precise stopped preparation body, not an unrelated release.
    head,body=text.split("def pcc_memoryview_gc_prepare_clear(view) -> None:",1)
    assert old in body
    path.write_text(head+"def pcc_memoryview_gc_prepare_clear(view) -> None:"+body.replace(old,new,1))
    with pytest.raises(ValueError):source.translate(tmp_path)

def test_independent(tmp_path):
    certificate=tmp_path/"view-prepare.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(certificate),
        str(PROOF/"view_prepare_frame.py"),str(PROOF/"view_prepare_disposal.py")],check=True,timeout=900)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(certificate)],check=True,timeout=900)
