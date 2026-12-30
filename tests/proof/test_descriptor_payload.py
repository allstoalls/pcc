"""Bind and test the descriptor payload snapshot and one-winner installation."""
import ast
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_descriptor_payload as extract
from pcc.runtime.py import py_abi_constants as abi

PROOF=Path(extract.__file__).parent

def test_source():
    assert extract.translate()==(PROOF/"descriptor_payload_source.py").read_text()

def test_independent(tmp_path):
    cert=tmp_path/"descriptor.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(cert),
                    str(PROOF/"descriptor_payload.py")],check=True,timeout=240)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(cert)],check=True,timeout=240)

@pytest.mark.parametrize("case",["existing","lazy","competing_init","oom","exact"])
def test_snapshot(case):
    t=ast.parse((extract.ROOT/"py_descriptor_members.py").read_text())
    ns={n:getattr(abi,n) for n in dir(abi) if n.startswith("PY_") or n.startswith("C_POINTER")}
    ns.update(c_abi_export=lambda name:lambda f:f, ptr_is_null=lambda o:int(o is None),
              null=lambda:None)
    owner=object()
    old=object()
    empty=object()
    initialized=object()
    slot=[old if case=="existing" else None]
    counts={owner:1,old:1,empty:0,initialized:1}
    def retain(val):
        if val is not None: counts[val]+=1
    def release(val):
        if val is not None:
            counts[val]-=1
            assert counts[val]>=0
    def load(owner_,slot_):
        assert owner_ is owner and slot_ is slot
        val=slot_[0]
        retain(val)
        return val
    def make(*_):
        if case=="oom": return None
        counts[empty]=1
        if case=="competing_init":
            # Simulate a valid serialized initializer after the first empty
            # observation and before the conditional install. No actual race.
            retain(initialized)
            slot[0]=initialized
        return empty
    def conditional(owner_,slot_,value):
        assert owner_ is owner and slot_ is slot
        if slot_[0] is not None: return 0
        retain(value)
        slot_[0]=value
        return 1
    ns.update(_is_exact=lambda *_:int(case=="exact"), _payload_slot=lambda *_:slot,
              _load_held=load, py_incref=retain, py_decref=release,
              py_property_new=make, pcc_gc_store_field_ptr_if_empty=conditional)
    fn=next(n for n in t.body if isinstance(n,ast.FunctionDef) and n.name=="pcc_descriptor_owned")
    exec(compile(ast.Module(body=[fn],type_ignores=[]),"descriptor.py","exec"),ns)
    got=ns["pcc_descriptor_owned"](owner,abi.PY_TYPE_PROPERTY)
    wanted={"exact":owner,"existing":old,"lazy":empty,"competing_init":initialized,"oom":None}[case]
    assert got is wanted
    if case=="lazy": assert counts[empty]==2 and slot[0] is empty
    if case=="competing_init": assert counts[empty]==0 and slot[0] is initialized and counts[initialized]==3
    if case=="existing":
        assert counts[old]==2
        # Slot replacement releases only its owner, leaving the returned
        # snapshot owned by the caller until the final release.
        retain(initialized)
        slot[0]=initialized
        release(old)
        assert counts[old]==1
    release(got)
    if case=="existing": assert counts[old]==0
    if case=="exact": assert counts[owner]==1

@pytest.mark.parametrize("file,before,after",[
    ("py_descriptor_members.py","pcc_gc_store_field_ptr(receiver, slot, made)","pcc_gc_store_ptr(receiver, slot, made)"),
    ("py_descriptor_members.py","if pcc_gc_store_field_ptr_if_empty(value, slot, empty) != 0:","if 1 != 0:"),
    ("py_descriptor_members.py","held = _load_held(value, slot)","held = pcc_gc_load_ptr(value, slot)"),
    ("py_slot_members.py","py_decref(source)","pass"),
    ("py_class_members.py","py_decref(descriptor)\n    if status != 0:","pass\n    if status != 0:"),
])
def test_source_drift(tmp_path,file,before,after):
    for p in extract.ROOT.glob("*.py"):
        if p.name!=file: (tmp_path/p.name).symlink_to(p)
    source=(extract.ROOT/file).read_text()
    assert before in source
    (tmp_path/file).write_text(source.replace(before,after,1))
    with pytest.raises(ValueError,match="descriptor payload"):
        extract.translate(tmp_path)

@pytest.mark.parametrize("tag",[abi.PY_TYPE_PROPERTY,abi.PY_TYPE_CLASSMETHOD,abi.PY_TYPE_STATICMETHOD,abi.PY_TYPE_INT])
def test_slot_dispatch_always_returns_an_owned_reference(tag):
    owner,value,held=object(),object(),object()
    calls=[]
    ns={n:getattr(abi,n) for n in dir(abi) if n.startswith("PY_TYPE_")}
    ns.update(c_abi_export=lambda name:lambda f:f,
              py_builtin_type_class_tag=lambda o:tag,
              py_incref=lambda o:calls.append(("retain",o)),
              pcc_descriptor_owned=lambda v,t:(calls.append(("snapshot",v,t)),held)[1])
    tree=ast.parse((extract.ROOT/"py_descriptor_members.py").read_text())
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="pcc_descriptor_behind_owned")
    exec(compile(ast.Module(body=[fn],type_ignores=[]),"descriptor.py","exec"),ns)
    got=ns["pcc_descriptor_behind_owned"](owner,value)
    if tag==abi.PY_TYPE_INT:
        assert got is value and calls==[("retain",value)]
    else:
        assert got is held and calls==[("snapshot",value,tag)]
