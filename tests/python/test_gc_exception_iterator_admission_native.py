"""Real exception cycle registration and mutable exception/iterator slots."""
from pathlib import Path
import subprocess

import pytest

from tests.owned_runtime_c_fixture import link_c_harness_bounded


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_exception_iterator_scan_admission(tmp_path, threaded_pcc_runtime_archive):
    fixture=Path(__file__).with_name("fixtures")/"gc_exception_iterator_admission.c"
    binary=tmp_path/"exception_iter_scan"
    built=link_c_harness_bounded(fixture,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    prefix="constructed tracked=1,1 collected=2 repeat=0\n"
    prefix+="".join(f"family={i} stop={int(i<2)}\n" for i in range(4))
    prefix+="worker completed; iterator exhausted; live causes preserved; reclaimed="
    for _ in range(5):
        run=subprocess.run([binary,"1"],capture_output=True,text=True,timeout=30)
        assert (run.returncode,run.stderr)==(0,""),run.stdout
        assert run.stdout in tuple(prefix+f"{young}+{2-young}\n" for young in range(3))
