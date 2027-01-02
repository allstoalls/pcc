"""The selected stopped role-two clear preserves actual Reads and graph counts."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_gc_instance_class_deferred
from pcc.proof import extract_core_slot_slices

PROOF=Path(extract_gc_instance_class_deferred.__file__).parent


def test_class_reads_actual_source():
    assert extract_gc_instance_class_deferred.translate()==(PROOF/'gc_instance_class_deferred_source.py').read_text()
    assert extract_core_slot_slices.translate()==(PROOF/'core_slot_slices_source.py').read_text()


def test_class_reads_independent(tmp_path):
    certificate=tmp_path/'stopped-class-reads.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),str(PROOF/'gc_stopped_class_reads.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=2400)
        assert result.returncode==0,(result.stdout,result.stderr)
