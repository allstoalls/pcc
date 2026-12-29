"""GC property doc publication uses a synchronized concurrent visit."""
from pathlib import Path
import subprocess

import pytest
from tests.owned_runtime_c_fixture import link_c_harness_bounded


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64","amd64"))
def test_property_doc_scan_admission(tmp_path,threaded_pcc_runtime_archive):
    source=Path(__file__).with_name("fixtures")/"gc_property_doc_admission.c"
    binary=tmp_path/"property-doc"
    built=link_c_harness_bounded(source,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    prefix="property concurrent admission=-1\nworker doc preserved; young/full="
    for _ in range(5):
        run=subprocess.run([binary,"1"],capture_output=True,text=True,timeout=30)
        assert (run.returncode,run.stderr)==(0,""),run.stdout
        assert run.stdout in (prefix+"0+1; property cycle=2\n",prefix+"1+0; property cycle=2\n")


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64","amd64"))
def test_all_descriptor_scans_wait_for_field_stripe(tmp_path,threaded_pcc_runtime_archive):
    source=Path(__file__).with_name("fixtures")/"gc_descriptor_scan_stripe.c"
    binary=tmp_path/"descriptor-stripe"
    built=link_c_harness_bounded(source,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    expected="".join(f"descriptor={i} premature=0 scan=-1\n" for i in range(1,4))
    for _ in range(5):
        run=subprocess.run([binary,"1"],capture_output=True,text=True,timeout=30)
        assert (run.returncode,run.stdout,run.stderr)==(0,expected,"")
