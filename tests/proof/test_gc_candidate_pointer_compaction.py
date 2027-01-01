"""Exact pointer values survive the actual filter before hold acquisition."""
import ast
import hashlib
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract
from pcc.proof.extract_root_transfer import normalized
from pcc.proof.extract_primary_side_index import function
from tests.python.runtime_body_model import load_functions

PROOF=Path(extract.__file__).parent
SOURCE=Path(extract.RUNTIME)/"freestanding_gc_cycle_collector.py"


def test_actual_filter_copies_complete_pointer_word():
    tree=ast.parse(SOURCE.read_text())
    assert hashlib.sha256(normalized(function(tree,"_filter_exported_views")).encode()).hexdigest()=="09af69bfe8cc962fb33e22d255d4df67fe2c64fb44d62e1d4f988554b25d50eb"
    collect=ast.unparse(function(tree,"_collect"))
    assert collect.index("count = _filter_exported_views(unreachable, count)") < collect.index("py_incref(obj)")
    assert collect.index("py_incref(obj)") < collect.index("store_i32(node, 16, load_i32(node, 16) | _COLLECTOR_HELD)")
    for n in (0,1,32,128):
        pointers=[(1000+40*i,0) for i in range(n)]
        rows=pointers[:]
        retained={p for i,p in enumerate(pointers) if i%3==0}
        def read(_base,off):return rows[off//8]
        def store(_base,off,value):rows[off//8]=value
        env=dict(_retain_external_buffer_views=lambda:1,load_ptr=read,store_ptr=store,
            load_i32=lambda node,_:int(node not in retained),_SUBSET_REACHABLE=1)
        load_functions(SOURCE,{"_filter_exported_views"},env)
        count=env["_filter_exported_views"](1000,n)
        expected=[p for p in pointers if p in retained]
        assert rows[:count]==expected


def test_independent_pointer_compaction(tmp_path):
    cert=tmp_path/"pointer-compaction.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_candidate_pointer_compaction.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
