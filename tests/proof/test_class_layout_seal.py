"""Seal class storage before any live instance uses it."""
import ast
from itertools import product
from pathlib import Path
import subprocess
import sys

import pytest
from pcc.proof import extract_class_layout_seal as extract
from pcc.proof.class_layout_seal_source import S, reserve, seal, accepted, size

PROOF=Path(extract.__file__).parent

def test_current():
    assert extract.translate()==(PROOF/"class_layout_seal_source.py").read_text()

def test_real_shape_protocol():
    tree=ast.parse((extract.ROOT/"py_class.py").read_text())
    names={"_class_reserve_payload","_class_seal_layout","_instance_storage_slot_count"}
    code=compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)
                                  and n.name in names],type_ignores=[]),"class.py","exec")
    for fields,payload,actions in product((0,1,12,120),(False,True),product((False,True),repeat=6)):
        initial=S(fields,payload,False)
        cls={72:fields,88:size(initial),44:0}
        locks=[]
        def lock():
            assert not locks
            locks.append(True)
        def unlock():
            assert locks
            locks.pop()
        def store(obj,offset,val):
            assert locks and not obj[44]&16384
            obj[offset]=val
        def rmw(op,obj,offset,bits,order):
            assert locks and order=="release" and op=="or"
            previous=obj[offset]
            obj[offset]|=bits
            return previous
        ns={"c_abi_export":lambda name:lambda fn:fn,
            "PYCLASSOBJECT_N_FIELDS_OFFSET":72,"PYCLASSOBJECT_INSTANCE_SIZE_OFFSET":88,
            "PYCLASSOBJECT_STORE_HOOKS_OFFSET":44,"_CLASS_LAYOUT_SEALED":16384,
            "PYINSTANCEOBJECT_FIELDS_OFFSET":24,"PYINSTANCEOBJECT_SIZE":24,"C_POINTER_SIZE":8,
            "load_i32":lambda obj,offset:obj[offset],
            "atomic_load_i32":lambda obj,offset,order:obj[offset],
            "atomic_rmw_i32":rmw,"store_i32":store,
            "pcc_py_gc_minor_graph_lock":lock,"pcc_py_gc_minor_graph_unlock":unlock}
        exec(code,ns)
        state=initial
        for reserving in actions:
            if reserving:
                assert ns["_class_reserve_payload"](cls)==int(accepted(state))
                state=reserve(state)
            else:
                ns["_class_seal_layout"](cls)
                state=seal(state)
            assert not locks and size(state)==cls[88]
            assert state.sealed==bool(cls[44]&16384)

@pytest.mark.parametrize("file,old,new",[
    ("py_class.py","_class_seal_layout(cls)\n    n_slots", "pass\n    n_slots"),
    ("py_class.py","_class_seal_layout(load_ptr(inputs, C_POINTER_SIZE))","pass"),
    ("py_class.py","allowed = 0\n        else:", "allowed = 1\n        else:"),
    ("py_class.py","store_i32(cls, PYCLASSOBJECT_INSTANCE_SIZE_OFFSET, needed)","store_i32(cls, PYCLASSOBJECT_INSTANCE_SIZE_OFFSET, needed + 8)"),
    ("py_class.py","!= load_i32(new, PYCLASSOBJECT_INSTANCE_SIZE_OFFSET)","< 0"),
    ("py_weakref_type.py","pcc_class_reserve_payload(plain) == 0 or pcc_class_reserve_payload(callable) == 0","False"),
    ("py_class_create.py","atomic_store_i32(cls, PYCLASSOBJECT_TYPE_TAG_ALLOC_OFFSET, PY_TYPE_VALUEBOX, \"release\")",
                         "store_i32(cls, PYCLASSOBJECT_TYPE_TAG_ALLOC_OFFSET, PY_TYPE_VALUEBOX)"),
])
def test_source_drift(tmp_path,file,old,new):
    for path in extract.ROOT.glob("*.py"):
        if path.name!=file:
            (tmp_path/path.name).symlink_to(path)
    src=(extract.ROOT/file).read_text()
    assert old in src
    (tmp_path/file).write_text(src.replace(old,new,1))
    with pytest.raises(ValueError):
        extract.translate(tmp_path)

def test_independent(tmp_path):
    cert=tmp_path/"seal.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(cert),
                    str(PROOF/"class_layout_seal.py")],check=True,timeout=120)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(cert)],check=True,timeout=120)
