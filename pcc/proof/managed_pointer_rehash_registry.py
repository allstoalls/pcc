"""Canonical lookup and uniqueness of every live new private rehash slot.

The production copy loop is source-bound by managed_pointer_rehash_source.
Its exact probe destinations and preservation of old hits are already
proved in managed_pointer_rehash. Here the inverse (new resident -> canonical
hit) and uniqueness follow from the full private fold, not an assumed final
lookup invariant. Publication, concurrent readers and allocator lifetime are
separate obligations; this is the stable successful private copy cut.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat, Fn, Pi, rewrite, linear
from pcc.proof.prelude import Eq, Nothing, Refl, trans, sym, cong
from pcc.proof.allocator_hash_probe_source import Hit, probe
from pcc.proof.allocator_probe_roster_source import power_two, roster_from
from pcc.proof.allocator_rehash_source import actual_words, live, origin, origin_value
from pcc.proof.allocator_rehash import exact_origin
from pcc.proof.allocator_rehash_deterministic import destinations
from pcc.proof.allocator_reserve_source import physical_rows
from pcc.proof.allocator_rehash_fold_reachability import all_copied_slots_reachable
from pcc.proof.managed_pointer_rehash import probe_agrees, words_agree, managed_private_probe
from pcc.proof.managed_pointer_rehash_source import managed_words, managed_probe
from pcc.proof.managed_pointer_remove_registry import managed_hits_distinct


def rehashed_words(limit: Nat,keys: Fn[Nat,Nat],bits: Nat,new_home: Fn[Nat,Nat],q: Nat) -> Nat:
    return managed_words(physical_rows(limit),keys,
        lambda i:destinations(limit,keys,bits,lambda j:new_home(keys(j)),i),lambda _:0,q)


def rehashed_registry_hit(limit: Nat,keys: Fn[Nat,Nat],bits: Nat,new_home: Fn[Nat,Nat],
        old_roster: Fn[Nat,list[Nat]],capacity: Eq[limit<=power_two(bits),True],
        homes: Pi[Nat,lambda i:Fn[Eq[i<limit,True],Eq[new_home(keys(i))<power_two(bits),True]]],
        no_marker: Pi[Nat,lambda q:Eq[keys(q)==1,False]],
        reachable: Pi[Nat,lambda q:Fn[Eq[q<limit,True],Eq[live(keys(q)),True],
            Eq[managed_probe(old_roster(keys(q)),keys,keys(q)),Hit(q)]]],
        query: Nat,resident: Eq[live(rehashed_words(limit,keys,bits,new_home,query)),True]) -> Eq[
        managed_probe(roster_from(bits,new_home(rehashed_words(limit,keys,bits,new_home,query)),0,power_two(bits)),
            lambda q:rehashed_words(limit,keys,bits,new_home,q),rehashed_words(limit,keys,bits,new_home,query)),Hit(query)]:
    destination: Fn[Nat,Nat]=lambda i:destinations(limit,keys,bits,lambda j:new_home(keys(j)),i)
    final: Fn[Nat,Nat]=lambda q:rehashed_words(limit,keys,bits,new_home,q)
    old: Fn[Nat,Nat]=lambda q:actual_words(physical_rows(limit),keys,keys,destination,lambda _:0,q)
    same=words_agree(physical_rows(limit),keys,destination,lambda _:0,query,no_marker)
    old_live: Eq[live(old(query)),True]=trans(sym(cong(live,same)),resident)
    old_hit: Pi[Nat,lambda q:Fn[Eq[q<limit,True],Eq[live(keys(q)),True],
        Eq[probe(old_roster(keys(q)),keys,keys(q),Nothing()),Hit(q)]]]=lambda q:lambda b:lambda l:trans(
            sym(probe_agrees(old_roster(keys(q)),keys,keys(q),no_marker)),reachable(q)(b)(l))
    hit=all_copied_slots_reachable(limit,limit,query,keys,bits,new_home,old_roster,linear(),capacity,homes,old_hit,old_live)
    projected=managed_private_probe(physical_rows(limit),keys,destination,
        roster_from(bits,new_home(final(query)),0,power_two(bits)),final(query),no_marker)
    return trans(projected,trans(cong(lambda k:probe(roster_from(bits,new_home(k),0,power_two(bits)),old,k,Nothing()),same),hit))


def rehashed_registry_unique(limit: Nat,keys: Fn[Nat,Nat],bits: Nat,new_home: Fn[Nat,Nat],
        old_roster: Fn[Nat,list[Nat]],capacity: Eq[limit<=power_two(bits),True],
        homes: Pi[Nat,lambda i:Fn[Eq[i<limit,True],Eq[new_home(keys(i))<power_two(bits),True]]],
        no_marker: Pi[Nat,lambda q:Eq[keys(q)==1,False]],
        reachable: Pi[Nat,lambda q:Fn[Eq[q<limit,True],Eq[live(keys(q)),True],
            Eq[managed_probe(old_roster(keys(q)),keys,keys(q)),Hit(q)]]],
        i: Nat,j: Nat,apart: Eq[i==j,False],
        ilive: Eq[live(rehashed_words(limit,keys,bits,new_home,i)),True],
        jlive: Eq[live(rehashed_words(limit,keys,bits,new_home,j)),True]) -> Eq[
        rehashed_words(limit,keys,bits,new_home,i)==rehashed_words(limit,keys,bits,new_home,j),False]:
    final: Fn[Nat,Nat]=lambda q:rehashed_words(limit,keys,bits,new_home,q)
    return managed_hits_distinct(bits,final,new_home,i,j,apart,
        rehashed_registry_hit(limit,keys,bits,new_home,old_roster,capacity,homes,no_marker,reachable,i,ilive),
        rehashed_registry_hit(limit,keys,bits,new_home,old_roster,capacity,homes,no_marker,reachable,j,jlive))


def rehashed_registry_origin(limit: Nat,keys: Fn[Nat,Nat],bits: Nat,new_home: Fn[Nat,Nat],query: Nat,
        no_marker: Pi[Nat,lambda q:Eq[keys(q)==1,False]]) -> Eq[
        rehashed_words(limit,keys,bits,new_home,query),origin_value(origin(physical_rows(limit),keys,
            lambda i:destinations(limit,keys,bits,lambda j:new_home(keys(j)),i),query,Nothing()),keys,0)]:
    destination: Fn[Nat,Nat]=lambda i:destinations(limit,keys,bits,lambda j:new_home(keys(j)),i)
    return trans(words_agree(physical_rows(limit),keys,destination,lambda _:0,query,no_marker),
        exact_origin(physical_rows(limit),keys,keys,destination,lambda _:0,query,0,Nothing(),Refl()))
