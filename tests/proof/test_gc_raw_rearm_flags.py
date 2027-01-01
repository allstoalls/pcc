"""The raw helper has stricter bit resetting than the inline final loop."""
import ast
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from tests.python.runtime_body_model import load_functions

PROOF=Path(extract.__file__).parent
SOURCE=Path(extract.RUNTIME)/"freestanding_gc_cycle_collector.py"


def test_raw_rearm_actual_flag_truth_table():
    tree=ast.parse(SOURCE.read_text())
    body=ast.unparse(function(tree,"_rearm_raw_weak_candidates"))
    assert "flags: i64 = load_i32(node, 16) & ~_COLLECTOR_WEAK_CANDIDATE" in body
    assert "flags = flags | _COLLECTOR_WEAK_CANDIDATE" in body
    for name,value in (("_SUBSET_REACHABLE",1),("_COLLECTOR_WEAK_CANDIDATE",16)):
        assert any(isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets) and ast.literal_eval(n.value)==value for n in tree.body)
    for flags in range(128):
        mem={(100,0):1000,(100,8):0,(100,16):2000,(1000,0):4000,(1000,16):flags,(2000,0):0,(2000,16):127}
        writes=[]
        def store(p,o,v):
            writes.append((p,o,v));mem[p,o]=v
        env=dict(load_ptr=lambda p,o:mem[p,o],load_i32=lambda p,o:mem[p,o],
                 store_i32=store,ptr_is_null=lambda p:int(p==0),
                 _SUBSET_REACHABLE=1,_COLLECTOR_WEAK_CANDIDATE=16)
        load_functions(SOURCE,{"_rearm_raw_weak_candidates"},env,local_helpers=False)
        env["_rearm_raw_weak_candidates"](100,3)
        expected=(flags & ~16)|(16 if flags&1==0 else 0)
        assert writes==[(1000,16,expected)] and mem[2000,16]==127


def test_independent_raw_rearm_flags(tmp_path):
    cert=tmp_path/"raw-rearm-flags.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_raw_rearm_flags.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=600)
        assert result.returncode==0,(result.stdout,result.stderr)
