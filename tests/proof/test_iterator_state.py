"""Source-bound iterator field owners across publication, read and release."""
import ast
from pathlib import Path
import subprocess
import sys
import pytest

from pcc.proof import extract_iterator_state as extract
from pcc.runtime.py import py_abi_constants as abi

PROOF=Path(extract.__file__).parent

def test_source():
    assert extract.translate()==(PROOF/"iterator_state_source.py").read_text()

def test_independent(tmp_path):
    certificate=tmp_path/"iterator-state.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(certificate),
                    str(PROOF/"iterator_state.py")],check=True,timeout=240)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(certificate)],check=True,timeout=240)

def actual(name,ns):
    tree=ast.parse((extract.ROOT/"py_iter.py").read_text())
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name)
    ns.setdefault("i64",int)
    exec(compile(ast.Module(body=[fn],type_ignores=[]),"iterator.py","exec"),ns)
    return ns[name]

@pytest.mark.parametrize("case",["heap_transfer","scalar_replaces_heap","scalar_replaces_tag"])
def test_actual_field_writers(case):
    owner=object()
    new=object()
    old=object()
    field=2
    offset=abi.PYINSTANCEOBJECT_FIELDS_OFFSET+field*abi.C_POINTER_SIZE
    slot=[None if case=="heap_transfer" else old if case=="scalar_replaces_heap" else 7]
    refs={new:1,old:1 if slot[0] is old else 0}
    events=[]
    def drop(val):
        if val in refs:
            refs[val]-=1
            assert refs[val]>=0
        events.append(("release",val))
    def store(o,address,value):
        assert o is owner and address==(owner,offset)
        events.append(("publish",value))
        if value in refs: refs[value]+=1
        displaced=slot[0]
        slot[0]=value
        if displaced in refs: drop(displaced)
    ns={"C_POINTER_SIZE":abi.C_POINTER_SIZE,"PYINSTANCEOBJECT_FIELDS_OFFSET":abi.PYINSTANCEOBJECT_FIELDS_OFFSET,
        "ptr_add":lambda o,off:(o,off),"pcc_gc_store_field_ptr":store,"py_decref":drop,"tag_int":lambda n:2*n+1}
    if case=="heap_transfer":
        actual("_state_give",ns)(owner,field,new)
        assert slot[0] is new and refs[new]==1
        assert events==[("publish",new),("release",new)]
    else:
        actual("_state_set_int",ns)(owner,field,9)
        assert slot[0]==19 and refs[old]==0

@pytest.mark.parametrize("case",["null","empty","success","error"])
def test_zip_snapshot_released_on_every_exit(case):
    o,its,answer=object(),object(),object()
    refs={its:1}
    observed=[]
    def snapshot(receiver,field):
        assert receiver is o and field==0
        if case=="null": return None
        refs[its]+=1
        return its
    def release(value):
        assert value is its
        refs[its]-=1
    def iterate(receiver,owner,source,quiet):
        assert source is its and refs[its]==2
        observed.append(source)
        # A serialized field replacement can drop the field owner while
        # the caller is executing; the snapshot still owns the tuple.
        refs[its]-=1
        assert refs[its]==1
        return answer if case=="success" else None
    ns=dict(_STATE_SOURCE=0,_state_snapshot=snapshot,ptr_is_null=lambda p:int(p is None),
            null=lambda:None,py_tuple_len=lambda p:0 if case=="empty" else 2,
            py_decref=release,_iter_exhausted=lambda *_:None,cstr=lambda s:s,
            _adapter_items=iterate)
    got=actual("_zip_next",ns)(o,1)
    assert got is (answer if case=="success" else None)
    assert refs[its]==(0 if observed else 1)

@pytest.mark.parametrize("file,before,after",[
    ("py_iter.py","pcc_gc_store_field_ptr(o, ptr_add(o, PYINSTANCEOBJECT_FIELDS_OFFSET + field * C_POINTER_SIZE), value)","pcc_gc_store_ptr(o, ptr_add(o, PYINSTANCEOBJECT_FIELDS_OFFSET + field * C_POINTER_SIZE), value)"),
    ("py_iter.py","pcc_gc_store_field_ptr(o, ptr_add(o, PYINSTANCEOBJECT_FIELDS_OFFSET + field * C_POINTER_SIZE), tag_int(value))","store_ptr(o, PYINSTANCEOBJECT_FIELDS_OFFSET + field * C_POINTER_SIZE, tag_int(value))"),
    ("py_iter.py","its = _state_snapshot(o, _STATE_SOURCE)","its = _state_word(o, _STATE_SOURCE)"),
    ("py_iter.py","    py_decref(its)\n    return 2","    pass\n    return 2"),
    ("py_iter.py","    item = _adapter_step(it)\n    py_decref(it)\n    if ptr_is_null(item)","    item = _adapter_step(it)\n    if ptr_is_null(item)"),
    ("py_iter.py","place: int = untag_int(word)","place: int = _type_of(word)"),
])
def test_source_drift(tmp_path,file,before,after):
    for path in extract.ROOT.glob("*.py"):
        if path.name!=file:
            (tmp_path/path.name).symlink_to(path)
    source=(extract.ROOT/file).read_text()
    assert before in source
    (tmp_path/file).write_text(source.replace(before,after,1))
    with pytest.raises(ValueError,match="iterator state"):
        extract.translate(tmp_path)
