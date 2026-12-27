"""Probe to first match or first reusable slot, and hash publication words."""
from __future__ import annotations

from pcc.proof.allocator_hash_probe_source import (
    Probe, Hit, Vacancy, Exhausted, probe, remember, vacancy, clear, occupied,
)
from pcc.proof.allocator_radix_slab_source import bind_table, bind_word
from pcc.proof.allocator_radix_publish_source import write_word
from pcc.proof.allocator_radix_publish import own_write, distinct_node_write, distinct_slot_write
from pcc.proof.arithmetic import band_left, band_right, nat_eq_refl, nat_eq_of_eq, not_true
from pcc.proof.collector_refinement import differ, true_is_false
from pcc.proof.lists import append
from pcc.proof.prelude import Eq, Refl, Maybe, Nothing, Just, cong, trans, sym
from pcc.proof.runtime import Bool, Fn, Nat, linear, rewrite


def first_hit(prefix: list[Nat],index: Nat,tail: list[Nat],read: Fn[Nat,Nat],
        target: Nat,first: Maybe[Nat],path: Eq[clear(prefix,read,target),True],
        live: Eq[target==0,False],hit: Eq[read(index),target]) -> Eq[
        probe(append(prefix,[index,*tail]),read,target,first),Hit(index)]:
    match prefix:
        case []:
            nonempty: Eq[read(index)==0,False] = rewrite(hit,live)
            return rewrite(nonempty,rewrite(nat_eq_of_eq(read(index),target,hit),Refl()))
        case [i,*rest]:
            not_empty = not_true(read(i)==0,band_left(not (read(i)==0),
                not (read(i)==target) and clear(rest,read,target),path))
            later = band_right(not (read(i)==0),not (read(i)==target) and clear(rest,read,target),path)
            not_hit = not_true(read(i)==target,band_left(not (read(i)==target),clear(rest,read,target),later))
            good = band_right(not (read(i)==target),clear(rest,read,target),later)
            return rewrite(not_empty,rewrite(not_hit,
                first_hit(rest,index,tail,read,target,remember(read(i),i,first),good,live,hit)))


def remembered_vacancy(prefix: list[Nat],hole: Nat,tail: list[Nat],read: Fn[Nat,Nat],
        target: Nat,first: Nat,path: Eq[clear(prefix,read,target),True],
        empty: Eq[read(hole),0]) -> Eq[
        probe(append(prefix,[hole,*tail]),read,target,Just(first)),Vacancy(first)]:
    match prefix:
        case []:
            return rewrite(empty,Refl())
        case [i,*rest]:
            not_empty = not_true(read(i)==0,band_left(not (read(i)==0),
                not (read(i)==target) and clear(rest,read,target),path))
            later = band_right(not (read(i)==0),not (read(i)==target) and clear(rest,read,target),path)
            not_hit = not_true(read(i)==target,band_left(not (read(i)==target),clear(rest,read,target),later))
            good = band_right(not (read(i)==target),clear(rest,read,target),later)
            return rewrite(not_empty,rewrite(not_hit,
                remembered_vacancy(rest,hole,tail,read,target,first,good,empty)))


def advance_clean(prefix: list[Nat],tail: list[Nat],read: Fn[Nat,Nat],target: Nat,
        path: Eq[occupied(prefix,read,target),True]) -> Eq[
        probe(append(prefix,tail),read,target,Nothing()),probe(tail,read,target,Nothing())]:
    match prefix:
        case []:
            return Refl()
        case [i,*rest]:
            not_empty = not_true(read(i)==0,band_left(not (read(i)==0),
                not (read(i)==target) and (not (read(i)==1) and occupied(rest,read,target)),path))
            later = band_right(not (read(i)==0),
                not (read(i)==target) and (not (read(i)==1) and occupied(rest,read,target)),path)
            not_hit = not_true(read(i)==target,band_left(not (read(i)==target),
                not (read(i)==1) and occupied(rest,read,target),later))
            last = band_right(not (read(i)==target),not (read(i)==1) and occupied(rest,read,target),later)
            not_tomb = not_true(read(i)==1,band_left(not (read(i)==1),occupied(rest,read,target),last))
            good = band_right(not (read(i)==1),occupied(rest,read,target),last)
            return rewrite(not_empty,rewrite(not_hit,rewrite(not_tomb,
                advance_clean(rest,tail,read,target,good))))


def first_empty(prefix: list[Nat],hole: Nat,tail: list[Nat],read: Fn[Nat,Nat],
        target: Nat,path: Eq[occupied(prefix,read,target),True],empty: Eq[read(hole),0]) -> Eq[
        probe(append(prefix,[hole,*tail]),read,target,Nothing()),Vacancy(hole)]:
    return trans(advance_clean(prefix,[hole,*tail],read,target,path),rewrite(empty,Refl()))


def first_tombstone(prefix: list[Nat],tomb: Nat,middle: list[Nat],hole: Nat,tail: list[Nat],
        read: Fn[Nat,Nat],target: Nat,path: Eq[occupied(prefix,read,target),True],
        rest: Eq[clear(middle,read,target),True],dead: Eq[read(tomb),1],
        target_live: Eq[1==target,False],empty: Eq[read(hole),0]) -> Eq[
        probe(append(prefix,[tomb,*append(middle,[hole,*tail])]),read,target,Nothing()),Vacancy(tomb)]:
    nonempty: Eq[read(tomb)==0,False] = rewrite(dead,Refl())
    not_hit: Eq[read(tomb)==target,False] = rewrite(dead,target_live)
    is_tomb = nat_eq_of_eq(read(tomb),1,dead)
    return trans(advance_clean(prefix,[tomb,*append(middle,[hole,*tail])],read,target,path),
        rewrite(nonempty,rewrite(not_hit,rewrite(is_tomb,
            remembered_vacancy(middle,hole,tail,read,target,tomb,rest,empty)))))


def published_key(read: Fn[Nat,Fn[Nat,Nat]],table: Nat,cap: Nat,slot: Nat,key: Nat,span: Nat) -> Eq[
        bind_table(read,table,cap,slot,key,span,table,64+slot*8),key]:
    return own_write(lambda b:lambda o:write_word(read,table,64+cap*8+slot*8,span,b,o),
        table,64+slot*8,key)


def published_span(read: Fn[Nat,Fn[Nat,Nat]],table: Nat,cap: Nat,slot: Nat,key: Nat,span: Nat,
        positive: Eq[0<cap,True]) -> Eq[
        bind_table(read,table,cap,slot,key,span,table,64+cap*8+slot*8),span]:
    separate = differ(64+cap*8+slot*8,64+slot*8,lambda same:linear(positive,same))
    return trans(distinct_slot_write(lambda b:lambda o:write_word(read,table,64+cap*8+slot*8,span,b,o),
        table,64+slot*8,key,64+cap*8+slot*8,separate),
        own_write(read,table,64+cap*8+slot*8,span))


def untouched_table_word(read: Fn[Nat,Fn[Nat,Nat]],table: Nat,cap: Nat,slot: Nat,key: Nat,span: Nat,
        off: Nat,away_key: Eq[off==64+slot*8,False],away_span: Eq[off==64+cap*8+slot*8,False]) -> Eq[
        bind_table(read,table,cap,slot,key,span,table,off),read(table)(off)]:
    return trans(distinct_slot_write(lambda b:lambda o:write_word(read,table,64+cap*8+slot*8,span,b,o),
        table,64+slot*8,key,off,away_key),
        distinct_slot_write(read,table,64+cap*8+slot*8,span,off,away_span))


def fresh_count(read: Fn[Nat,Fn[Nat,Nat]],table: Nat,counter: Nat,cap: Nat,slot: Nat,key: Nat,span: Nat,
        apart: Eq[counter==table,False]) -> Eq[
        bind_word(read,table,counter,cap,slot,key,span,True,counter,0),read(counter)(0)+1]:
    before = trans(distinct_node_write(lambda b:lambda o:write_word(read,table,64+cap*8+slot*8,span,b,o),
        table,64+slot*8,key,counter,0,apart),
        distinct_node_write(read,table,64+cap*8+slot*8,span,counter,0,apart))
    return trans(own_write(lambda b:lambda o:bind_table(read,table,cap,slot,key,span,b,o),counter,0,
        bind_table(read,table,cap,slot,key,span,counter,0)+1),cong(lambda n:n+1,before))


def tombstone_count(read: Fn[Nat,Fn[Nat,Nat]],table: Nat,counter: Nat,cap: Nat,slot: Nat,key: Nat,span: Nat,
        apart: Eq[counter==table,False]) -> Eq[
        bind_word(read,table,counter,cap,slot,key,span,False,counter,0),read(counter)(0)]:
    return trans(distinct_node_write(lambda b:lambda o:write_word(read,table,64+cap*8+slot*8,span,b,o),
        table,64+slot*8,key,counter,0,apart),
        distinct_node_write(read,table,64+cap*8+slot*8,span,counter,0,apart))


def other_key_unchanged(read: Fn[Nat,Fn[Nat,Nat]],table: Nat,cap: Nat,slot: Nat,key: Nat,span: Nat,
        other: Nat,inside: Eq[other<cap,True],different: Eq[other==slot,False]) -> Eq[
        bind_table(read,table,cap,slot,key,span,table,64+other*8),read(table)(64+other*8)]:
    away_key = differ(64+other*8,64+slot*8,lambda same:
        true_is_false(other==slot,nat_eq_of_eq(other,slot,linear(same)),different))
    away_span = differ(64+other*8,64+cap*8+slot*8,lambda same:linear(inside,same))
    return untouched_table_word(read,table,cap,slot,key,span,64+other*8,away_key,away_span)


def other_span_unchanged(read: Fn[Nat,Fn[Nat,Nat]],table: Nat,cap: Nat,slot: Nat,key: Nat,span: Nat,
        other: Nat,inside: Eq[slot<cap,True],different: Eq[other==slot,False]) -> Eq[
        bind_table(read,table,cap,slot,key,span,table,64+cap*8+other*8),read(table)(64+cap*8+other*8)]:
    away_key = differ(64+cap*8+other*8,64+slot*8,lambda same:linear(inside,same))
    away_span = differ(64+cap*8+other*8,64+cap*8+slot*8,lambda same:
        true_is_false(other==slot,nat_eq_of_eq(other,slot,linear(same)),different))
    return untouched_table_word(read,table,cap,slot,key,span,64+cap*8+other*8,away_key,away_span)


def table_after_bind(read: Fn[Nat,Fn[Nat,Nat]],table: Nat,counter: Nat,cap: Nat,slot: Nat,key: Nat,span: Nat,
        fresh: Bool,off: Nat,apart: Eq[table==counter,False]) -> Eq[
        bind_word(read,table,counter,cap,slot,key,span,fresh,table,off),
        bind_table(read,table,cap,slot,key,span,table,off)]:
    match fresh:
        case False:
            return Refl()
        case True:
            return distinct_node_write(lambda b:lambda o:bind_table(read,table,cap,slot,key,span,b,o),
                counter,0,bind_table(read,table,cap,slot,key,span,counter,0)+1,table,off,apart)
