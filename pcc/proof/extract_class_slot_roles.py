"""Bind native class and instance slot roles to allocation and terminal release."""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.frontends.python.codegen.freestanding_abi_constants import ABI_CONSTANTS

ROOT=Path(extract.RUNTIME)
PINS={'freestanding_gc_object_slots.py': {'pcc_gc_visit_object_slots_slice': 'deafba0b66a9e880bb11c7b09f512830d5de8f1bee6f3d5479736b7b0fb221b5',
                                     'pcc_gc_visit_object_slots': '876dcf9671289a38d5cdc38468a68b570254e8e1115e01f4846008d0ff4d8af7',
                                     '_visit_class_slots': '057ff04e378fe2af7eb575f9d3ea51ccfeadb10f13952071403b3a45496820ae',
                                     '_visit_instance_slots': 'c9167759c5ba5a551444ce698921bc2257593c6bd7180f181e9be85caad11c3a'},
 'py_class_create.py': {'_class_payload_bases': '4513d5ce00d1937174cbebc05f1aac98a32ef46b8532cae6eb9855eb96c8cfed',
'py_class_new': '8c4fca6285a8316546070f35d3f25a11b63edc4fb536d064a87b6d41a6a9d337', '_class_new_body': '392568ca0d22914e6b9498c78498a11680e2fc9762143c1ae90df48e5e6e3e6d',
                        'py_class_dealloc': '8311ea20ba534ca256ee0cc1e71abc7f86f3e86ba5c2be02b4582d0c88440ea9',
                        'py_instance_dealloc': '720cc3b05b1cd4269fbf7ee6f636511c844b504e3e321328d1a6fd7273debf1c'},
 'py_class.py': {'_class_reserve_payload': '43c88194df02931e015c9653ab973777234d2c149e1a3e3c2017e8a4986cec1c',
'_instance_storage_slot_count': 'b3ac224b09ee9c0b05882d7ff613652276313b86cd2c92191e7c9f49e854f5aa',
                 '_instance_reserved_owner_slot': '32f8a8d4a1b2801251bccfb2d075cebea6fa24e81dcbff78884887c91b2c0021',
                 '_instance_builtin_payload_slot': '23f75f0d399c037b9c580803c113445170b30c9f1317142d559508d55be84599',
                 'py_instance_new': '46b5b6ad8d46bdc081f1da2133c0c1aa06ed69e7da1b1117a2d33888bd3e9eca'},
 'freestanding_class_namespace.py': {'pcc_class_retire_metaclass': 'cb873c1bd5125c4117ed8d261f1ed712d4c4f8583d003d2657614d5017a0c1a4'}}

ABI={
 "object.class.n_bases_offset":24,"object.class.n_mro_offset":40,
 "object.class.n_methods_offset":56,"object.class.bases_offset":32,
 "object.class.mro_offset":48,"object.class.methods_offset":64,
 "object.class_method.size":24,"object.class_method.func_offset":8,
 "object.class.del_method_offset":96,"object.class.attrs_offset":104,
 "object.class.metaclass_offset":112,"object.class.instance_size_offset":88,
 "object.class.n_fields_offset":72,"object.instance.cls_offset":16,
 "object.instance.fields_offset":24,"object.pointer.size":8,
}

def translate(root=ROOT):
    root=Path(root)
    for file,hashes in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{name:("function",name) for name in hashes})
        for name,digest in hashes.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported class slot source: "+name)
    create=ast.parse((root/"py_class_create.py").read_text())
    for binding in (
        '_instance_reserved_owner_slot = extern("pcc_class_instance_reserved_owner_slot", (c_ptr, c_ptr), c_ptr)',
        '_instance_builtin_payload_slot = extern("pcc_class_instance_builtin_payload_slot", (c_ptr, c_ptr), c_ptr)',
        'pcc_class_retire_metaclass = extern("pcc_class_retire_metaclass", (c_ptr,), c_void)',
    ):
        expected=normalized(ast.parse(binding).body[0])
        if sum(normalized(s)==expected for s in create.body)!=1:
            raise ValueError("changed class owner binding")
    if any(ABI_CONSTANTS[k]!=v for k,v in ABI.items()):
        raise ValueError("changed class slot ABI")
    t=ast.parse((root/"py_abi_constants.py").read_text())
    constants={}
    for s in t.body:
        if isinstance(s,ast.Assign) and len(s.targets)==1 and isinstance(s.targets[0],ast.Name) and isinstance(s.value,ast.Constant):
            constants[s.targets[0].id]=s.value.value
    for name,v in (
        ("PYINSTANCEOBJECT_SIZE",24),("PYINSTANCEOBJECT_FIELDS_OFFSET",24),
        ("PYINSTANCEOBJECT_CLS_OFFSET",16),("PYCLASSOBJECT_INSTANCE_SIZE_OFFSET",88),
        ("PYCLASSOBJECT_N_FIELDS_OFFSET",72),("C_POINTER_SIZE",8),
        ("PYCLASSOBJECT_BASES_OFFSET",32),("PYCLASSOBJECT_MRO_OFFSET",48),
        ("PYCLASSOBJECT_METHODS_OFFSET",64),("PYCLASSOBJECT_ATTRS_OFFSET",104),
        ("PYCLASSOBJECT_METACLASS_OFFSET",112)):
        if constants.get(name)!=v:
            raise ValueError("changed owner ABI "+name)
    return '''"""Native class ordinal roles and ordinary instance count geometry.

The class slice takes nonnegative clamped counts. Bases are counted
role 2 and ordinary class deallocation returns their reference owners.
MRO, methods and cached __del__ are borrowed/update-only role 3;
ordinary class deallocation frees their raw buffers, not their targets.
Attrs and metaclass are role 1 counted owners; ordinary deallocation
releases attrs and consumes metaclass via the graph transaction.
A missing raw array yields no visited slot, even though ordinals count.

The ordinary instance layout has a class owner, declared fields,
one reserved backing owner and optionally one appended builtin payload
owner. The constructor-size identity excludes clamping/overflow,
arbitrary extension and exotic layouts. The terminal nonresurrected
instance releases fields, the reserved owner, an existing payload,
and class last. This models source offset/role selection and count
geometry; it does not certify all dynamic class-layout mutation,
allocator success, arbitrary C API or user finalizer semantics.
"""
from __future__ import annotations
from pcc.proof.memory import At, Field, Slot
from pcc.proof.prelude import Just, Maybe, Nothing, monus
from pcc.proof.runtime import Bool, Nat, nonneg

def class_slot(owner: Nat,bases: Nat,mro: Nat,methods: Nat,
        base_mapped: Bool,mro_mapped: Bool,method_mapped: Bool,
        nb: Nat,nm: Nat,nf: Nat,i: Nat) -> Maybe[Slot]:
    if i<nb:
        return Just(Field(At(bases,i*8),nonneg(2))) if base_mapped else Nothing()
    if i<nb+nm:
        return Just(Field(At(mro,(i-nb)*8),nonneg(3))) if mro_mapped else Nothing()
    if i<nb+nm+nf:
        return Just(Field(At(methods,(i-nb-nm)*24+8),nonneg(3))) if method_mapped else Nothing()
    if i==nb+nm+nf:
        return Just(Field(At(owner,96),nonneg(3)))
    if i==nb+nm+nf+1:
        return Just(Field(At(owner,104),nonneg(1)))
    return Just(Field(At(owner,112),nonneg(1)))

def class_total(nb: Nat,nm: Nat,nf: Nat) -> Nat:
    return nb+nm+nf+3

def physical_instance_size(fields: Nat,payload: Bool) -> Nat:
    return 24+8*(fields+1+(1 if payload else 0))

def instance_fields_count(fields: Nat,size: Nat) -> Nat:
    words=monus(size,24)//8
    return fields+1 if words<fields+1 else words
'''

if __name__=="__main__":
    sys.stdout.write(translate())
