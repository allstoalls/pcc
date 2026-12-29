"""After source-bound removal the same pointer's actual lookup misses.

Derive the first vacant physical slot from the decremented occupied count,
rather than from a supplied vacancy or an assumed tombstone representation.
The input is the exclusive, valid nonfull managed table and its canonical
old lookup invariant. The source guard for a negative lookup then makes a
second removal a no-write miss; concurrency remains a separate obligation.
"""
from __future__ import annotations

from pcc.proof.runtime import Nat, Fn, Pi, linear, rewrite
from pcc.proof.prelude import Eq, Refl, Both, And, Inl, Inr, Empty, absurd, trans, sym, cong, monus
from pcc.proof.arithmetic import nat_eq_true, nat_eq_of_eq, monus_back
from pcc.proof.loops import known
from pcc.proof.collector_refinement import true_is_false
from pcc.proof.allocator_probe_roster_source import physical_index, power_two, roster_from, occupancy, distance, zero_slot
from pcc.proof.allocator_probe_roster import physical_inside, nonfull_probe_bound
from pcc.proof.allocator_hash_probe_source import Hit, Vacancy
from pcc.proof.managed_pointer_rehash_source import managed_probe
from pcc.proof.managed_pointer_remove_scan import actual_nonfull_removal_count, strict_after
from pcc.proof.managed_pointer_remove_reachability import first_zero_offset, first_zero_prefix
from pcc.proof.managed_pointer_remove_registry import removed_words, selected_identity_absent


def managed_first_empty(bits: Nat,home: Nat,t: Nat,n: Nat,read: Fn[Nat,Nat],key: Nat,z: Nat,
        h: Eq[home<power_two(bits),True],bound: Eq[t+n<=power_two(bits),True],
        ahead: Eq[t<=z,True],available: Eq[z<t+n,True],
        empty: Eq[read(physical_index(bits,home,z)),0],
        prefix: Pi[Nat,lambda k:Fn[Eq[t<=k,True],Fn[Eq[k<z,True],
            Eq[read(physical_index(bits,home,k))==0,False]]]],
        absent: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Eq[read(q)==key,False]]]) -> Eq[
        managed_probe(roster_from(bits,home,t,n),read,key),Vacancy(physical_index(bits,home,z))]:
    match n:
        case 0:
            impossible: Empty=linear(ahead,available)
            return absurd(impossible)
        case _:
            match known(t==z):
                case Inl(same):
                    at=nat_eq_true(t,z,same)
                    zero=trans(cong(lambda i:read(physical_index(bits,home,i)),at),empty)
                    return rewrite(nat_eq_of_eq(read(physical_index(bits,home,t)),0,zero),
                        cong(Vacancy,cong(lambda i:physical_index(bits,home,i),at)))
                case Inr(apart):
                    later=strict_after(t,z,ahead,apart)
                    before: Eq[t<z,True]=linear(later)
                    live=prefix(t)(linear())(before)
                    index=physical_index(bits,home,t)
                    inside=physical_inside(bits,home,t,h,linear(available,ahead,bound))
                    miss=absent(index)(inside)
                    return rewrite(live,rewrite(miss,managed_first_empty(bits,home,t+1,n-1,read,key,z,h,
                        linear(bound),later,linear(available),empty,
                        lambda k:lambda after:lambda before:prefix(k)(linear(after))(before),absent)))


def nonfull_absent_exact_vacancy(bits: Nat,home: Nat,read: Fn[Nat,Nat],key: Nat,
        h: Eq[home<power_two(bits),True],nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        absent: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Eq[read(q)==key,False]]]) -> And[
        Eq[managed_probe(roster_from(bits,home,0,power_two(bits)),read,key),
            Vacancy(physical_index(bits,home,first_zero_offset(bits,home,0,power_two(bits),read)))],
        And[Eq[physical_index(bits,home,first_zero_offset(bits,home,0,power_two(bits),read))<power_two(bits),True],
            Eq[read(physical_index(bits,home,first_zero_offset(bits,home,0,power_two(bits),read))),0]]]:
    cap=power_two(bits)
    z=distance(cap,home,zero_slot(read,cap))
    first=first_zero_offset(bits,home,0,cap,read)
    match nonfull_probe_bound(bits,home,read,h,nonfull):
        case Both(inside,empty):
            match first_zero_prefix(bits,home,0,cap,read,z,linear(),linear(inside),empty):
                case Both(after,Both(before,Both(first_empty,prefix))):
                    first_inside: Eq[first<cap,True]=linear(before,inside)
                    return Both(managed_first_empty(bits,home,0,cap,read,key,first,h,linear(),
                        after,linear(first_inside),first_empty,prefix,absent),
                        Both(physical_inside(bits,home,first,h,first_inside),first_empty))


def removed_lookup_vacancy(bits: Nat,origin: Nat,read: Fn[Nat,Nat],home: Fn[Nat,Nat],
        o: Eq[origin<power_two(bits),True],nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        origin_live: Eq[read(origin)==0,False],
        homes: Pi[Nat,lambda key:Eq[home(key)<power_two(bits),True]],
        hits: Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Fn[Eq[read(q)==0,False],
            Eq[managed_probe(roster_from(bits,home(read(q)),0,power_two(bits)),read,read(q)),Hit(q)]]]]) -> And[
        Eq[managed_probe(roster_from(bits,home(read(origin)),0,power_two(bits)),
            lambda q:removed_words(bits,origin,read,home,q),read(origin)),
            Vacancy(physical_index(bits,home(read(origin)),first_zero_offset(bits,home(read(origin)),0,power_two(bits),
                lambda q:removed_words(bits,origin,read,home,q))))],
        And[Eq[physical_index(bits,home(read(origin)),first_zero_offset(bits,home(read(origin)),0,power_two(bits),
                lambda q:removed_words(bits,origin,read,home,q)))<power_two(bits),True],
            Eq[removed_words(bits,origin,read,home,physical_index(bits,home(read(origin)),
                first_zero_offset(bits,home(read(origin)),0,power_two(bits),lambda q:removed_words(bits,origin,read,home,q)))),0]]]:
    cap=power_two(bits)
    key=read(origin)
    final: Fn[Nat,Nat]=lambda q:removed_words(bits,origin,read,home,q)
    count=occupancy(read,cap)
    match actual_nonfull_removal_count(bits,origin,read,home,count,o,nonfull,origin_live,Refl()):
        case Both(_,correct):
            final_nonfull: Eq[occupancy(final,cap)<cap,True]=linear(correct,nonfull)
            return nonfull_absent_exact_vacancy(bits,home(key),final,key,homes(key),final_nonfull,
                lambda q:lambda qi:selected_identity_absent(bits,origin,read,home,o,nonfull,origin_live,hits,q,qi))
