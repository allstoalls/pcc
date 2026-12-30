"""Verify source binding and independent module namespace ownership proof."""
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_module_namespace as extract

PROOF=Path(extract.__file__).parent

def test_source():
    assert extract.translate()==(PROOF/"module_namespace_source.py").read_text()

def test_independent(tmp_path):
    certificate=tmp_path/"module-namespace.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(certificate),
                   str(PROOF/"module_namespace.py")],check=True,timeout=240)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(certificate)],check=True,timeout=240)

@pytest.mark.parametrize("file,before,after",[
    ("py_compiled_module_runtime.py","pcc_gc_store_field_ptr(load_ptr(temp, 0),","pcc_gc_store_ptr(load_ptr(temp, 0),"),
    ("py_compiled_module_runtime.py","pcc_gc_store_field_ptr(load_ptr(creator, 0),","pcc_gc_store_ptr(load_ptr(creator, 0),"),
    ("py_compiled_module_runtime.py","pcc_gc_store_field_ptr(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE),","pcc_gc_store_ptr(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE),"),
    ("py_compiled_module_runtime.py","pcc_class_instance_field_load(former, PYINSTANCEOBJECT_FIELDS_OFFSET, aux)","pcc_class_instance_field_load(former, PYINSTANCEOBJECT_CLS_OFFSET, aux)"),
    ("py_compiled_module_runtime.py","py_sys_modules_owner_drop(slots, _MI_TEMP)\n    if same != 0:","pass\n    if same != 0:"),
    ("py_module_attrs_runtime.py","pcc_class_instance_field_load(module, PYINSTANCEOBJECT_FIELDS_OFFSET, out)","pcc_class_instance_field_load(module, PYINSTANCEOBJECT_CLS_OFFSET, out)"),
    ("py_module_attrs_runtime.py","py_decref(load_ptr(out, 0))\n    return stream","pass\n    return stream"),
])
def test_source_drift(tmp_path,file,before,after):
    for path in extract.ROOT.glob("*.py"):
        if path.name!=file:
            (tmp_path/path.name).symlink_to(path)
    text=(extract.ROOT/file).read_text()
    assert before in text
    (tmp_path/file).write_text(text.replace(before,after,1))
    with pytest.raises(ValueError,match="module namespace"):
        extract.translate(tmp_path)


@pytest.mark.parametrize("case",["other_name","other_class","missing_namespace","other_namespace","match"])
def test_stream_identity_uses_owned_snapshots(case):
    import ast
    from pcc.runtime.py import py_abi_constants as abi
    owner,cls,other,namespace,private=object(),object(),object(),object(),object()
    refs={cls:1,other:1,namespace:1,private:1}
    reads=[]
    def load(value,offset,out):
        assert value is owner
        reads.append(offset)
        if offset==abi.PYINSTANCEOBJECT_CLS_OFFSET:
            result=other if case=="other_class" else cls
        else:
            assert offset==abi.PYINSTANCEOBJECT_FIELDS_OFFSET
            result=private if case=="other_namespace" else namespace
        refs[result]+=1
        out[0]=result
        return 0
    def drop(value):
        refs[value]-=1
    ns={n:getattr(abi,n) for n in ("C_POINTER_SIZE","PYINSTANCEOBJECT_CLS_OFFSET","PYINSTANCEOBJECT_FIELDS_OFFSET")}
    ns.update(c_abi_export=lambda _:lambda f:f,
              _sys_stream_number=lambda _,name:-1 if case=="other_name" else 1,
              cstr=lambda text:text, stack_alloc=lambda _: [None],
              pcc_runtime_module_class=lambda: cls,
              pcc_class_instance_field_load=load, load_ptr=lambda out,_:out[0],
              ptr_eq=lambda a,b:a is b, ptr_is_null=lambda value:value is None,
              py_decref=drop, py_module_attrs_dict=lambda *_:None if case=="missing_namespace" else namespace)
    tree=ast.parse((extract.ROOT/"py_module_attrs_runtime.py").read_text())
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="py_module_object_stream")
    exec(compile(ast.Module(body=[fn],type_ignores=[]),"module.py","exec"),ns)
    assert ns["py_module_object_stream"](owner,"stdout")== (1 if case=="match" else -1)
    assert all(n==1 for n in refs.values())
    expected=[] if case=="other_name" else [abi.PYINSTANCEOBJECT_CLS_OFFSET]
    if case in ("match","other_namespace"): expected.append(abi.PYINSTANCEOBJECT_FIELDS_OFFSET)
    assert reads==expected
