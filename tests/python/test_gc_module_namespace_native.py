"""Module namespace exchange retains its private dictionary through GC."""
from pathlib import Path
import subprocess

import pytest

from tests.owned_runtime_c_fixture import link_c_harness_bounded

@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_module_namespace_read_and_exchange(tmp_path,threaded_pcc_runtime_archive):
    fixture=Path(__file__).with_name("fixtures")/"gc_module_namespace_stripe.c"
    binary=tmp_path/"module-namespace"
    built=link_c_harness_bounded(fixture,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    for _ in range(5):
        run=subprocess.run([binary],capture_output=True,text=True,timeout=30)
        assert (run.returncode,run.stdout,run.stderr)==(
            42,"module read premature=0; former=1, current=2, adopted=99\n","")


@pytest.mark.integration
def test_linked_module_namespace_reimport(tmp_path,pcc_runtime_archive):
    """Exercise the ordinary pcc0 compiled-module route without importlib."""
    from pcc.frontends.python.pipeline import compile_python

    (tmp_path/"child.py").write_text("value = [1]\n",encoding="utf-8")
    source=tmp_path/"entry.py"
    source.write_text("""import sys
import gc
import child
first = child
first.value.append(2)
del sys.modules["child"]
import child as second
gc.collect()
assert first is not second
assert first.value == [1, 2]
assert second.value == [1]
assert sys.modules["child"] is second
print("module namespace reimport: ok")
""",encoding="utf-8")
    binary=tmp_path/"entry"
    compile_python(str(source),str(binary),backend="self",
                   runtime_archive=str(pcc_runtime_archive))
    result=subprocess.run([binary],capture_output=True,text=True,timeout=30)
    assert (result.returncode,result.stdout,result.stderr)==(0,"module namespace reimport: ok\n","")
