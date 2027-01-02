"""Physical early/late roster query uses the actual translated arming loops."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract, extract_raw_weak_rearm as raw

PROOF=Path(extract.__file__).parent
COLLECTOR='freestanding_gc_cycle_collector.py'


def test_roster_translated_loops():
    assert extract.translate_disposal()==(PROOF/'collector_disposal_source.py').read_text()
    assert raw.translate()==(PROOF/'raw_weak_rearm_source.py').read_text()


@pytest.mark.parametrize('old,new',[
    ('store_i32(node, 16, load_i32(node, 16) | _COLLECTOR_WEAK_CANDIDATE)\n        i = i + 1\n    # Hold every member',
     'store_i32(node, 16, load_i32(node, 16) & ~_COLLECTOR_WEAK_CANDIDATE)\n        i = i + 1\n    # Hold every member'),
    ('store_i32(node, 16, load_i32(node, 16) | _COLLECTOR_HELD)\n            if load_i32(obj, 8)',
     'store_i32(node, 16, load_i32(node, 16) & ~_COLLECTOR_WEAK_CANDIDATE)\n            if load_i32(obj, 8)'),
    ('and (load_i32(node, 16) & _SUBSET_REACHABLE) == 0\n            ):\n                store_i32(node, 16, load_i32(node, 16) | _COLLECTOR_WEAK_CANDIDATE)',
     'and (load_i32(node, 16) & _SUBSET_REACHABLE) != 0\n            ):\n                store_i32(node, 16, load_i32(node, 16) | _COLLECTOR_WEAK_CANDIDATE)'),
])
def test_roster_changed_inline_translation(tmp_path,old,new):
    inputs={name for name,_ in (*extract.SOURCES,*extract.DISPOSAL)}
    for name in inputs:
        text=(Path(extract.RUNTIME)/name).read_text()
        if name==COLLECTOR:
            assert text.count(old)==1
            text=text.replace(old,new)
        (tmp_path/name).write_text(text)
    # Unsupported source is rejected; a supported changed loop must produce
    # different source terms rather than reusing the old proof input.
    try:
        translated=extract.translate_disposal(tmp_path)
    except extract.Unsupported:
        return
    assert translated!=(PROOF/'collector_disposal_source.py').read_text()


def test_roster_changed_raw_translation(tmp_path):
    text=(Path(raw.ROOT)/COLLECTOR).read_text()
    old='flags: i64 = load_i32(node, 16) & ~_COLLECTOR_WEAK_CANDIDATE'
    assert text.count(old)==1
    (tmp_path/COLLECTOR).write_text(text.replace(old,'flags: i64 = load_i32(node, 16) | _COLLECTOR_WEAK_CANDIDATE'))
    assert raw.translate(tmp_path)!=(PROOF/'raw_weak_rearm_source.py').read_text()


def test_independent_weak_candidate_roster(tmp_path):
    cert=tmp_path/'weak-candidate-roster.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(cert),str(PROOF/'gc_weak_candidate_roster.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(cert)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=3600)
        assert result.returncode==0,(result.stdout,result.stderr)
