"""Actual first-publication bodies and source-bound ownership proof."""
import ast
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_module_class_cache as extract

PROOF=Path(extract.__file__).parent

def test_source():
    assert extract.translate()==(PROOF/"module_class_cache_source.py").read_text()

def test_independent(tmp_path):
    cert=tmp_path/"module-class.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(cert),
                    str(PROOF/"module_class_cache.py")],check=True,timeout=240)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(cert)],check=True,timeout=240)

@pytest.mark.parametrize("case",["winner","loser","already","allocation_failure","list_failure"])
def test_actual_first_publication(case):
    first,candidate=object(),object()
    flags={first:1,candidate:0}
    refs={first:1,candidate:1}
    published=[first if case=="already" else None]
    roots=[]
    def alloc(*_):
        assert not published[0]
        return None if case=="allocation_failure" else candidate
    def enter(_,slot):
        assert slot[0] is candidate
        roots.append(slot)
        if case=="loser":
            published[0]=first
    graph=[]
    def graph_enter():
        graph.append(True)
    def graph_leave():
        assert graph.pop()
    def publish(obj):
        assert graph and obj is candidate and roots[0][0] is candidate and not flags[obj]
        if case=="list_failure":return -1
        flags[obj]=1
        return 0
    def release_store(slot,off,bits,order):
        assert graph and slot=="cache" and off==0 and order=="release"
        assert not published[0] and bits==id(candidate) and flags[candidate]
        published[0]=candidate
    def drop(slot,value):
        assert value is None
        if slot[0] is not None:
            assert not flags[slot[0]]
            refs[slot[0]]-=1
        slot[0]=None
    def leave(slot):
        assert slot[0] is None and roots.pop() is slot
    def load(slot,off,order):
        assert slot=="cache" and off==0 and order=="acquire"
        return 0 if published[0] is None else id(published[0])
    ns=dict(global_addr=lambda name:"cache" if name==extract.SYMBOL else name,
            atomic_load_i64=load,int_to_ptr={0:None,id(first):first,id(candidate):candidate}.get,
            ptr_to_int=id,ptr_is_null=lambda p:p is None,
            pcc_class_new_cache_candidate=alloc,cstr=lambda s:s,null=lambda:None,
            stack_alloc=lambda size:[None],store_ptr=lambda s,off,v:s.__setitem__(off,v),
            load_ptr=lambda s,off:s[off],pcc_gc_frame_enter=enter,pcc_gc_frame_leave=leave,
            atomic_store_i64=release_store,pcc_class_publish_cache_candidate=publish,pcc_py_gc_minor_graph_lock=graph_enter,pcc_py_gc_minor_graph_unlock=graph_leave,_raise_no_memory=lambda:None,pcc_gc_store_root=drop,
            PYOBJECTHEADER_FLAGS_OFFSET=12,PY_FLAG_IMMORTAL=1,
            c_abi_export=lambda _:lambda f:f)
    tree=ast.parse((extract.ROOT/"py_compiled_module_runtime.py").read_text())
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in (
              "_module_class_publish","pcc_runtime_module_class")]
    exec(compile(ast.Module(body=nodes,type_ignores=[]),"actual_module_class","exec"),ns)
    got=ns["pcc_runtime_module_class"]()
    assert not roots and not graph
    if case=="winner":
        assert got is candidate and published[0] is candidate and flags[candidate] and refs[candidate]==1
    elif case=="loser":
        assert got is first and published[0] is first and not flags[candidate] and refs[candidate]==0
    elif case=="already":
        assert got is first and flags[first] and refs[first]==1
    else:
        assert got is None and published[0] is None
        if case=="list_failure":assert refs[candidate]==0 and not flags[candidate]

@pytest.mark.parametrize("file,old,new",[
    ("py_compiled_module_runtime.py",'atomic_store_i64(cache, 0, ptr_to_int(cls), "release")','atomic_store_i64(cache, 0, ptr_to_int(cls), "relaxed")'),
    ("py_compiled_module_runtime.py","pcc_class_publish_cache_candidate(cls) != 0","False"),
    ("py_compiled_module_runtime.py","pcc_gc_store_root(candidate_slot, null())","store_ptr(candidate_slot, 0, null())"),
    ("py_class.py",'int_to_ptr(atomic_load_i64(global_addr("pcc_runtime_module_class_cache"), 0, "acquire"))',
                  'global_load_ptr("pcc_runtime_module_class_cache")'),
])
def test_reject_unsynchronized_source(tmp_path,file,old,new):
    for path in extract.ROOT.glob("*.py"):
        source=path.read_text()
        if path.name==file:
            assert old in source
            source=source.replace(old,new,1)
        (tmp_path/path.name).write_text(source)
    with pytest.raises(ValueError):
        extract.translate(tmp_path)
