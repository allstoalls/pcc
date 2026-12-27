"""A private rehash prefix step preserves the exact physical occupancy.

Combines the source-bound grow writes, cyclic probe, and reserve's physical
count, then inducts over the entire physical roster. It derives prefix
capacity and distinctness from the old-table extent and pairwise live-key
uniqueness. Masked homes, actual selected vacancies and their bounds are
explicit premises; the caller's old-table invariant and concurrent lifetime
are not yet discharged.
"""
from __future__ import annotations

from pcc.proof.allocator_rehash import (
    append_count, append_words, append_live_count, append_live_word, prior_keys_differ,
    prefix_probe_finds_unused_slot, prefix_probe_destination_disjoint,
)
from pcc.proof.allocator_rehash_source import actual_count, actual_words, live, untouched, word
from pcc.proof.allocator_reserve import occupancy_fill_empty, actual_rehash_count_bound
from pcc.proof.allocator_reserve_source import physical_rows
from pcc.proof.allocator_probe_roster_source import power_two, occupancy, roster_from, vacancy_is_empty
from pcc.proof.allocator_hash_probe_source import probe, Vacancy
from pcc.proof.arithmetic import band_left, band_right, not_true, nat_eq_true, nat_eq_of_eq
from pcc.proof.collector_refinement import differ, true_is_false
from pcc.proof.loops import known
from pcc.proof.lists import append
from pcc.proof.prelude import Eq, Refl, Inl, Inr, And, Both, Nothing, cong, trans, sym
from pcc.proof.runtime import Fn, Pi, Nat, linear, rewrite


def occupancy_agrees(n: Nat,read: Fn[Nat,Nat],other: Fn[Nat,Nat],
        same: Pi[Nat,lambda i:Eq[read(i),other(i)]]) -> Eq[occupancy(read,n),occupancy(other,n)]:
    match n:
        case 0:
            return Refl()
        case _:
            prior = occupancy_agrees(n-1,read,other,same)
            match known(other(n-1)==0):
                case Inl(zero):
                    return rewrite(same(n-1),rewrite(zero,prior))
                case Inr(nonzero):
                    return rewrite(same(n-1),rewrite(nonzero,linear(prior)))


def extend_live_prefix(rows: list[Nat],i: Nat,keys: Fn[Nat,Nat],destination: Fn[Nat,Nat],
        bits: Nat,home: Nat,home_inside: Eq[home<power_two(bits),True],
        room: Eq[actual_count(rows,keys,0)<power_two(bits),True],
        count: Eq[occupancy(lambda q:actual_words(rows,keys,keys,destination,lambda _:0,q),
            power_two(bits)),actual_count(rows,keys,0)],
        copy: Eq[live(keys(i)),True],distinct: Eq[prior_keys_differ(rows,keys,keys(i)),True],
        nonzero: Eq[0==keys(i),False],
        inside: Eq[destination(i)<power_two(bits),True],
        selected: Eq[probe(roster_from(bits,home,0,power_two(bits)),
            lambda q:actual_words(rows,keys,keys,destination,lambda _:0,q),keys(i),Nothing()),
            Vacancy(destination(i))]) -> And[
        Eq[untouched(rows,keys,destination,destination(i)),True],
        Eq[occupancy(lambda q:actual_words(append(rows,[i]),keys,keys,destination,lambda _:0,q),
            power_two(bits)),actual_count(append(rows,[i]),keys,0)]]:
    read: Fn[Nat,Nat] = lambda q:actual_words(rows,keys,keys,destination,lambda _:0,q)
    target = keys(i)
    slot = destination(i)
    nonfull: Eq[occupancy(read,power_two(bits))<power_two(bits),True] = linear(count,room)
    vacancy = prefix_probe_finds_unused_slot(rows,keys,destination,bits,home,target,
        home_inside,nonfull,distinct,nonzero)
    same = cong(lambda result:vacancy_is_empty(result,read),selected)
    empty: Eq[read(slot),0] = nat_eq_true(read(slot),0,trans(sym(same),vacancy))
    positive = not_true(target==0,band_left(not(target==0),not(target==1),copy))
    updated: Fn[Nat,Nat] = lambda q:word(read,slot,target,q)
    prefix: Fn[Nat,Nat] = lambda q:actual_words(append(rows,[i]),keys,keys,destination,lambda _:0,q)
    equality: Pi[Nat,lambda q:Eq[prefix(q),updated(q)]] = lambda q:append_live_word(
        rows,i,keys,keys,destination,q,copy)
    exact = trans(occupancy_agrees(power_two(bits),prefix,updated,equality),
        occupancy_fill_empty(read,slot,target,power_two(bits),inside,empty,positive))
    return Both(prefix_probe_destination_disjoint(rows,keys,destination,bits,home,target,
        slot,home_inside,nonfull,distinct,nonzero,selected),
        trans(exact,trans(cong(lambda n:n+1,count),sym(append_live_count(rows,i,keys,copy)))))


def zero_occupancy(n: Nat) -> Eq[occupancy(lambda _:0,n),0]:
    match n:
        case 0:
            return Refl()
        case _:
            return zero_occupancy(n-1)


def empty_prefix_count(keys: Fn[Nat,Nat],destination: Fn[Nat,Nat],bits: Nat) -> Eq[
        occupancy(lambda q:actual_words([],keys,keys,destination,lambda _:0,q),power_two(bits)),
        actual_count([],keys,0)]:
    return zero_occupancy(power_two(bits))


def extend_skipped_prefix(rows: list[Nat],i: Nat,keys: Fn[Nat,Nat],destination: Fn[Nat,Nat],
        bits: Nat,skip: Eq[live(keys(i)),False],
        count: Eq[occupancy(lambda q:actual_words(rows,keys,keys,destination,lambda _:0,q),
            power_two(bits)),actual_count(rows,keys,0)]) -> Eq[
        occupancy(lambda q:actual_words(append(rows,[i]),keys,keys,destination,lambda _:0,q),
            power_two(bits)),actual_count(append(rows,[i]),keys,0)]:
    read: Fn[Nat,Nat] = lambda q:actual_words(rows,keys,keys,destination,lambda _:0,q)
    prefix: Fn[Nat,Nat] = lambda q:actual_words(append(rows,[i]),keys,keys,destination,lambda _:0,q)
    same: Pi[Nat,lambda q:Eq[prefix(q),read(q)]] = lambda q:trans(
        append_words(rows,[i],keys,keys,destination,lambda _:0,q),rewrite(skip,Refl()))
    unchanged: Eq[actual_count(append(rows,[i]),keys,0),actual_count(rows,keys,0)] = trans(
        append_count(rows,[i],keys,0),rewrite(skip,Refl()))
    return trans(occupancy_agrees(power_two(bits),prefix,read,same),trans(count,sym(unchanged)))


def occupancy_within_rows(read: Fn[Nat,Nat],n: Nat) -> Eq[occupancy(read,n)<=n,True]:
    match n:
        case 0:
            return Refl()
        case _:
            prior=occupancy_within_rows(read,n-1)
            match known(read(n-1)==0):
                case Inl(zero):
                    return rewrite(zero,linear(prior))
                case Inr(nonzero):
                    return rewrite(nonzero,linear(prior))


def prior_keys_append(rows: list[Nat],tail: list[Nat],keys: Fn[Nat,Nat],target: Nat,
        first: Eq[prior_keys_differ(rows,keys,target),True],
        later: Eq[prior_keys_differ(tail,keys,target),True]) -> Eq[
        prior_keys_differ(append(rows,tail),keys,target),True]:
    match rows:
        case []:
            return later
        case [i,*rest]:
            match known(live(keys(i))):
                case Inr(skip):
                    reduced: Eq[prior_keys_differ(rows,keys,target),prior_keys_differ(rest,keys,target)] = rewrite(skip,Refl())
                    remaining=trans(sym(reduced),first)
                    return rewrite(skip,prior_keys_append(rest,tail,keys,target,remaining,later))
                case Inl(copy):
                    reduced: Eq[prior_keys_differ(rows,keys,target),
                        not(keys(i)==target) and prior_keys_differ(rest,keys,target)] = rewrite(copy,Refl())
                    both=trans(sym(reduced),first)
                    away=band_left(not(keys(i)==target),prior_keys_differ(rest,keys,target),both)
                    remaining=band_right(not(keys(i)==target),prior_keys_differ(rest,keys,target),both)
                    return rewrite(copy,rewrite(away,prior_keys_append(rest,tail,keys,target,remaining,later)))


def physical_prior_distinct(n: Nat,keys: Fn[Nat,Nat],target: Nat,
        each: Pi[Nat,lambda i:Fn[Eq[i<n,True],Fn[Eq[live(keys(i)),True],Eq[keys(i)==target,False]]]]) -> Eq[
        prior_keys_differ(physical_rows(n),keys,target),True]:
    match n:
        case 0:
            return Refl()
        case _:
            i=n-1
            previous=physical_prior_distinct(i,keys,target,lambda j:lambda bound:each(j)(linear(bound)))
            match known(live(keys(i))):
                case Inr(skip):
                    last: Eq[prior_keys_differ([i],keys,target),True] = rewrite(skip,Refl())
                    return prior_keys_append(physical_rows(i),[i],keys,target,previous,last)
                case Inl(copy):
                    unequal=each(i)(linear())(copy)
                    last: Eq[prior_keys_differ([i],keys,target),True] = rewrite(copy,rewrite(unequal,Refl()))
                    return prior_keys_append(physical_rows(i),[i],keys,target,previous,last)


def physical_prefix_count(n: Nat,limit: Nat,keys: Fn[Nat,Nat],destination: Fn[Nat,Nat],
        bits: Nat,home: Fn[Nat,Nat],extent: Eq[n<=limit,True],capacity: Eq[limit<=power_two(bits),True],
        homes: Pi[Nat,lambda i:Fn[Eq[i<limit,True],Eq[home(i)<power_two(bits),True]]],
        distinct: Pi[Nat,lambda i:Fn[Eq[i<limit,True],Fn[Eq[live(keys(i)),True],
            Pi[Nat,lambda j:Fn[Eq[j<i,True],Fn[Eq[live(keys(j)),True],Eq[keys(j)==keys(i),False]]]]]]],
        inside: Pi[Nat,lambda i:Fn[Eq[i<limit,True],Fn[Eq[live(keys(i)),True],
            Eq[destination(i)<power_two(bits),True]]]],
        selected: Pi[Nat,lambda i:Fn[Eq[i<limit,True],Fn[Eq[live(keys(i)),True],
            Eq[probe(roster_from(bits,home(i),0,power_two(bits)),
                lambda q:actual_words(physical_rows(i),keys,keys,destination,lambda _:0,q),
                keys(i),Nothing()),Vacancy(destination(i))]]]]) -> Eq[
        occupancy(lambda q:actual_words(physical_rows(n),keys,keys,destination,lambda _:0,q),
            power_two(bits)),actual_count(physical_rows(n),keys,0)]:
    """Induct over the actual physical old-table roster, not an assumed list of live rows."""
    match n:
        case 0:
            return empty_prefix_count(keys,destination,bits)
        case _:
            i=n-1
            prior=physical_prefix_count(i,limit,keys,destination,bits,home,linear(extent),
                capacity,homes,distinct,inside,selected)
            rows=physical_rows(i)
            match known(live(keys(i))):
                case Inr(skip):
                    return extend_skipped_prefix(rows,i,keys,destination,bits,skip,prior)
                case Inl(copy):
                    bound: Eq[i<limit,True] = linear(extent)
                    room: Eq[actual_count(rows,keys,0)<power_two(bits),True] = linear(
                        actual_rehash_count_bound(keys,i),occupancy_within_rows(keys,i),bound,capacity)
                    nonzero=not_true(keys(i)==0,band_left(not(keys(i)==0),not(keys(i)==1),copy))
                    # The probe requires the opposite spelling of the same inequality.
                    nonzero_reversed = differ(0,keys(i),lambda e:true_is_false(keys(i)==0,
                        nat_eq_of_eq(keys(i),0,sym(e)),nonzero))
                    match extend_live_prefix(rows,i,keys,destination,bits,home(i),homes(i)(bound),
                        room,prior,copy,physical_prior_distinct(i,keys,keys(i),distinct(i)(bound)(copy)),nonzero_reversed,
                        inside(i)(bound)(copy),selected(i)(bound)(copy)):
                        case Both(_,count):
                            return count
