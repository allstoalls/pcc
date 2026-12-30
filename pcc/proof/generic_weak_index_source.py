
"""Generic weak target/reverse table backshift association.

The generic table has two words per slot. Under its graph lease the key
scan has the same cyclic hole decisions as the separately checked
managed-pointer scan. Each physical move copies BOTH words before moving
the logical hole; termination clears BOTH and decrements count/used.
The saved removed node is the old value of the first hole. The key-only
scan is reused as mathematics, not as a source binding for this table.
Exact valid nonfull geometry and initial key-to-value association are
premises. The logical finite list of copies is derived by the key scan.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Bool
from pcc.proof.managed_pointer_remove_source import final_words,scan,scan_moves
from pcc.proof.allocator_probe_roster_source import physical_index,power_two
from pcc.proof.prelude import monus
from pcc.proof.allocator_rehash_source import word
from pcc.proof.allocator_hash_probe_source import Probe,Hit

def generic_values(bits:Nat,origin:Nat,keys:Fn[Nat,Nat],values:Fn[Nat,Nat],home:Fn[Nat,Nat],q:Nat)->Nat:
    return final_words(values,physical_index(bits,origin,0),
        scan_moves(scan(bits,origin,1,monus(power_two(bits),1),keys,home,0)),q)

def companion_rehash(rows:list[Nat],keys:Fn[Nat,Nat],values:Fn[Nat,Nat],destination:Fn[Nat,Nat],
        out:Fn[Nat,Nat],q:Nat)->Nat:
    match rows:
        case []: return out(q)
        case [i,*rest]:
            if keys(i)==0:
                return companion_rehash(rest,keys,values,destination,out,q)
            return companion_rehash(rest,keys,values,destination,
                lambda j:word(out,destination(i),values(i),j),q)

def removed_value(values:Fn[Nat,Nat],origin:Nat)->Nat:
    return values(origin)

def counts_after_remove(count:Nat)->Nat:
    return monus(count,1)

def head_needs_insert(probe:Probe)->Bool:
    match probe:
        case Hit(_): return False
        case _: return True

def head_update(probe:Probe,values:Fn[Nat,Nat],entry:Nat,q:Nat)->Nat:
    match probe:
        case Hit(slot): return word(values,slot,entry,q)
        case _: return values(q)

def reverse_allocated(malloc_ok:Bool,reverse_ok:Bool)->Nat:
    # Only a successful reverse insert publishes the allocation owner.
    return 1 if malloc_ok and reverse_ok else 0

def direct_free(malloc_ok:Bool,reverse_ok:Bool)->Nat:
    return 1 if malloc_ok and not reverse_ok else 0

def disabled_free(malloc_ok:Bool,reverse_ok:Bool,target_ok:Bool)->Nat:
    return reverse_allocated(malloc_ok,reverse_ok) if not target_ok else 0

def retained_entry(malloc_ok:Bool,reverse_ok:Bool,target_ok:Bool)->Nat:
    return reverse_allocated(malloc_ok,reverse_ok) if target_ok else 0
