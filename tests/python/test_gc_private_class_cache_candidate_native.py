"""Private builtin candidates are not discoverable before publication."""
from pathlib import Path
import subprocess
import pytest
from tests.owned_runtime_c_fixture import link_c_harness_bounded


@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_private_candidates_are_unlisted_untracked_and_mortal(tmp_path,threaded_pcc_runtime_archive):
    fixture=Path(__file__).with_name("fixtures")/"gc_private_class_cache_candidate.c"
    binary=tmp_path/"private-cache"
    built=link_c_harness_bounded(fixture,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    for _ in range(5):
        run=subprocess.run([binary],capture_output=True,text=True,timeout=30)
        assert (run.returncode,run.stdout,run.stderr)==(
            42,"private candidates hidden; loser released; winner published once\n","")
