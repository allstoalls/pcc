"""Bind current-layout slot traversal for core containers."""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.frontends.python.codegen.freestanding_abi_constants import ABI_CONSTANTS

SOURCE=Path(extract.RUNTIME)/"freestanding_gc_object_slots.py"
FINGERPRINTS={
    "pcc_gc_visit_object_slots_slice":"3e44b6721a0d0343f9cb55d59aa913ef76207f81fa34f7d965a410507fd1267f",
    "pcc_gc_visit_object_slots":"876dcf9671289a38d5cdc38468a68b570254e8e1115e01f4846008d0ff4d8af7",
    "_visit_slot":"ecd6ae9f3e1ca9c43538230dbed142514662fb84a9a01e11cc1467e45aee87bc",
    "_has_no_pointer_slots":"3d3f8b4f7190daf3e0aa656de04aabe21a4f7a18bcaed649e7f1898776cea7ca",
}
ABI={
    "object.pointer.size":8,"object.header.type_tag_offset":8,
    "object.type.none":0,"object.type.list":5,"object.type.dict":6,"object.type.tuple":7,
    "object.type.set":8,"object.type.class":10,"object.type.instance":11,
    "object.type.weakref":21,"object.type.vthread_channel":31,"object.type.described_layout":35,
    "object.type.user_class_start":104,"object.type.valuebox":200,
    "object.list.length_offset":16,"object.list.items_offset":32,
    "object.tuple.length_offset":16,"object.tuple.items_offset":24,
    "object.dict.entries_used_offset":48,"object.dict.entries_offset":40,
    "object.dict_entry.size":24,"object.dict_entry.key_offset":8,"object.dict_entry.value_offset":16,
    "object.vthread_channel.core.capacity_offset":24,"object.vthread_channel.core.items_offset":128,
    "object.vthread_channel.endpoint.core_offset":24,
    "object.instance.cls_offset":16,"object.instance.fields_offset":24,
}

def translate(source=SOURCE):
    tree=ast.parse(Path(source).read_text())
    validate_bindings(tree,{
        **{n:("function",n) for n in FINGERPRINTS},
        **{n:("pcc.unsafe",n) for n in ("load_i32","load_i64","load_ptr","ptr_add","ptr_is_null",
            "ptr_eq","global_load_ptr","call_void_ptr_i64_ptr","store_i64","stack_alloc","abi_constant")},
    })
    for name,wanted in FINGERPRINTS.items():
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
            raise ValueError("unsupported core slot slice source: "+name)
    if any(ABI_CONSTANTS[name]!=value for name,value in ABI.items()):
        raise ValueError("changed core slot ABI")
    return '''"""Actual core slice ordinal mapping in a stable current layout.

The front-end ABI constants and complete public slice and whole-visit
bodies are pinned. All positions count, including absent entries. List
and tuple use length, dict twice its used-entry count (value before key),
set capacity (null/dummy skipped), and virtual-channel core capacity
(up to 1048576) or one endpoint reference. The object/frame validity,
nonnegative bounded sizes and immutable layout during this exact visit
are premises. A clearing visitor's permitted writes are separately
restricted by the disposal contract (especially dictionary value before
key). No arbitrary user mutation during a visitor is modeled.
"""
from __future__ import annotations
from pcc.proof.memory import At, Field, Slot
from pcc.proof.prelude import Cons, Just, List, Maybe, Nil, Nothing
from pcc.proof.runtime import Bool, Fn, Nat, nonneg

def list_slot(items: Nat,mapped: Bool,i: Nat) -> Maybe[Slot]:
    return Just(Field(At(items,i*8),nonneg(1))) if mapped else Nothing()

def tuple_slot(owner: Nat,i: Nat) -> Maybe[Slot]:
    return Just(Field(At(owner,24+i*8),nonneg(1)))

def dict_slot(entries: Nat,mapped: Bool,present: Fn[Nat,Bool],i: Nat) -> Maybe[Slot]:
    entry=i//2
    if mapped and present(entry):
        return Just(Field(At(entries,entry*24+(16 if i%2==0 else 8)),nonneg(1)))
    return Nothing()

def set_slot(entries: Nat,mapped: Bool,present: Fn[Nat,Bool],i: Nat) -> Maybe[Slot]:
    return Just(Field(At(entries,i*16+8),nonneg(1))) if mapped and present(i) else Nothing()

def channel_core_slot(owner: Nat,i: Nat) -> Maybe[Slot]:
    return Just(Field(At(owner,128+i*8),nonneg(1)))

def channel_endpoint_slot(owner: Nat,i: Nat) -> Maybe[Slot]:
    return Just(Field(At(owner,24),nonneg(1)))

def instance_slot(owner: Nat,i: Nat) -> Maybe[Slot]:
    return Just(Field(At(owner,16),nonneg(2))) if i==0 else Just(Field(At(owner,24+(i-1)*8),nonneg(1)))

def weak_slot(owner: Nat,i: Nat) -> Maybe[Slot]:
    return Just(Field(At(owner,16+i*8),nonneg(3 if i==0 else 1)))

def append_slot(slot: Maybe[Slot],rest: List[Slot]) -> List[Slot]:
    match slot:
        case Nothing():
            return rest
        case Just(s):
            return Cons(s,rest)

def trace(inspect: Fn[Nat,Maybe[Slot]],start: Nat,count: Nat) -> List[Slot]:
    match count:
        case 0:
            return Nil()
        case _:
            return append_slot(inspect(start),trace(inspect,start+1,count-1))

def bounded_trace(inspect: Fn[Nat,Maybe[Slot]],total: Nat,cursor: Nat,budget: Nat) -> List[Slot]:
    match budget:
        case 0:
            return Nil()
        case _:
            return append_slot(inspect(cursor),bounded_trace(inspect,total,cursor+1,budget-1)) if cursor<total else Nil()
'''

if __name__=="__main__":
    sys.stdout.write(translate())
