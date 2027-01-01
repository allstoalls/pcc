"""Concurrent cold shared C integer identities survive GC."""
from pathlib import Path
import subprocess
import pytest
from tests.owned_runtime_c_fixture import link_c_harness_bounded

@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_cold_shared_integer_c_addresses(tmp_path,threaded_pcc_runtime_archive):
    source=Path(__file__).with_name("fixtures")/"gc_shared_integer_cache.c"
    binary=tmp_path/"shared-integers"
    built=link_c_harness_bounded(source,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    for _ in range(5):
        run=subprocess.run([binary],capture_output=True,text=True,timeout=45)
        assert (run.returncode,run.stdout,run.stderr)==(
            42,"64 cold shared integers, 512 concurrent identities, retained after GC\n","")
