"""Unstarted, joined, unjoined and active native Thread cycle ownership."""
from pathlib import Path
import subprocess

import pytest

from tests.owned_runtime_c_fixture import link_c_harness_bounded


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_thread_cycle_retirement(tmp_path,threaded_pcc_runtime_archive):
    fixture=Path(__file__).with_name("fixtures")/"gc_thread_cycle_retirement.c"
    binary=tmp_path/"thread_cycle_retirement"
    built=link_c_harness_bounded(fixture,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    expected="Thread scan requests stop\n"
    expected+="".join(f"mode={mode} tracked=1 collected=3 repeat=0 managed=0\n" for mode in range(4))
    for _ in range(5):
        result=subprocess.run([binary,"1"],capture_output=True,text=True,timeout=30)
        assert (result.returncode,result.stdout,result.stderr)==(0,expected,"")
