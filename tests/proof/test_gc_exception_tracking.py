"""Source-bound successful constructor registration before return."""
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from pcc.proof import extract_gc_exception_tracking as extract


def test_source_current():
    assert extract.translate() == Path("pcc/proof/gc_exception_tracking_source.py").read_text()


@pytest.mark.parametrize("before,after", [
    ("        py_gc_track(pcc_gc_load_ptr(null(), owned))", "        pass"),
    ("        py_gc_track(pcc_gc_load_ptr(null(), owned))\n",
     "    py_gc_track(pcc_gc_load_ptr(null(), owned))\n"),
    ("    return pcc_gc_take_slot(owned)", "    return pcc_gc_load_ptr(null(), owned)"),
])
def test_constructor_mutation_rejected(tmp_path,before,after):
    for source in extract.ROOT.glob("*.py"):
        shutil.copyfile(source,tmp_path/source.name)
    exc=tmp_path/"py_exc_objects.py"
    original=exc.read_text()
    assert before in original
    exc.write_text(original.replace(before,after,1))
    with pytest.raises(ValueError):
        extract.translate(tmp_path)


def test_independent(tmp_path):
    certificate=tmp_path/"exception-track.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(certificate),
        "pcc/proof/gc_exception_tracking.py"],check=True)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(certificate)],check=True)
