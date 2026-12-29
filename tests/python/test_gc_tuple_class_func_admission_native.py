"""Actual tuple membership and lazy function/class owner publication."""
from pathlib import Path
import subprocess

import pytest

from tests.owned_runtime_c_fixture import link_c_harness_bounded


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_tuple_class_func_scan_admission(tmp_path,threaded_pcc_runtime_archive):
    fixture=Path(__file__).with_name("fixtures")/"gc_tuple_class_func_admission.c"
    binary=tmp_path/"tuple_class_func"
    built=link_c_harness_bounded(fixture,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    prefix="Thread-owner tuple tracked=1 collected=4 repeat=0\n"
    prefix+="deep tuple tracked=1 collected=72 repeat=0\n"
    prefix+="".join(f"family={i} stop=1 next=-2\n" for i in range(1,4))
    prefix+="".join(f"family={i} stop=0 next=-1\n" for i in (4,5))
    prefix+="worker complete; tuple filled; function/class metadata preserved; reclaimed="
    for _ in range(5):
        run=subprocess.run([binary,"1"],capture_output=True,text=True,timeout=30)
        assert (run.returncode,run.stderr)==(0,""),run.stdout
        assert run.stdout in (prefix+"1+0\n",prefix+"0+1\n")
