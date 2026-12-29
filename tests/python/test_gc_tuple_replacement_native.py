"""Actual public C-API tuple replacement and stolen-owner rejection."""
from pathlib import Path
import subprocess

import pytest
from tests.owned_runtime_c_fixture import link_c_harness_bounded


@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_tuple_replacement(tmp_path,threaded_pcc_runtime_archive):
    source=Path(__file__).with_name("fixtures")/"gc_tuple_replacement.c"
    binary=tmp_path/"tuple-replacement"
    built=link_c_harness_bounded(source,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    for _ in range(5):
        run=subprocess.run([binary],capture_output=True,text=True,timeout=30)
        assert (run.returncode,run.stdout,run.stderr)==(0,"replacement, alias, rejected steals, cycle: correct\n","")
