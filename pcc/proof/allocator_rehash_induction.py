"""A private rehash prefix step preserves the exact physical occupancy.

Combines the source-bound grow writes, cyclic probe, and reserve's physical
count. The old distinct-live-key premise and selected in-range vacancy are
explicit; this is the extension step, not yet a proof of every caller's
old-table invariant.
"""
from __future__ import annotations

from pcc.proof.allocator_rehash import (
    append_count, append_words, append_live_count, append_live_word, prior_keys_differ,
    prefix_probe_finds_unused_slot, prefix_probe_destination_disjoint,
)
from pcc.proof.allocator_rehash_source import actual_count, actual_words, live, untouched, word
from pcc.proof.allocator_reserve import occupancy_fill_empty
from pcc.proof.allocator_probe_roster_source import power_two, occupancy, roster_from, vacancy_is_empty
from pcc.proof.allocator_hash_probe_source import probe, Vacancy
from pcc.proof.arithmetic import band_left, not_true, nat_eq_true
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
