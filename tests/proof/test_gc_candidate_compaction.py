"""The actual export filter's in-place write order and proof."""
import ast
import hashlib
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized
from tests.python.runtime_body_model import load_functions

PROOF=Path(extract.__file__).parent
SOURCE=Path(extract.RUNTIME)/"freestanding_gc_cycle_collector.py"


def test_actual_initial_filter_source():
    # Earlier buffer/view proof pins this exact compaction body too.
    tree=ast.parse(SOURCE.read_text())
    fn=function(tree,"_filter_exported_views")
    assert hashlib.sha256(normalized(fn).encode()).hexdigest()=="09af69bfe8cc962fb33e22d255d4df67fe2c64fb44d62e1d4f988554b25d50eb"


def test_actual_in_place_filter_keeps_order_without_overwriting_unread():
    for changed in (0,1):
        rows=[10,20,30,40,50,60]
        reads=[];writes=[]
        def read(_base,offset):
            reads.append(offset//8)
            return rows[offset//8]
        def write(_base,offset,node):
            position=offset//8
            assert position<=reads[-1]
            writes.append(position)
            rows[position]=node
        env=dict(_retain_external_buffer_views=lambda:changed,load_ptr=read,store_ptr=write,
                 load_i32=lambda node,_:1 if node in (20,40,60) else 0,_SUBSET_REACHABLE=1)
        load_functions(SOURCE,{"_filter_exported_views"},env)
        count=env["_filter_exported_views"](1000,len(rows))
        if changed:
            assert rows[:count]==[10,30,50] and count==3
            assert reads==list(range(6)) and writes==list(range(3))
        else:
            assert rows==[10,20,30,40,50,60] and count==6
            assert not reads and not writes


def test_independent_candidate_compaction(tmp_path):
    cert=tmp_path/"candidate-compaction.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_physical_candidate_compaction.py"),str(PROOF/"gc_candidate_filter_to_callback.py"),str(PROOF/"gc_candidate_filter_verdict.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)


def test_actual_filter_row_cost_controls():
    for n in (0,1,32,128):
        for mode in ("none","all","alternating"):
            original=list(range(1,n+1))
            rows=original[:]
            reads=[];checks=[];writes=[]
            def live(node):
                return mode=="all" or (mode=="alternating" and node%2==0)
            def read(_base,offset):
                reads.append(offset//8)
                return rows[offset//8]
            def check(node,_):
                checks.append(node)
                return int(live(node))
            def store(_base,offset,node):
                writes.append(offset//8)
                rows[offset//8]=node
            env=dict(_retain_external_buffer_views=lambda:1,load_ptr=read,store_ptr=store,
                     load_i32=check,_SUBSET_REACHABLE=1)
            load_functions(SOURCE,{"_filter_exported_views"},env)
            count=env["_filter_exported_views"](1000,n)
            expected=[node for node in original if not live(node)]
            assert rows[:count]==expected
            assert len(reads)==len(checks)==n and len(writes)==count<=n
