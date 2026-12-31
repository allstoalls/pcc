"""Resident physical-storage invariant across exact index mutation.

The proof is for the same stable authoritative registry words and the
same physical allocation identity. Actual owner/lock admission and
publish/retire lifetime witnesses remain required at each source call.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,rewrite
from pcc.proof.prelude import Eq,Refl,Inl,Inr,Both,cong,sym,trans
from pcc.proof.collector_refinement import look
from pcc.proof.allocator_rehash_source import word
from pcc.proof.allocator_rehash import word_other
from pcc.proof.allocator_hash_probe_source import Hit
from pcc.proof.allocator_probe_roster_source import power_two,occupancy,roster_from
from pcc.proof.allocator_bind_probe_result import found
from pcc.proof.managed_pointer_rehash_source import managed_words,managed_probe
from pcc.proof.managed_pointer_remove_registry import removed_words,selected_identity_absent,no_new_identity
from pcc.proof.managed_registry_live import found_resident_is_live

def update_resident_live(read: Fn[Nat,Nat],slot: Nat,key: Nat,live: Fn[Nat,Bool],
        prior: Pi[Nat,lambda q:Fn[Eq[read(q)==0,False],Eq[live(read(q)),True]]],
        new: Eq[live(key),True],query: Nat,
        nonzero: Eq[word(read,slot,key,query)==0,False]) -> Eq[live(word(read,slot,key,query)),True]:
    match look(query==slot):
        case Inl(here): return rewrite(here,new)
        case Inr(away):
            eq=word_other(read,slot,key,query,away)
            nz=trans(sym(cong(lambda v:v==0,eq)),nonzero)
            return trans(cong(live,eq),prior(query)(nz))

def skipped_copy(i: Nat,rest: list[Nat],keys: Fn[Nat,Nat],destination: Fn[Nat,Nat],read: Fn[Nat,Nat],
        query: Nat,empty: Eq[keys(i)==0,True]) -> Eq[
        managed_words([i,*rest],keys,destination,read,query),managed_words(rest,keys,destination,read,query)]:
    return rewrite(empty,Refl())

def copied_step(i: Nat,rest: list[Nat],keys: Fn[Nat,Nat],destination: Fn[Nat,Nat],read: Fn[Nat,Nat],
        query: Nat,occupied: Eq[keys(i)==0,False]) -> Eq[
        managed_words([i,*rest],keys,destination,read,query),
        managed_words(rest,keys,destination,lambda q:word(read,destination(i),keys(i),q),query)]:
    return rewrite(occupied,Refl())

def copy_residents(rows: list[Nat],keys: Fn[Nat,Nat],destination: Fn[Nat,Nat],read: Fn[Nat,Nat],live: Fn[Nat,Bool],
        prior: Pi[Nat,lambda q:Fn[Eq[keys(q)==0,False],Eq[live(keys(q)),True]]],
        current: Pi[Nat,lambda q:Fn[Eq[read(q)==0,False],Eq[live(read(q)),True]]],
        query: Nat,nonzero: Eq[managed_words(rows,keys,destination,read,query)==0,False]) -> Eq[
        live(managed_words(rows,keys,destination,read,query)),True]:
    match rows:
        case []: return current(query)(nonzero)
        case [i,*rest]:
            match look(keys(i)==0):
                case Inl(empty):
                    eq=skipped_copy(i,rest,keys,destination,read,query,empty)
                    nz=trans(sym(cong(lambda v:v==0,eq)),nonzero)
                    return trans(cong(live,eq),copy_residents(rest,keys,destination,read,live,prior,current,query,nz))
                case Inr(occupied):
                    next_read: Fn[Nat,Nat]=lambda q:word(read,destination(i),keys(i),q)
                    next_live: Pi[Nat,lambda q:Fn[Eq[next_read(q)==0,False],Eq[live(next_read(q)),True]]]=lambda q:lambda resident_nonzero:update_resident_live(read,destination(i),keys(i),live,current,prior(i)(occupied),q,resident_nonzero)
                    eq=copied_step(i,rest,keys,destination,read,query,occupied)
                    nz=trans(sym(cong(lambda v:v==0,eq)),nonzero)
                    return trans(cong(live,eq),copy_residents(rest,keys,destination,next_read,live,prior,next_live,query,nz))

def released_live(live: Fn[Nat,Bool],retired: Nat,key: Nat)->Bool:
    return False if key==retired else live(key)

def remove_and_release_preserves_residents(bits: Nat,origin: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        live: Fn[Nat,Bool],inside: Eq[origin<power_two(bits),True],
        nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        selected: Eq[read(origin)==0,False],
        hits: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Fn[Eq[read(q)==0,False],
            Eq[managed_probe(roster_from(bits,home(read(q)),0,power_two(bits)),read,read(q)),Hit(q)]]]],
        residents: Pi[Nat,lambda q:Fn[Eq[read(q)==0,False],Eq[live(read(q)),True]]],
        query: Nat,bound: Eq[query<power_two(bits),True],
        nonzero: Eq[removed_words(bits,origin,read,home,query)==0,False]) -> Eq[
        released_live(live,read(origin),removed_words(bits,origin,read,home,query)),True]:
    key=removed_words(bits,origin,read,home,query)
    other=selected_identity_absent(bits,origin,read,home,inside,nonfull,selected,hits,query,bound)
    match no_new_identity(bits,origin,read,home,inside,nonfull,selected,hits,query,bound,nonzero):
        case Both(_,old_hit):
            exact: Eq[found(managed_probe(roster_from(bits,home(key),0,power_two(bits)),read,key)),True]=trans(cong(found,old_hit),Refl())
            return rewrite(other,found_resident_is_live(roster_from(bits,home(key),0,power_two(bits)),read,key,live,residents,exact))
