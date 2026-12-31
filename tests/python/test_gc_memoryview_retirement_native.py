from pathlib import Path
import subprocess
import pytest
from tests.owned_runtime_c_fixture import link_c_harness_bounded


@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_memoryview_retirement(tmp_path,threaded_pcc_runtime_archive):
    binary=tmp_path/"view"
    source=Path(__file__).with_name("fixtures")/"gc_memoryview_retirement.c"
    built=link_c_harness_bounded(source,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    for _ in range(5):
        run=subprocess.run([binary,"1"],capture_output=True,text=True,timeout=30)
        assert (run.returncode,run.stdout,run.stderr)==(0,
            "view tracked=1 collected=2 managed=0\nsubclass tracked=1 collected=2 exports=0\nconcurrent view release and scan passed\nshared payload selected=2 surviving=1 exports=0\n","")


@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_strided_memoryview_publication(tmp_path,threaded_pcc_runtime_archive):
    binary=tmp_path/"strided"
    source=Path(__file__).with_name("fixtures")/"gc_memoryview_strided_publication.c"
    built=link_c_harness_bounded(source,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    for _ in range(5):
        run=subprocess.run([binary,"1"],capture_output=True,text=True,timeout=30)
        assert (run.returncode,run.stdout,run.stderr)==(0,
            "strided tracked=1 release=1 retired=1\n","")


@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_memoryview_lease_admission(tmp_path,threaded_pcc_runtime_archive):
    binary=tmp_path/"lease"
    source=Path(__file__).with_name("fixtures")/"gc_memoryview_lease_admission.c"
    built=link_c_harness_bounded(source,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    for _ in range(5):
        run=subprocess.run([binary,"1"],capture_output=True,text=True,timeout=30)
        assert (run.returncode,run.stdout,run.stderr)==(0,
            "closed_before_commit=0 get=0 valid=1 release=-1 buffer_error=1\nsole-owner races=24\n","")
