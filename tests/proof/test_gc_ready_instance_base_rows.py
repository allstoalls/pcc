"""Ready actual closing-plan membership protects a late class base row."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract,extract_core_slot_slices,extract_gc_instance_class_deferred

PROOF=Path(extract.__file__).parent


def test_actual_base_role_and_disposal_source():
    assert extract.translate_disposal()==(PROOF/'collector_disposal_source.py').read_text()
    assert extract_core_slot_slices.translate()==(PROOF/'core_slot_slices_source.py').read_text()
    assert extract_gc_instance_class_deferred.translate()==(PROOF/'gc_instance_class_deferred_source.py').read_text()


def test_independent_ready_base_rows(tmp_path):
    certificate=tmp_path/'ready-base-rows.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),str(PROOF/'gc_ready_instance_base_rows.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=2400)
        assert result.returncode==0,(result.stdout,result.stderr)
