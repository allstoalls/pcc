"""Exact selected list/tuple metadata write after the actual handled visit."""
import ast
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)


def translate(root=ROOT):
    root=Path(root)
    tree=ast.parse((root/'freestanding_gc_sweep_slots.py').read_text())
    validate_bindings(tree,{'store_i64':('pcc.unsafe','store_i64'),
        'PY_TYPE_LIST':('pcc.runtime.py.py_abi_constants','PY_TYPE_LIST'),
        'PY_TYPE_TUPLE':('pcc.runtime.py.py_abi_constants','PY_TYPE_TUPLE'),
        'pcc_gc_clear_container_metadata':('function','pcc_gc_clear_container_metadata'),
        'pcc_gc_cycle_clear_referents':('function','pcc_gc_cycle_clear_referents'),
        'pcc_gc_cycle_clear_slot':('function','pcc_gc_cycle_clear_slot'),
        **{n:('pcc.unsafe',n) for n in ('ptr_is_null','is_tagged_int','load_i32','null')}})
    binding=normalized(ast.parse('pcc_gc_visit_object_slots = extern("pcc_gc_visit_object_slots", (c_ptr, c_ptr, c_ptr), c_int64)').body[0])
    if sum(normalized(node)==binding for node in tree.body)!=1:
        raise ValueError('changed slot visitor ABI')
    metadata=function(tree,'pcc_gc_clear_container_metadata')
    first=ast.parse('if tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE:\n    store_i64(obj, 16, 0)\n    return').body[0]
    if normalized(metadata.body[0])!=normalized(first):
        raise ValueError('changed list/tuple clear metadata branch')
    referents=function(tree,'pcc_gc_cycle_clear_referents')
    expected=ast.parse('def pcc_gc_cycle_clear_referents(obj):\n    if ptr_is_null(obj) != 0 or is_tagged_int(obj) != 0:\n        return\n    tag: i64 = load_i32(obj, 8)\n    handled: i64 = pcc_gc_visit_object_slots(obj, pcc_gc_cycle_clear_slot, null())\n    if handled != 0:\n        pcc_gc_clear_container_metadata(obj, tag)').body[0]
    if [normalized(x) for x in referents.body]!=[normalized(x) for x in expected.body]:
        raise ValueError('changed clear metadata caller')
    constants=ast.parse((root/'py_abi_constants.py').read_text())
    for name,value in [('PY_TYPE_LIST',5),('PY_TYPE_TUPLE',7)]:
        pin=normalized(ast.parse(f'{name} = {value}').body[0])
        if sum(normalized(node)==pin for node in constants.body)!=1:
            raise ValueError('changed list/tuple tag: '+name)
    return SOURCE


SOURCE='''"""Selected actual list/tuple metadata retirement after handled slot visit.

If the actual tag is list (5) or tuple (7), the real routine writes the
length at byte 16 to zero then returns. The actual caller performs this
after the slot visitor reports handled. Other metadata branches (dict,
set, vthread channel) are not this projection.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,nonneg
from pcc.proof.prelude import Unit
from pcc.proof.memory import Memory,At,Count,Out,store


def list_tuple_metadata(m:Memory,obj:Nat)->Out[Unit]:
    return store(m,At(obj,0),16,Count(nonneg(0)))
'''


if __name__=='__main__':print(translate(),end='')
