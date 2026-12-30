"""Source-bound private namespace publication and deterministic first-race models."""
import ast
from pathlib import Path
import subprocess
import sys
import pytest

from pcc.proof import extract_module_registry as extract

PROOF=Path(extract.__file__).parent

def test_source():
    assert extract.translate()==(PROOF/"module_registry_source.py").read_text()

def test_independent(tmp_path):
    cert=tmp_path/"registry.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(cert),
                    str(PROOF/"module_registry.py")],check=True,timeout=240)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(cert)],check=True,timeout=240)

def load(names,ns):
    t=ast.parse((extract.ROOT/"py_module_attrs_runtime.py").read_text())
    nodes=[n for n in t.body if isinstance(n,ast.FunctionDef) and n.name in names]
    assert len(nodes)==len(names)
    exec(compile(ast.Module(body=nodes,type_ignores=[]),"registry.py","exec"),ns)

@pytest.mark.parametrize("case",["winner","loses_during_lock","root_failure","already","no_create"])
def test_cache_one_registered_owner(case):
    fresh,first=object(),object()
    values={1:fresh,2:first,0:None}
    words={"pcc_module_attrs_cache":2 if case=="already" else 0,
           "pcc_module_attrs_root_handle":object() if case=="already" else None}
    refs={fresh:0,first:1}
    held=[]
    events=[]
    error=[]
    def alloc(): refs[fresh]=1;return fresh
    def lock(_):
        held.append(True)
        if case=="loses_during_lock":
            words["pcc_module_attrs_cache"]=2
            words["pcc_module_attrs_root_handle"]=object()
        return 0
    def unlock(_): held.pop();return 0
    def register(slot):
        assert held and words[slot]==0
        events.append("register")
        return None if case=="root_failure" else object()
    def publish(slot,off,bits,order):
        assert held and order=="release" and words["pcc_module_attrs_root_handle"] is not None
        assert words[slot]==0
        words[slot]=bits;events.append("publish")
    def finish(frame):
        assert not held
        if frame[8] is fresh:
            refs[fresh]-=1
            events.append("drop")
        return None
    ns=dict(_SM_COUNT=6,_SM_VALUE=1,C_POINTER_SIZE=8,global_addr=lambda x:x,
            atomic_load_i64=lambda slot,*_:words[slot],int_to_ptr=values.get,
            ptr_to_int=lambda v:1 if v is fresh else 2,ptr_is_null=lambda p:p is None,
            stack_alloc=lambda n:{i:None for i in range(0,n,8)},memset=lambda *_:None,
            pcc_gc_frame_enter=lambda *_:None, ptr_add=lambda frame,off:(frame,off),
            store_ptr=lambda p,off,v:p[0].__setitem__(p[1]+off,v),
            load_ptr=lambda p,off:p[0][p[1]+off],
            py_dict_new=alloc,_module_attrs_mutex=lambda:1,pcc_mutex_lock=lock,pcc_mutex_unlock=unlock,
            global_load_ptr=lambda s:words[s],global_store_ptr=lambda s,v:words.__setitem__(s,v),
            pcc_gc_scheduler_root_register_handle=register,atomic_store_i64=publish,
            null=lambda:None,py_err_occurred=lambda:int(bool(error)),cstr=lambda s:s,
            py_exc_new=lambda kind,msg:msg,py_raise_owned=error.append,_sys_modules_finish=finish)
    load({"_module_cache"},ns)
    got=ns["_module_cache"](0 if case=="no_create" else 1)
    if case=="winner":
        assert got is fresh and events==["register","publish"] and refs[fresh]==1
    elif case=="loses_during_lock":
        assert got is first and events==["drop"] and refs[fresh]==0
    elif case=="root_failure":
        assert got is None and events==["register","drop"] and refs[fresh]==0 and words["pcc_module_attrs_cache"]==0
    elif case=="already":
        assert got is first and events==[]
    else:
        assert got is None and events==[]

@pytest.mark.parametrize("competing",[False,True])
def test_namespace_first_setdefault_keeps_winner(competing):
    cache,key,fresh,first=object(),object(),object(),object()
    refs={cache:1,key:0,fresh:0,first:1}
    selected=[]
    def retain(v): refs[v]+=1
    def release(v): refs[v]-=1
    def get(p): return p[0][p[1]]
    def put(p,v): p[0][p[1]]=v
    def finish(frame):
        result=frame[32]
        for k,v in frame.items():
            if k!=32 and v is not None:release(v)
        return result
    def setdefault(c,k,v,out):
        assert get(c) is cache and get(k) is key and get(v) is fresh
        # The competitor's published dictionary is the permanent owner.
        if not competing: retain(fresh)
        winner=first if competing else fresh
        retain(winner);put(out,winner)
        selected.append(winner);return 0
    def new(): refs[fresh]=1;return fresh
    def name_key(_): refs[key]=1;return key
    def root_store(slot,v): retain(v);put(slot,v)
    ns=dict(_SM_COUNT=6,_SM_CACHE=5,_SM_KEY=0,_SM_VALUE=1,_SM_OUTPUT=4,C_POINTER_SIZE=8,
            stack_alloc=lambda n:{i:None for i in range(0,n,8)},memset=lambda *_:None,
            pcc_gc_frame_enter=lambda *_:None,global_addr=lambda x:x,
            ptr_add=lambda f,off:(f,off),store_ptr=lambda p,off,v:put(p,v),
            load_ptr=lambda p,off:get(p),ptr_is_null=lambda p:p is None,
            pcc_gc_store_root=root_store,_module_name_key=name_key,py_dict_new=new,
            py_dict_setdefault_slots=setdefault,_sys_modules_finish=finish,
            _module_find=lambda _:None,_module_cache=lambda _:cache,
            py_err_occurred=lambda:0,py_decref=release,null=lambda:None)
    load({"_module_insert","_module_ensure"},ns)
    winner=ns["_module_ensure"]("mod")
    assert winner is (first if competing else fresh) and selected==[winner]
    assert refs[winner]==1 and refs[cache]==1 and refs[key]==0
    assert refs[fresh]==(0 if competing else 1)

@pytest.mark.parametrize("before,after",[
    ('atomic_store_i64(slot, 0, bits, "release")','global_store_ptr("pcc_module_attrs_cache", load_ptr(fresh, 0))'),
    ('store_ptr(fresh, 0, null())','pass'),
    ('handle = pcc_gc_scheduler_root_register_handle(slot)','handle = null()'),
    ('status: int = py_dict_setdefault_slots(cache_slot, key_slot, value_slot, result_slot)','status: int = 0'),
    ('previous: int = atomic_cas_i64(entry, _NAME_CACHE_MODULE * C_POINTER_SIZE,','previous: int = atomic_cas_i64(entry, _NAME_CACHE_KEY * C_POINTER_SIZE,'),
])
def test_source_drift(tmp_path,before,after):
    file="py_module_attrs_runtime.py"
    for p in extract.ROOT.glob("*.py"):
        if p.name!=file:(tmp_path/p.name).symlink_to(p)
    text=(extract.ROOT/file).read_text()
    begin=text.index("def _module_cache(")
    head,tail=text[:begin],text[begin:]
    assert before in tail
    (tmp_path/file).write_text(head+tail.replace(before,after,1))
    with pytest.raises(ValueError,match="module registry"):
        extract.translate(tmp_path)
