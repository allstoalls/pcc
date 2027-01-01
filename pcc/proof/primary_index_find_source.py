"""Physical primary index read after admitted side/shard resolution.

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
