"""Permanent objects must not enter either tracking representation."""
from pathlib import Path
import subprocess
import pytest
from tests.owned_runtime_c_fixture import link_c_harness_bounded


@pytest.mark.pcc_gate(platforms=('linux',),machines=('x86_64','amd64'))
def test_immortal_registration_and_concurrent_track(tmp_path,threaded_pcc_runtime_archive):
    binary=tmp_path/'immortal_admission'
    fixture=Path(__file__).with_name('fixtures')/'gc_immortal_admission.c'
    built=link_c_harness_bounded(fixture,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    for _ in range(10):
        r=subprocess.run([binary],capture_output=True,text=True,timeout=30)
        assert (r.returncode,r.stdout,r.stderr)==(0,
            'flag_retracked=0 node_retracked=0 race_retracked=0 ordinary=1\n','')
