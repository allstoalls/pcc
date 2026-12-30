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

@pytest.mark.parametrize("case",["winner","loser","already","allocation_failure"])
def test_actual_first_publication(case):
    first,candidate=object(),object()
    flags={first:1,candidate:1}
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
    def cas(slot,off,expected,bits,order,fail):
        assert slot=="cache" and off==expected==0
        assert order=="acq_rel" and fail=="acquire"
        assert roots and flags[candidate]==1
        previous=published[0]
        if previous is None:
            published[0]=candidate
        return 0 if previous is None else id(previous)
    def clear_flag(op,obj,off,mask,order):
        assert op=="and" and obj is candidate and roots[0][0] is candidate
        flags[obj]&=mask
    def drop(slot,value):
        assert value is None and not flags[slot[0]]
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
            py_class_new_builtin=alloc,cstr=lambda s:s,null=lambda:None,
            stack_alloc=lambda size:[None],store_ptr=lambda s,off,v:s.__setitem__(off,v),
            load_ptr=lambda s,off:s[off],pcc_gc_frame_enter=enter,pcc_gc_frame_leave=leave,
            atomic_cas_i64=cas,atomic_rmw_i32=clear_flag,pcc_gc_store_root=drop,
            PYOBJECTHEADER_FLAGS_OFFSET=12,PY_FLAG_IMMORTAL=1,
            c_abi_export=lambda _:lambda f:f)
    tree=ast.parse((extract.ROOT/"py_compiled_module_runtime.py").read_text())
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in (
              "_module_class_publish","pcc_runtime_module_class")]
    exec(compile(ast.Module(body=nodes,type_ignores=[]),"actual_module_class","exec"),ns)
    got=ns["pcc_runtime_module_class"]()
    assert not roots
    if case=="winner":
        assert got is candidate and published[0] is candidate and flags[candidate] and refs[candidate]==1
    elif case=="loser":
        assert got is first and published[0] is first and not flags[candidate] and refs[candidate]==0
    elif case=="already":
        assert got is first and flags[first] and refs[first]==1
    else:
        assert got is None and published[0] is None

@pytest.mark.parametrize("file,old,new",[
    ("py_compiled_module_runtime.py",'"acq_rel", "acquire"','"relaxed", "acquire"'),
    ("py_compiled_module_runtime.py","~PY_FLAG_IMMORTAL","PY_FLAG_IMMORTAL"),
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
