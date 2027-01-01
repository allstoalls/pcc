"""Bind allocation/reclassification geometry, reservation and scan to source."""
import ast
import hashlib
from pathlib import Path
import sys

from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.proof.extract_class_slot_roles import translate as roles
from pcc.proof.extract_graph_lease import translate as graph_lease
from pcc.frontends.python.codegen.freestanding_abi_constants import ABI_CONSTANTS

ROOT=Path(extract.RUNTIME)
PINS={
 "py_class.py":{
    "_class_seal_layout":"0259a68f70b1d97f5acaa4b9308b4c573cdc4fe2326636509dc4bff4e03de260",
    "_class_reserve_payload":"43c88194df02931e015c9653ab973777234d2c149e1a3e3c2017e8a4986cec1c",
    "py_instance_new":"46b5b6ad8d46bdc081f1da2133c0c1aa06ed69e7da1b1117a2d33888bd3e9eca",
    "_same_instance_layout":"287becfa9eac3df4d7719561d21280f7a23d66f47e8694177cff247a05559f3f",
    "_instance_change_class_body":"0fbe893c20db2b9b487909ccea40c508626688665af9f91930baf66df6a41eee",
    "_instance_builtin_payload_slot":"23f75f0d399c037b9c580803c113445170b30c9f1317142d559508d55be84599",
    "_instance_storage_slot_count":"b3ac224b09ee9c0b05882d7ff613652276313b86cd2c92191e7c9f49e854f5aa",
 },
 "py_class_create.py":{
    "py_class_new":"8c4fca6285a8316546070f35d3f25a11b63edc4fb536d064a87b6d41a6a9d337", "_class_new_body":"392568ca0d22914e6b9498c78498a11680e2fc9762143c1ae90df48e5e6e3e6d",
    "py_class_mark_valueclass":"02bb766337929766682d5207561a4911c8416b5d65ce0be32e9176c4b387ed8e",
    "py_class_mark_dict_subclass":"00a246c4c77755467dfc932ce269138c054eb1bff4fabecaa4747344d2afa064",
    "_class_mark_builtin_roles":"4c1fd1b5eb2cbd8fb5669e3aef4462a2c24af2d00c14c4b556ef0bb8f3bd162e",
    "py_instance_dealloc":"720cc3b05b1cd4269fbf7ee6f636511c844b504e3e321328d1a6fd7273debf1c",
 },
 "py_class_members.py":{
    "py_class_mark_builtin_container_subclass":"af200dbf222789732f84f5d017ba0928e83d5a42566f8db61c409a1c8c36c95d",
 },
 "py_weakref_type.py":{
    "py_weakref_proxy_types_init":"05ef0edec1b6db13baf1375dd965f233b155c3286fd1b96d140e0ecdb1406ab8",
    "py_weakref_proxy_new":"b2cbd98a80ba7df6c64ac33df7468dcda91b8c3ed9c0d852cf917456be6e0294",
 },
 "py_substrate.py":{"py_subs_object_root":"31e8f172752f51392cee8bd337d93994d39361bee3c691382c28c846d177fd46"},
 "freestanding_gc_object_slots.py":{
    "_visit_instance_slots":"c9167759c5ba5a551444ce698921bc2257593c6bd7180f181e9be85caad11c3a",
    "pcc_gc_visit_object_slots_slice":"deafba0b66a9e880bb11c7b09f512830d5de8f1bee6f3d5479736b7b0fb221b5",
 },
}

def translate(root=ROOT):
    root=Path(root)
    for file, pins in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{n:("function",n) for n in pins})
        for n, digest in pins.items():
            if hashlib.sha256(normalized(function(tree,n)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported class layout seal: "+n)
    tree=ast.parse((root/"py_class.py").read_text())
    mask=normalized(ast.parse("_CLASS_LAYOUT_SEALED = 16384").body[0])
    if sum(normalized(n)==mask for n in tree.body)!=1:
        raise ValueError("unsupported class layout seal bit")
    # Exact roster of direct named stores to the two geometry offsets.
    stores=[]
    for path in root.glob("*.py"):
        source=path.read_text()
        if "PYCLASSOBJECT_INSTANCE_SIZE_OFFSET" not in source and "PYCLASSOBJECT_N_FIELDS_OFFSET" not in source:
            continue
        tree=ast.parse(source)
        for fn in tree.body:
            if not isinstance(fn,ast.FunctionDef):
                continue
            for call in ast.walk(fn):
                if isinstance(call,ast.Call) and isinstance(call.func,ast.Name):
                    if call.func.id not in ("store_i32","atomic_store_i32","atomic_rmw_i32","atomic_cas_i32"):
                        continue
                    for arg in call.args:
                        if isinstance(arg,ast.Name) and arg.id in (
                            "PYCLASSOBJECT_INSTANCE_SIZE_OFFSET","PYCLASSOBJECT_N_FIELDS_OFFSET"):
                            stores.append((path.name,fn.name,arg.id))
    if sorted(stores)!=sorted([
        ("py_class.py","_class_reserve_payload","PYCLASSOBJECT_INSTANCE_SIZE_OFFSET"),
        ("py_class_create.py","_class_new_body","PYCLASSOBJECT_INSTANCE_SIZE_OFFSET"),
        ("py_class_create.py","_class_new_body","PYCLASSOBJECT_INSTANCE_SIZE_OFFSET"),
        ("py_class_create.py","_class_new_body","PYCLASSOBJECT_N_FIELDS_OFFSET"),
        ("py_substrate.py","py_subs_object_root","PYCLASSOBJECT_INSTANCE_SIZE_OFFSET"),
        ("py_substrate.py","py_subs_object_root","PYCLASSOBJECT_N_FIELDS_OFFSET"),
    ]):
        raise ValueError("unaccounted named class geometry writer")
    for file,binding in (
            ("py_class_create.py","_class_reserve_payload"),
            ("py_class_members.py","_class_reserve_payload"),
            ("py_weakref_type.py","pcc_class_reserve_payload")):
        tree=ast.parse((root/file).read_text())
        wanted=normalized(ast.parse(f'{binding} = extern("pcc_class_reserve_payload", (c_ptr,), c_int64)').body[0])
        if sum(normalized(n)==wanted for n in tree.body)!=1:
            raise ValueError("unsupported layout reservation ABI")
    constants=ast.parse((root/"py_abi_constants.py").read_text())
    for name,key,value in (
            ("PYCLASSOBJECT_STORE_HOOKS_OFFSET","object.class.store_hooks_offset",44),
            ("PYCLASSOBJECT_TYPE_TAG_ALLOC_OFFSET","object.class.type_tag_alloc_offset",92)):
        wanted=normalized(ast.parse(f"{name} = {value}").body[0])
        if sum(normalized(n)==wanted for n in constants.body)!=1 or ABI_CONSTANTS[key]!=value:
            raise ValueError("unsupported shape publication ABI")
    roles(root)
    graph_lease(root)
    return '''"""Completed graph-serialized layout operations for ordinary classes.

A class has a valid constructed field count, one reserved slot and an
optional appended payload slot. Extent fits the signed metadata word.
Reserve and first seal are serialized by the same actual graph lock.
A subsequent acquire observation of the seal cannot precede its release.
The sealed fields and size are unchanged by any later legal reserve.
Construction, reclassification and scanner use the same geometry.
Arbitrary raw alias writes and nonordinary layout are outside this cut.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool, Data, Nat
from pcc.proof.prelude import Cons, Nil, List
from pcc.proof.class_slot_roles_source import physical_instance_size, instance_fields_count

class Shape(Data):
    pass

@dataclass(frozen=True)
class S(Shape):
    fields: Nat
    payload: Bool
    sealed: Bool

def reserve(shape: Shape) -> Shape:
    match shape:
        case S(fields,payload,sealed):
            if payload or sealed:
                return shape
            return S(fields,True,False)

def accepted(shape: Shape) -> Bool:
    match shape:
        case S(fields,payload,sealed):
            return payload or not sealed

def seal(shape: Shape) -> Shape:
    match shape:
        case S(fields,payload,sealed):
            return S(fields,payload,True)

def size(shape: Shape) -> Nat:
    match shape:
        case S(fields,payload,sealed):
            return physical_instance_size(fields,payload)

def scan_words(shape: Shape) -> Nat:
    match shape:
        case S(fields,payload,sealed):
            return instance_fields_count(fields,size(shape))

def operations(shape: Shape, attempts: List[Bool]) -> Shape:
    match attempts:
        case Nil():
            return shape
        case Cons(reserving,rest):
            return operations(reserve(shape) if reserving else seal(shape),rest)
'''
if __name__=="__main__":
    sys.stdout.write(translate())
