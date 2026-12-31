"""Check actual field-store paths and the newly synchronized payload writers."""
import ast
from pathlib import Path
import subprocess
import sys
import pytest

from pcc.proof import extract_instance_payload_publication as extract
from pcc.proof.instance_payload_publication_source import writer_route, uses_stripe
from pcc.runtime.py import py_abi_constants as abi

PROOF=Path(extract.__file__).parent

def test_current():
    assert extract.translate()==(PROOF/"instance_payload_publication_source.py").read_text()

@pytest.mark.parametrize("fast",[False,True])
@pytest.mark.parametrize("alias",[False,True])
def test_actual_writer_uses_stripe_and_finishes_outside(fast,alias):
    tree=ast.parse((extract.ROOT/"py_obj.py").read_text())
    ns={n:getattr(abi,n) for n in dir(abi) if n.startswith("PY_") or n.startswith("PYOBJECTHEADER_")}
    old={0:1,8:5,12:0}
    new=old if alias else {0:1,8:5,12:0}
    slot={0:old}
    owner=object()
    events=[]
    locked=[]
    def lock(o):
        assert o is owner and not locked
        events.append("lock");locked.append(o)
    def unlock(o):
        assert o is owner and locked==[o]
        events.append("unlock");locked.pop()
    def store(ptr,off,val):
        if ptr is slot:
            assert locked==[owner]
            events.append("publish")
        ptr[off]=val
    def retain(o):
        o[0]+=1;events.append("retain")
    def release(o):
        assert not locked
        o[0]-=1;events.append("release")
    def rmw(op,o,off,val,order):
        assert op=="add" and val==1
        before=o[off];retain(o);return before
    def cas(o,off,expected,desired,success,failure):
        assert not locked
        before=o[off]
        if before==expected:
            o[off]=desired;events.append("release")
        return before
    def prep_inc(value,plan):
        retain(value);plan[0]=value;plan[48]=0
    # The actual plan stores the old prepared owner at byte 56. The model
    # pointer is a dictionary of plan offsets (we need only that deferred owner).
    pending=[]
    def prep_dec(value,plan_part):
        assert locked
        pending.append(value)
    def finish_dec(plan_part):
        release(pending.pop())
    def plan_init(plan,owner,backend):
        plan[124]=0
    ns.update({
        "c_abi_export":lambda name:lambda fn:fn,
        "i64":int,"is_tagged_int":lambda p:0,"ptr_is_null":lambda p:int(p is None),
        "pcc_gc_counts_alone":lambda:0,"pcc_gc_store_alone":lambda *_:pytest.fail("sole store executed"),
        "_fields_lock_themselves":lambda:1,"_gc0_owner_fast_path":lambda:int(fast),
        "load_i32":lambda o,off:o[off] if isinstance(o,dict) else 1,
        "load_i64":lambda o,off:o[off],"load_ptr":lambda o,off:o[off],
        "atomic_load_i64":lambda o,off,order:o[off],"store_i32":store,"store_ptr":store,
        "atomic_rmw_i64":rmw,"atomic_cas_i64":cas,
        "py_incref":retain,"py_decref":release,"pcc_container_lock":lock,"pcc_container_unlock":unlock,
        "pcc_py_gc_minor_graph_lock_for":lambda *_:pytest.fail("wrong lock"),
        "pcc_py_gc_minor_graph_unlock":lambda:pytest.fail("wrong unlock"),
        "global_addr":lambda n:n,"stack_alloc":lambda n:{},
        "pcc_gc_store_ptr_plan_init":plan_init,"ptr_add":lambda plan,offset:(plan,offset),
        "_py_incref_prepare":prep_inc,"_py_decref_prepare":prep_dec,
        "_py_incref_finish":lambda plan:None,"_py_decref_finish":finish_dec,
        "null":lambda:None,
    })
    names={"pcc_gc_store_field_ptr","_pcc_gc_store_plan_commit_locked","_pcc_gc_store_plan_finish",
           "pcc_gc_store_ptr_plan_commit_locked","pcc_gc_store_ptr_plan_finish"}
    selected=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
    exec(compile(ast.Module(body=selected,type_ignores=[]),"py_obj.py","exec"),ns)
    assert uses_stripe(writer_route(False,False,True,fast))
    ns["pcc_gc_store_field_ptr"](owner,slot,new)
    assert events==(["retain","lock","publish","unlock","release"] if fast else
                    ["lock","retain","publish","unlock","release"])
    assert slot[0] is new and not locked and not pending
    assert old[0]==(1 if alias else 0) and new[0]==(1 if alias else 2)

@pytest.mark.parametrize("file,old,new",[
    ("py_class.py","pcc_gc_store_field_ptr(destination, _instance_builtin_payload_slot(destination, cls), fresh)",
                   "pcc_gc_store_ptr(destination, _instance_builtin_payload_slot(destination, cls), fresh)"),
    ("py_class.py","pcc_gc_store_field_ptr(instance, _instance_builtin_payload_slot(instance, cls), value)",
                   "pcc_gc_store_ptr(instance, _instance_builtin_payload_slot(instance, cls), value)"),
    ("py_class_builtin_types.py","pcc_gc_store_field_ptr(instance, slot, value)","pcc_gc_store_ptr(instance, slot, value)"),
    ("py_class_builtin_types.py","pcc_gc_store_field_ptr(instance, hidden_slot,","pcc_gc_store_ptr(instance, hidden_slot,"),
    ("py_class_special.py","pcc_gc_store_field_ptr(made, _instance_builtin_payload_slot(made, cls), value)",
                           "pcc_gc_store_ptr(made, _instance_builtin_payload_slot(made, cls), value)"),
    ("py_class_special.py","pcc_gc_store_field_ptr(result, slot, load_ptr(slots, _TUPLE_NEW_PAYLOAD * C_POINTER_SIZE))",
                           "pcc_gc_store_ptr(result, slot, load_ptr(slots, _TUPLE_NEW_PAYLOAD * C_POINTER_SIZE))"),
    ("py_weakref.py","pcc_gc_store_field_ptr(instance, pcc_class_instance_builtin_payload_slot(instance, cls), wr)",
                     "pcc_gc_store_ptr(instance, pcc_class_instance_builtin_payload_slot(instance, cls), wr)"),
    ("py_obj.py","displaced = load_ptr(slot, 0)\n        store_ptr(slot, 0, value)","displaced = load_ptr(slot, 0)\n        pcc_container_unlock(owner)\n        store_ptr(slot, 0, value)"),
    ("py_gc_backend.py",'store_i32(global_addr("pcc_gc_list_container_mode"), 0, 1)','store_i32(global_addr("pcc_gc_list_container_mode"), 0, 0)'),
])
def test_source_drift(tmp_path,file,old,new):
    for p in extract.ROOT.glob("*.py"):
        if p.name!=file:
            (tmp_path/p.name).symlink_to(p)
    source=(extract.ROOT/file).read_text()
    assert old in source
    (tmp_path/file).write_text(source.replace(old,new,1))
    with pytest.raises(ValueError,match="instance payload publication"):
        extract.translate(tmp_path)

def test_independent(tmp_path):
    cert=tmp_path/"payload.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(cert),
                    str(PROOF/"instance_payload_publication.py")],check=True,timeout=180)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(cert)],check=True,timeout=180)
