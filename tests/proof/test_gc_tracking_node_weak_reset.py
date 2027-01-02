"""Actual successful tracked-node reset source and rejecting stale-bit control."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_tracking_node_weak_reset as extract

PROOF=Path(extract.__file__).parent


def test_tracking_node_weak_reset_source():
    assert extract.translate()==(PROOF/'gc_tracking_node_weak_reset_source.py').read_text()


@pytest.mark.parametrize('old,new',[
    ('store_i64(node, _NODE_GC_REFS, 0)\n    store_i32(node, _NODE_REACHABLE, 0)',
     'store_i64(node, _NODE_GC_REFS, 0)\n    store_i32(node, _NODE_REACHABLE, 16)'),
    ('store_i64(node, _NODE_GC_REFS, 0)\n        store_i32(node, _NODE_REACHABLE, 0)',
     'store_i64(node, _NODE_GC_REFS, 0)\n        store_i32(node, _NODE_REACHABLE, 16)'),
])
def test_tracking_node_weak_reset_rejects_stale_bit(tmp_path,old,new):
    name='freestanding_gc_tracking.py'
    source=(extract.ROOT/name).read_text()
    assert source.count(old)==1
    (tmp_path/name).write_text(source.replace(old,new))
    with pytest.raises(ValueError,match='changed tracked node weak reset source'):
        extract.translate(tmp_path)


def test_independent_tracking_node_weak_reset(tmp_path):
    cert=tmp_path/'tracking-node-weak-reset.cert'
    for cmd in ([sys.executable,'-m','pcc.proof','export',str(cert),str(PROOF/'gc_tracking_node_weak_reset.py')],
                [sys.executable,'-m','pcc.proof.recheck',str(cert)]):
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=3600)
        assert result.returncode==0,(result.stdout,result.stderr)
