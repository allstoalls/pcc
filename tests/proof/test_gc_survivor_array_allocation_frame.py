"""Actual post-clear survivor-array allocation and new raw word frames."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_survivor_array_allocation as extract

PROOF=Path(extract.__file__).parent


def test_survivor_allocation_source():
    assert extract.translate()==(PROOF/'gc_survivor_array_allocation_source.py').read_text()


@pytest.mark.parametrize('old,new,reason',[
    ('survivors = malloc((count + 1) * 8)','survivors = malloc(count * 8)','size/allocation'),
    ('if ptr_is_null(survivors) != 0:\n        pcc_platform_abort()','if ptr_is_null(survivors) != 0:\n        return 0','failure/marker setup'),
])
def test_survivor_allocation_rejects_changed_source(tmp_path,old,new,reason):
    source=(extract.ROOT/'freestanding_gc_cycle_collector.py').read_text()
    assert source.count(old)==1
    (tmp_path/'freestanding_gc_cycle_collector.py').write_text(source.replace(old,new))
    with pytest.raises(ValueError,match=reason):
        extract.translate(tmp_path)


def test_independent_survivor_allocation_frame(tmp_path):
    certificate=tmp_path/'survivor-array-allocation.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),str(PROOF/'gc_survivor_array_allocation_frame.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=2400)
        assert result.returncode==0,(result.stdout,result.stderr)
