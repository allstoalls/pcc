"""The production callback record-copy helper reads actual materialized nodes."""
from pathlib import Path
import subprocess
import pytest
from tests.owned_runtime_c_fixture import link_c_harness_bounded


@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_capture_actual_identity_words(tmp_path,threaded_pcc_runtime_archive):
    fixture=Path(__file__).with_name("fixtures")/"gc_callback_record_capture.c"
    binary=tmp_path/"record-capture"
    built=link_c_harness_bounded(fixture,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    for _ in range(5):
        run=subprocess.run([binary],capture_output=True,text=True,timeout=30)
        assert (run.returncode,run.stdout,run.stderr)==(
            42,"69 records copied; counts unchanged; 67 cycles reclaimed\n","")
