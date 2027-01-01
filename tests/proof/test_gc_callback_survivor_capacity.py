"""Bound the actual post-revalidation survivor append by its record count."""
import ast
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_callback_hold_ownership as source
from tests.python.runtime_body_model import load_functions
from pcc.proof.extract_primary_side_index import function

PROOF=Path(source.__file__).parent


def test_actual_survivor_loops_and_revalidation():
    assert source.translate()==(PROOF/"callback_hold_ownership_source.py").read_text()
    tree=ast.parse(source.SOURCE.read_text())
    collect=function(tree,"_collect")
    body=ast.unparse(collect)
    assert "survivors = malloc((count + 1) * 8)" in body
    assert body.count("store_ptr(survivors, survivor_count * 8, load_ptr(node, 0))")==1
    assert body.count("survivor_count = _append_dropped_holds(callback_holds, count, survivors, survivor_count)")==1
    revalidate=ast.unparse(function(tree,"_revalidate_callback_holds"))
    assert "store_ptr(unreachable, i * 8, null())" in revalidate
    assert "_CALLBACK_DROPPED" in revalidate


def test_actual_append_rows_capacity_and_order():
    for n in (0,1,32,128):
        for distribution in ("all_survive","all_drop","alternating","mixed"):
            def outcome(i):
                if distribution=="all_survive":return "survive"
                if distribution=="all_drop":return "drop"
                if distribution=="alternating":return ("survive","drop")[i%2]
                return ("survive","drop","consumed","empty")[i%4]
            rows=[outcome(i) for i in range(n)]
            values=[i+100 for i in range(n)]
            written=[values[i] for i in range(n) if rows[i]=="survive"]
            original=written[:]
            def load_i64(p,off):
                assert off==8
                return 2 if rows[(p-1000)//16]=="drop" else 0
            def load_ptr(p,off):
                assert off==0
                return values[(p-1000)//16]
            def store(_base,off,val):
                assert off==len(written)*8 and off<(n+1)*8
                written.append(val)
            env=dict(ptr_is_null=lambda p:not p,ptr_add=lambda p,off:p+off,load_i64=load_i64,
                load_ptr=load_ptr,store_ptr=store,free=lambda _:None,_CALLBACK_RECORD_BYTES=16,
                _CALLBACK_STATE=8,_CALLBACK_OBJECT=0,_CALLBACK_DROPPED=2)
            load_functions(source.SOURCE,{"_append_dropped_holds"},env)
            count=env["_append_dropped_holds"](1000,n,2000,len(written))
            assert written==original+[values[i] for i in range(n) if rows[i]=="drop"]
            assert count==len(written)<=n


def test_independent_survivor_capacity(tmp_path):
    cert=tmp_path/"survivor-capacity.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_callback_survivor_capacity.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
