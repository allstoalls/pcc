"""Check actual cache visibility order and the continuation Frames proof."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract_continuation_root_cache as extract
from tests.python.test_continuation_root_node_cache import ContinuationState, FRAME_MAP, SLOTS, ROOT_COUNT

PROOF=Path(extract.__file__).parent


def test_actual_continuation_root_projection():
    assert extract.translate()==(PROOF/"continuation_root_cache_source.py").read_text()


def test_actual_cache_map_last_insertion_and_first_withdrawal():
    state=ContinuationState()
    rootmap=state.frame_map(2)
    node=state.register(rootmap,0x20000)
    changes=[]
    def store(p,o,v):
        state.store(p,o,v)
        if p==node and o in (FRAME_MAP,SLOTS,ROOT_COUNT):
            changes.append((o,state.read(node,FRAME_MAP),state.read(node,SLOTS),state.read(node,ROOT_COUNT)))
    state.ns.update(store_ptr=store,store_i64=store,store_i32=store)
    state.unregister(node)
    assert [row[0] for row in changes]==[FRAME_MAP,SLOTS,ROOT_COUNT]
    assert all(row[1]==0 for row in changes)
    changes.clear()
    assert state.register(rootmap,0x20100)==node
    assert [row[0] for row in changes]==[SLOTS,ROOT_COUNT,FRAME_MAP]
    assert all(row[1]==0 for row in changes[:-1])
    assert changes[-1]==(FRAME_MAP,rootmap,0x20100,2)


def test_independent_continuation_root_roster(tmp_path):
    cert=tmp_path/"continuation-root-roster.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"continuation_root_cache.py"),str(PROOF/"continuation_root_roster.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
