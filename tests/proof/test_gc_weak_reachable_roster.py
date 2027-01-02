"""Physical recheck reset/mark weak-bit source gate and independent proofs."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract

PROOF=Path(extract.__file__).parent


def test_reached_source_translation():
    assert extract.translate()==(PROOF/'collector_source.py').read_text()


@pytest.mark.parametrize('filename,old,new',[
    ('freestanding_gc_cycle_collector.py',
     '_SUBSET_CANDIDATE | _COLLECTOR_FINALIZED_ZERO | _COLLECTOR_HELD\n            ))',
     '_SUBSET_CANDIDATE | _COLLECTOR_FINALIZED_ZERO | _COLLECTOR_HELD | _COLLECTOR_WEAK_CANDIDATE\n            ))'),
    ('freestanding_gc_cycle_slots.py',
     'store_i32(node, 16, load_i32(node, 16) | _GC0_REACHABLE)\n    # Iterative,',
     'store_i32(node, 16, load_i32(node, 16) | _GC0_REACHABLE | 16)\n    # Iterative,'),
])
def test_reached_source_rejects_changed_reset_or_mark(tmp_path,filename,old,new):
    for name in {name for name,_ in extract.SOURCES}:
        text=(Path(extract.RUNTIME)/name).read_text()
        if name==filename:
            assert text.count(old)==1
            text=text.replace(old,new)
        (tmp_path/name).write_text(text)
    try:
        translated=extract.translate(tmp_path)
    except extract.Unsupported:
        return
    assert translated!=(PROOF/'collector_source.py').read_text()


def test_independent_reached(tmp_path):
    module='gc_weak_reachable_roster'
    cert=tmp_path/(module+'.cert')
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(cert),str(PROOF/(module+'.py'))],
                [sys.executable,'-m','pcc.proof.recheck',str(cert)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=3600)
        assert result.returncode==0,(result.stdout,result.stderr)
