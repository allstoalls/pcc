from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from pcc.proof import extract_gc_thread_retirement as extract


def test_source_current():
    assert extract.translate()==Path("pcc/proof/gc_thread_retirement_source.py").read_text()


@pytest.mark.parametrize("file,before,after",[
    ("py_threading.py","    py_gc_track(o)\n    return o","    return o"),
    ("freestanding_gc_sweep_slots.py",'or tag == abi_constant("object.type.thread")',''),
    ("freestanding_gc_backend0_collector.py","return pcc_thread_gc_release_hold(obj)","return 1"),
    ("py_threading.py","store_i64(watch, 8, 1)","store_i64(watch, 8, 0)"),
    ("py_threading.py","py_decref_extern(thread)\n    return result","return result"),
])
def test_mutation_rejected(tmp_path,file,before,after):
    for source in extract.ROOT.glob("*.py"):
        shutil.copyfile(source,tmp_path/source.name)
    target=tmp_path/file
    text=target.read_text()
    assert before in text
    target.write_text(text.replace(before,after,1))
    with pytest.raises(ValueError):
        extract.translate(tmp_path)


def test_independent(tmp_path):
    cert=tmp_path/"thread-retirement.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(cert),
        "pcc/proof/gc_thread_retirement.py"],check=True)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(cert)],check=True)
