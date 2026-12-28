"""Connect the old stable-table invariant to the actual private grow loop.

Old live-key uniqueness is derived from the canonical old-table probe.
The deterministic growing-table destination is an actual successful vacancy
in the copied prefix, not an externally supplied placement or a result-tag
assumption. Each live row is inserted and reachable; every previously reachable key
stays reachable. Global fold reachability and publication are separate steps.
"""
from __future__ import annotations

from pcc.proof.allocator_table_reachability import reachable_keys_unique
from pcc.proof.allocator_probe_roster import less_apart
from pcc.proof.allocator_rehash_induction import (
    physical_prefix_count, occupancy_within_rows, physical_prior_distinct,
    empty_probe_is_vacancy, selected_destination_inside, vacancy_index,
)
from pcc.proof.allocator_rehash_deterministic import destinations, deterministic_selected, probe_reads_agree
from pcc.proof.allocator_rehash import prefix_probe_finds_unused_slot, no_tombstones, word_here, word_other, empty_slot_does_not_overlap, append_live_word
from pcc.proof.allocator_reserve import actual_rehash_count_bound
from pcc.proof.allocator_reserve_source import physical_rows
from pcc.proof.allocator_rehash_source import actual_words, actual_count, live, word
from pcc.proof.allocator_probe_roster_source import power_two, occupancy, roster_from, vacancy_is_empty
from pcc.proof.allocator_hash_probe_source import probe, Hit, Vacancy
from pcc.proof.allocator_bind_probe_result import found
from pcc.proof.allocator_probe_roster_source import vacant
from pcc.proof.loops import known
from pcc.proof.arithmetic import band_left, not_true, nat_eq_of_eq, nat_eq_true, nat_eq_refl
from pcc.proof.collector_refinement import differ, true_is_false
from pcc.proof.prelude import Eq, Refl, Both, And, Nothing, Inl, Inr, absurd, cong, sym, trans
from pcc.proof.lists import append
from pcc.proof.runtime import Nat, Fn, Pi, linear, rewrite


def prior_resident_distinct(keys: Fn[Nat,Nat],old_roster: Fn[Nat,list[Nat]],limit: Nat,i: Nat,j: Nat,
        bound: Eq[i<limit,True],earlier: Eq[j<i,True],current_live: Eq[live(keys(i)),True],
        earlier_live: Eq[live(keys(j)),True],
        reachable: Pi[Nat,lambda q:Fn[Eq[q<limit,True],Eq[live(keys(q)),True],
            Eq[probe(old_roster(keys(q)),keys,keys(q),Nothing()),Hit(q)]]]) -> Eq[keys(j)==keys(i),False]:
    return reachable_keys_unique(old_roster,keys,j,i,less_apart(j,i,earlier),
        reachable(j)(linear(earlier,bound))(earlier_live),reachable(i)(bound)(current_live))


def copied_prefix_count_from_reachability(n: Nat,limit: Nat,keys: Fn[Nat,Nat],bits: Nat,home: Fn[Nat,Nat],
        old_roster: Fn[Nat,list[Nat]],extent: Eq[n<=limit,True],capacity: Eq[limit<=power_two(bits),True],
        homes: Pi[Nat,lambda i:Fn[Eq[i<limit,True],Eq[home(i)<power_two(bits),True]]],
        reachable: Pi[Nat,lambda q:Fn[Eq[q<limit,True],Eq[live(keys(q)),True],
            Eq[probe(old_roster(keys(q)),keys,keys(q),Nothing()),Hit(q)]]]) -> Eq[
        occupancy(lambda q:actual_words(physical_rows(n),keys,keys,
            lambda i:destinations(limit,keys,bits,home,i),lambda _:0,q),power_two(bits)),
        actual_count(physical_rows(n),keys,0)]:
    distinct: Pi[Nat,lambda i:Fn[Eq[i<limit,True],Fn[Eq[live(keys(i)),True],
            Pi[Nat,lambda j:Fn[Eq[j<i,True],Fn[Eq[live(keys(j)),True],Eq[keys(j)==keys(i),False]]]]]]] = lambda i:lambda bound:lambda current:lambda j:lambda earlier:lambda resident:prior_resident_distinct(
        keys,old_roster,limit,i,j,bound,earlier,current,resident,reachable)
    return physical_prefix_count(n,limit,keys,lambda i:destinations(limit,keys,bits,home,i),bits,home,
        extent,capacity,homes,distinct,lambda i:lambda bound:lambda copy:deterministic_selected(
            limit,i,keys,bits,home,bound,copy))


def copied_row_actual_vacancy(limit: Nat,i: Nat,keys: Fn[Nat,Nat],bits: Nat,home: Fn[Nat,Nat],
        old_roster: Fn[Nat,list[Nat]],bound: Eq[i<limit,True],capacity: Eq[limit<=power_two(bits),True],
        copy: Eq[live(keys(i)),True],
        homes: Pi[Nat,lambda j:Fn[Eq[j<limit,True],Eq[home(j)<power_two(bits),True]]],
        reachable: Pi[Nat,lambda q:Fn[Eq[q<limit,True],Eq[live(keys(q)),True],
            Eq[probe(old_roster(keys(q)),keys,keys(q),Nothing()),Hit(q)]]]) -> And[
        Eq[probe(roster_from(bits,home(i),0,power_two(bits)),
            lambda q:actual_words(physical_rows(i),keys,keys,
                lambda j:destinations(limit,keys,bits,home,j),lambda _:0,q),keys(i),Nothing()),
            Vacancy(destinations(limit,keys,bits,home,i))],
        And[Eq[destinations(limit,keys,bits,home,i)<power_two(bits),True],
            Eq[actual_words(physical_rows(i),keys,keys,lambda j:destinations(limit,keys,bits,home,j),lambda _:0,
                destinations(limit,keys,bits,home,i)),0]]]:
    destination: Fn[Nat,Nat] = lambda j:destinations(limit,keys,bits,home,j)
    rows=physical_rows(i)
    read: Fn[Nat,Nat] = lambda q:actual_words(rows,keys,keys,destination,lambda _:0,q)
    prior=copied_prefix_count_from_reachability(i,limit,keys,bits,home,old_roster,linear(bound),
        capacity,homes,reachable)
    room: Eq[actual_count(rows,keys,0)<power_two(bits),True] = linear(
        actual_rehash_count_bound(keys,i),occupancy_within_rows(keys,i),bound,capacity)
    nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True] = linear(prior,room)
    nonzero=not_true(keys(i)==0,band_left(not(keys(i)==0),not(keys(i)==1),copy))
    reversed_nonzero = differ(0,keys(i),lambda e:true_is_false(keys(i)==0,
        nat_eq_of_eq(keys(i),0,sym(e)),nonzero))
    different=physical_prior_distinct(i,keys,keys(i),lambda j:lambda earlier:lambda resident:
        prior_resident_distinct(keys,old_roster,limit,i,j,bound,earlier,copy,resident,reachable))
    empty=prefix_probe_finds_unused_slot(rows,keys,destination,bits,home(i),keys(i),homes(i)(bound),
        nonfull,different,reversed_nonzero)
    result=probe(roster_from(bits,home(i),0,power_two(bits)),read,keys(i),Nothing())
    vacancy=trans(empty_probe_is_vacancy(result,read,empty),cong(Vacancy,
        deterministic_selected(limit,i,keys,bits,home,bound,copy)))
    location=selected_destination_inside(rows,keys,destination,bits,home(i),keys(i),
        destination(i),homes(i)(bound),vacancy)
    empty_at: Eq[read(destination(i))==0,True] = trans(sym(cong(lambda v:vacancy_is_empty(v,read),vacancy)),empty)
    return Both(vacancy,Both(location,nat_eq_true(read(destination(i)),0,empty_at)))



def fresh_word_hit(roster: list[Nat],read: Fn[Nat,Nat],slot: Nat,key: Nat,
        no_tomb: Pi[Nat,lambda q:Eq[read(q)==1,False]],nonzero: Eq[key==0,False],
        empty: Eq[read(slot),0],chosen: Eq[probe(roster,read,key,Nothing()),Vacancy(slot)]) -> Eq[
        probe(roster,lambda q:word(read,slot,key,q),key,Nothing()),Hit(slot)]:
    match roster:
        case []:
            return absurd(true_is_false(False,cong(vacant,chosen),Refl()))
        case [i,*rest]:
            current: Fn[Nat,Nat] = lambda q:word(read,slot,key,q)
            match known(read(i)==0):
                case Inl(zero):
                    first: Eq[probe(roster,read,key,Nothing()),Vacancy(i)] = rewrite(zero,Refl())
                    same=cong(vacancy_index,trans(sym(first),chosen))
                    value: Eq[current(i),key] = rewrite(same,word_here(read,slot,key))
                    next_nonzero: Eq[current(i)==0,False] = rewrite(value,nonzero)
                    next_match: Eq[current(i)==key,True] = rewrite(value,nat_eq_refl(key))
                    hit: Eq[probe(roster,current,key,Nothing()),Hit(i)] = rewrite(next_nonzero,rewrite(next_match,Refl()))
                    return trans(hit,cong(Hit,same))
                case Inr(old_nonzero):
                    match known(read(i)==key):
                        case Inl(hit):
                            first: Eq[probe(roster,read,key,Nothing()),Hit(i)] = rewrite(old_nonzero,rewrite(hit,Refl()))
                            return absurd(true_is_false(False,cong(vacant,trans(sym(first),chosen)),Refl()))
                        case Inr(miss):
                            first: Eq[probe(roster,read,key,Nothing()),probe(rest,read,key,Nothing())] = rewrite(old_nonzero,rewrite(miss,rewrite(no_tomb(i),Refl())))
                            apart=empty_slot_does_not_overlap(read,slot,i,empty,old_nonzero)
                            unchanged=word_other(read,slot,key,i,apart)
                            next_nonzero: Eq[current(i)==0,False] = rewrite(unchanged,old_nonzero)
                            next_miss: Eq[current(i)==key,False] = rewrite(unchanged,miss)
                            next_tomb: Eq[current(i)==1,False] = rewrite(unchanged,no_tomb(i))
                            step: Eq[probe(roster,current,key,Nothing()),probe(rest,current,key,Nothing())] = rewrite(next_nonzero,rewrite(next_miss,rewrite(next_tomb,Refl())))
                            return trans(step,fresh_word_hit(rest,read,slot,key,no_tomb,nonzero,empty,trans(sym(first),chosen)))



def fresh_word_keeps_hit(roster: list[Nat],read: Fn[Nat,Nat],slot: Nat,key: Nat,target: Nat,index: Nat,
        no_tomb: Pi[Nat,lambda q:Eq[read(q)==1,False]],empty: Eq[read(slot),0],
        prior: Eq[probe(roster,read,target,Nothing()),Hit(index)]) -> Eq[
        probe(roster,lambda q:word(read,slot,key,q),target,Nothing()),Hit(index)]:
    match roster:
        case []:
            return absurd(true_is_false(False,cong(found,prior),Refl()))
        case [i,*rest]:
            current: Fn[Nat,Nat] = lambda q:word(read,slot,key,q)
            match known(read(i)==0):
                case Inl(zero):
                    first: Eq[probe(roster,read,target,Nothing()),Vacancy(i)] = rewrite(zero,Refl())
                    return absurd(true_is_false(False,cong(found,trans(sym(first),prior)),Refl()))
                case Inr(nonzero):
                    apart=empty_slot_does_not_overlap(read,slot,i,empty,nonzero)
                    unchanged=word_other(read,slot,key,i,apart)
                    current_nonzero: Eq[current(i)==0,False] = rewrite(unchanged,nonzero)
                    match known(read(i)==target):
                        case Inl(hit):
                            first: Eq[probe(roster,read,target,Nothing()),Hit(i)] = rewrite(nonzero,rewrite(hit,Refl()))
                            current_hit: Eq[current(i)==target,True] = rewrite(unchanged,hit)
                            selected: Eq[probe(roster,current,target,Nothing()),Hit(i)] = rewrite(current_nonzero,rewrite(current_hit,Refl()))
                            return trans(selected,trans(sym(first),prior))
                        case Inr(miss):
                            first: Eq[probe(roster,read,target,Nothing()),probe(rest,read,target,Nothing())] = rewrite(nonzero,rewrite(miss,rewrite(no_tomb(i),Refl())))
                            current_miss: Eq[current(i)==target,False] = rewrite(unchanged,miss)
                            current_tomb: Eq[current(i)==1,False] = rewrite(unchanged,no_tomb(i))
                            next_probe: Eq[probe(roster,current,target,Nothing()),probe(rest,current,target,Nothing())] = rewrite(current_nonzero,rewrite(current_miss,rewrite(current_tomb,Refl())))
                            return trans(next_probe,fresh_word_keeps_hit(rest,read,slot,key,target,index,no_tomb,empty,trans(sym(first),prior)))


def copied_row_preserves_reachability(limit: Nat,i: Nat,keys: Fn[Nat,Nat],bits: Nat,home: Fn[Nat,Nat],
        old_roster: Fn[Nat,list[Nat]],bound: Eq[i<limit,True],capacity: Eq[limit<=power_two(bits),True],
        copy: Eq[live(keys(i)),True],
        homes: Pi[Nat,lambda j:Fn[Eq[j<limit,True],Eq[home(j)<power_two(bits),True]]],
        reachable: Pi[Nat,lambda q:Fn[Eq[q<limit,True],Eq[live(keys(q)),True],
            Eq[probe(old_roster(keys(q)),keys,keys(q),Nothing()),Hit(q)]]],
        survivor_roster: list[Nat],target: Nat,index: Nat,
        survivor: Eq[probe(survivor_roster,
            lambda q:actual_words(physical_rows(i),keys,keys,lambda j:destinations(limit,keys,bits,home,j),lambda _:0,q),
            target,Nothing()),Hit(index)]) -> And[
        Eq[probe(roster_from(bits,home(i),0,power_two(bits)),
            lambda q:actual_words(append(physical_rows(i),[i]),keys,keys,
                lambda j:destinations(limit,keys,bits,home,j),lambda _:0,q),keys(i),Nothing()),
            Hit(destinations(limit,keys,bits,home,i))],
        Eq[probe(survivor_roster,lambda q:actual_words(append(physical_rows(i),[i]),keys,keys,
            lambda j:destinations(limit,keys,bits,home,j),lambda _:0,q),target,Nothing()),Hit(index)]]:
    rows=physical_rows(i)
    destination: Fn[Nat,Nat] = lambda j:destinations(limit,keys,bits,home,j)
    read: Fn[Nat,Nat] = lambda q:actual_words(rows,keys,keys,destination,lambda _:0,q)
    updated: Fn[Nat,Nat] = lambda q:word(read,destination(i),keys(i),q)
    copied: Fn[Nat,Nat] = lambda q:actual_words(append(rows,[i]),keys,keys,destination,lambda _:0,q)
    no_tomb: Pi[Nat,lambda q:Eq[read(q)==1,False]] = lambda q:no_tombstones(rows,keys,destination,lambda _:0,q,Refl())
    same: Pi[Nat,lambda q:Eq[copied(q),updated(q)]] = lambda q:append_live_word(rows,i,keys,keys,destination,q,copy)
    new_roster=roster_from(bits,home(i),0,power_two(bits))
    nonzero=not_true(keys(i)==0,band_left(not(keys(i)==0),not(keys(i)==1),copy))
    match copied_row_actual_vacancy(limit,i,keys,bits,home,old_roster,bound,capacity,copy,homes,reachable):
        case Both(vacancy,Both(location,empty)):
            new_found=fresh_word_hit(new_roster,read,destination(i),keys(i),no_tomb,nonzero,empty,vacancy)
            old_found=fresh_word_keeps_hit(survivor_roster,read,destination(i),keys(i),target,index,no_tomb,empty,survivor)
            return Both(trans(probe_reads_agree(new_roster,copied,updated,keys(i),Nothing(),same),new_found),
                trans(probe_reads_agree(survivor_roster,copied,updated,target,Nothing(),same),old_found))



def copied_first_or_later_key_hit(limit: Nat,i: Nat,keys: Fn[Nat,Nat],bits: Nat,home: Fn[Nat,Nat],
        old_roster: Fn[Nat,list[Nat]],bound: Eq[i<limit,True],capacity: Eq[limit<=power_two(bits),True],
        copy: Eq[live(keys(i)),True],
        homes: Pi[Nat,lambda j:Fn[Eq[j<limit,True],Eq[home(j)<power_two(bits),True]]],
        reachable: Pi[Nat,lambda q:Fn[Eq[q<limit,True],Eq[live(keys(q)),True],
            Eq[probe(old_roster(keys(q)),keys,keys(q),Nothing()),Hit(q)]]]) -> Eq[
        probe(roster_from(bits,home(i),0,power_two(bits)),
            lambda q:actual_words(append(physical_rows(i),[i]),keys,keys,
                lambda j:destinations(limit,keys,bits,home,j),lambda _:0,q),keys(i),Nothing()),
            Hit(destinations(limit,keys,bits,home,i))]:
    rows=physical_rows(i)
    destination: Fn[Nat,Nat] = lambda j:destinations(limit,keys,bits,home,j)
    read: Fn[Nat,Nat] = lambda q:actual_words(rows,keys,keys,destination,lambda _:0,q)
    updated: Fn[Nat,Nat] = lambda q:word(read,destination(i),keys(i),q)
    copied: Fn[Nat,Nat] = lambda q:actual_words(append(rows,[i]),keys,keys,destination,lambda _:0,q)
    no_tomb: Pi[Nat,lambda q:Eq[read(q)==1,False]] = lambda q:no_tombstones(rows,keys,destination,lambda _:0,q,Refl())
    same: Pi[Nat,lambda q:Eq[copied(q),updated(q)]] = lambda q:append_live_word(rows,i,keys,keys,destination,q,copy)
    new_roster=roster_from(bits,home(i),0,power_two(bits))
    nonzero=not_true(keys(i)==0,band_left(not(keys(i)==0),not(keys(i)==1),copy))
    match copied_row_actual_vacancy(limit,i,keys,bits,home,old_roster,bound,capacity,copy,homes,reachable):
        case Both(vacancy,Both(location,empty)):
            found_new=fresh_word_hit(new_roster,read,destination(i),keys(i),no_tomb,nonzero,empty,vacancy)
            return trans(probe_reads_agree(new_roster,copied,updated,keys(i),Nothing(),same),found_new)
