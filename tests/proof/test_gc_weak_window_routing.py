"""Source gate for actual weak window routing and identity-retarget branch."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_weak_window_routing as extract

PROOF=Path(extract.__file__).parent


def test_window_routing_source():
    assert extract.translate()==(PROOF/'gc_weak_window_routing_source.py').read_text()


@pytest.mark.parametrize('old,new', [
    ('resolved = target','resolved = null()'),
    ('        _link_late(wr)\n    else:\n        _link_main(wr)','        _link_main(wr)\n    else:\n        _link_late(wr)'),
])
def test_window_routing_rejects_remap_or_main_insertion(tmp_path,old,new):
    source=(extract.ROOT/'py_weakref.py').read_text()
    assert source.count(old)==1
    (tmp_path/'py_weakref.py').write_text(source.replace(old,new))
    with pytest.raises(ValueError,match='changed weak window route'):
        extract.translate(tmp_path)


def test_independent_weak_window_absence(tmp_path):
    certificate=tmp_path/'weak-window-absence.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(certificate),str(PROOF/'gc_weak_window_main_absence.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(certificate)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=2400)
        assert result.returncode==0,(result.stdout,result.stderr)
