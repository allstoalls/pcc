"""Bind the complete primary index query after address/shard resolution."""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path
import sys

from pcc.proof.extract_primary_side_index import INDEX, function, translate as check_side
from pcc.proof.extract_root_transfer import normalized, validate_bindings

HASHES = {
    "py_gc_index_find": "02c248be01546acc1fa7237f22d2dbcab80231f48274518aeebcd402dd535b4d",
    "pcc_gc_index_py_find": "0a1f33b431ce82219c58b97d5220a1870ae0f6e0f992e0d826e5f458cc6015af",
    "pcc_gc_index_py_find_slot": "7c66abeaaff3efaf4004aba5d77db7fa2e8b47b3c6f12ed4b2f11454b713d7ef",
    "pcc_gc_index_py_hash_ptr": "cb9de918b0b3e265742832a1135a557d0ff732b4f16e2cd4c6c0c58a919a2838",
}


def translate(index=INDEX):
    check_side(index)
    tree=ast.parse(Path(index).read_text())
    validate_bindings(tree, {
        **{name:("pcc.unsafe",name) for name in ("load_ptr","load_i64","ptr_eq","ptr_is_null","null",
            "atomic_load_i64","int_to_ptr","is_tagged_int","logical_shift_right_i64","wrapping_mul_i64","ptr_diff","ptr_add")},
        **{name:("function",name) for name in HASHES},
        "pcc_gc_tracked_primary_index_cells":("other","pcc_gc_tracked_primary_index_cells"),
        "_PRIMARY_SLOTS":("other","_PRIMARY_SLOTS"),"_PRIMARY_CAPACITY":("other","_PRIMARY_CAPACITY"),
    })
    for name,digest in HASHES.items():
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
            raise ValueError("unsupported primary index lookup: "+name)
    for name,value in (("_PRIMARY_SLOTS",0),("_PRIMARY_CAPACITY",8)):
        expected=ast.parse(f"{name}: i64 = {value}").body[0]
        found=[node for node in tree.body if isinstance(node,ast.AnnAssign) and
            isinstance(node.target,ast.Name) and node.target.id==name]
        if len(found)!=1 or normalized(found[0])!=normalized(expected):
            raise ValueError("unsupported primary index cell offset: "+name)
    return '''"""Physical primary index read after admitted side/shard resolution.

The source uses an acquire read of the exact side word, or the stable
shard hash table. Its masked hash supplies home; power-of-two physical
roster expansion is the existing machine-bit projection. The finite
roster is one lap, and Exhausted must be excluded by nonfull geometry.
The allocator resolver and shard ownership are explicit source cuts.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.memory import Memory,Ptr,Out,Done,Unfinished,Null,bind,load_ptr,load_i64,is_null,is_tagged,same_ptr
from pcc.proof.allocator_probe_roster_source import power_two,roster_from
from pcc.proof.runtime import nonneg


def hash_scan(m:Memory,slots:Ptr,key:Ptr,roster:list[Nat])->Out[Ptr]:
    match roster:
        case []:return Unfinished()
        case [i,*rest]:
            return bind(load_ptr(m,slots,i*16),lambda m:lambda candidate:
                Done(m,Null()) if is_null(candidate) else (
                    load_ptr(m,slots,i*16+8) if same_ptr(candidate,key) else hash_scan(m,slots,key,rest)))


def find_hash(m:Memory,slots_cell:Ptr,cap_cell:Ptr,key:Ptr,bits:Nat,home:Nat)->Out[Ptr]:
    return bind(load_ptr(m,slots_cell,0),lambda m:lambda slots:
        Done(m,Null()) if (is_null(slots) or is_null(key) or is_tagged(key)) else
        bind(load_i64(m,cap_cell,0),lambda m:lambda cap:
            hash_scan(m,slots,key,roster_from(bits,home,0,power_two(bits))) if cap==nonneg(power_two(bits)) else Unfinished()))


def primary_find(m:Memory,key:Ptr,side:Ptr,slots_cell:Ptr,cap_cell:Ptr,bits:Nat,home:Nat)->Out[Ptr]:
    if is_null(side):
        return find_hash(m,slots_cell,cap_cell,key,bits,home)
    return load_ptr(m,side,0)
'''


if __name__=="__main__":
    sys.stdout.write(translate(Path(sys.argv[1])) if len(sys.argv)>1 else translate())
