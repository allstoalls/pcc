"""External caller/image registration failure and publication cut."""
import ast
import hashlib
from pathlib import Path
from pcc.proof import extract, extract_managed_pointer_insert
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
PINS={
    ("py_capi_object_attr_runtime.py","PyObject_Init"):"b8eaab3afcdd5c859bf0c81bd97b8d8b0bb131c0dd5a328b127099abe85d8a60",
    ("py_capi_object_attr_runtime.py","PyObject_InitVar"):"284a2ad1be8d7031a67807413e7308f16ddb80406517d4f2d2a59b1c665e289d",
    ("py_capi_core_runtime.py","pcc_capi_publish_static_header"):"4ca2efdee05308f40b1084ee8acce15cf9af0865e226f014abe05f34739db476",
    ("freestanding_ascii_chars.py","image_at"):"924efe5674eecca5838f2120c8a5cc1de9c6a6f7e97b218caea5ee47c2014759",
    ("freestanding_ascii_chars.py","ascii_image_char"):"ceb501351f069189386983f547361ea5500afe68a7f4aff4e6e3d12466c70759",
    ("py_capi_type_runtime.py","PyType_Ready"):"ec6094683bee740aa34d041144974cc4a8e9337f2e21c01b0db2b5fae2b0bd17",
    ("py_gc_backend.py","pcc_gc_pointer_register_static_literal"):"65e66fc241726848b4e1dabdf4ba8237d1be19c83bb317fe75bb2cf3a4b735f5",
    ("freestanding_gc_root_operations.py","pcc_gc_static_literal_record"):"8aee57719f8fa70e356e771592455a787508ea3f9d068b4144b1068e0ad714d0",
}

def translate(root=ROOT):
    root=Path(root)
    for (file,name),digest in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{name:("function",name)})
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
            raise ValueError("changed external registration source: "+name)
    tree=ast.parse((root/"py_capi_object_attr_runtime.py").read_text())
    expected=normalized(ast.parse("if pcc_gc_pointer_register(op) < 0:\n    return null()").body[0])
    for name in ("PyObject_Init","PyObject_InitVar"):
        body=function(tree,name).body
        if sum(normalized(s)==expected for s in body)!=1:
            raise ValueError("changed caller-owned rejection")
    if extract_managed_pointer_insert.translate(root/"freestanding_gc_index_table.py")!=Path(extract.__file__).with_name("managed_pointer_insert_source.py").read_text():
        raise ValueError("changed exact registration projection")
    return '''"""Caller-owned initialization failure and static publication cut.

The external caller already owns valid storage before the header writes.
The cut begins after those writes: a negative exact registration result
returns NULL without release or an added key. Successful initialization
has further type/size writes not modeled by the failure cut. Process-
lifetime static image records, ASCII ready bits and static C header
publication occur only after nonnegative registration. Image lifetime,
valid caller storage and dynamic-loader leases are separate premises.
"""
from __future__ import annotations
from pcc.proof.runtime import Int,Bool,nonneg
from pcc.proof.memory import Memory,Ptr,Out,Done,Fault,Null

def external_reject(m:Memory,registration:Int)->Out[Ptr]:
    return Done(m,Null()) if registration<nonneg(0) else Fault()

def static_publish_allowed(registration:Int)->Bool:
    return not registration<nonneg(0)
'''

if __name__=="__main__":
    Path(__file__).with_name("gc_external_admission_source.py").write_text(translate())
