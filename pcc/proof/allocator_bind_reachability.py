"""Reachability of resident keys across a successful locked source-bound bind.

The prefix is the already visited part of a finite probe roster. This module
preserves its clear path and establishes the resulting hit using actual
span-before-key publication. Deriving the prefix from the cyclic probe result,
and preserving the invariant through complete concurrent allocator lifecycles,
remain separate obligations.
"""
from __future__ import annotations

from pcc.proof.allocator_hash_probe_source import probe, Hit, Vacancy, clear, occupied
from pcc.proof.allocator_hash_probe import first_hit, first_empty, first_tombstone, published_key, other_key_unchanged
from pcc.proof.allocator_radix_slab_source import bind_table
from pcc.proof.allocator_rehash_source import live
from pcc.proof.arithmetic import band_left, band_right, not_true, nat_eq_true
from pcc.proof.collector_refinement import differ, distinct, true_is_false
from pcc.proof.loops import known
from pcc.proof.lists import append
from pcc.proof.prelude import Eq, Refl, Inl, Inr, Maybe, Nothing, And, Both, cong, sym, trans
from pcc.proof.runtime import Nat, Bool, Fn, rewrite


def inside_prefix(prefix: list[Nat],cap: Nat) -> Bool:
    match prefix:
        case []:
            return True
        case [i,*rest]:
            return i<cap and inside_prefix(rest,cap)


def resident_clear(prefix: list[Nat],read: Fn[Nat,Fn[Nat,Nat]],table: Nat,cap: Nat,
        slot: Nat,key: Nat,span: Nat,target: Nat,inside: Eq[inside_prefix(prefix,cap),True],
        path: Eq[clear(prefix,lambda q:read(table)(64+q*8),target),True],
        nonzero: Eq[key==0,False],different: Eq[key==target,False]) -> Eq[
        clear(prefix,lambda q:bind_table(read,table,cap,slot,key,span,table,64+q*8),target),True]:
    match prefix:
        case []:
            return Refl()
        case [i,*rest]:
            old: Fn[Nat,Nat] = lambda q:read(table)(64+q*8)
            fits=band_left(i<cap,inside_prefix(rest,cap),inside)
            fits_rest=band_right(i<cap,inside_prefix(rest,cap),inside)
            later=band_right(not(old(i)==0),not(old(i)==target) and clear(rest,old,target),path)
            remaining=band_right(not(old(i)==target),clear(rest,old,target),later)
            proof=resident_clear(rest,read,table,cap,slot,key,span,target,fits_rest,remaining,nonzero,different)
            match known(i==slot):
                case Inl(same):
                    new: Eq[bind_table(read,table,cap,slot,key,span,table,64+i*8),key] = rewrite(nat_eq_true(i,slot,same),published_key(read,table,cap,slot,key,span))
                    return rewrite(new,rewrite(nonzero,rewrite(different,proof)))
                case Inr(away):
                    return rewrite(other_key_unchanged(read,table,cap,slot,key,span,i,fits,away),
                        rewrite(not_true(old(i)==0,band_left(not(old(i)==0),not(old(i)==target) and clear(rest,old,target),path)),
                        rewrite(not_true(old(i)==target,band_left(not(old(i)==target),clear(rest,old,target),later)),proof)))


def resident_hit(prefix: list[Nat],index: Nat,tail: list[Nat],read: Fn[Nat,Fn[Nat,Nat]],
        table: Nat,cap: Nat,slot: Nat,key: Nat,span: Nat,target: Nat,first: Maybe[Nat],
        inside: Eq[inside_prefix(prefix,cap),True],fits: Eq[index<cap,True],
        path: Eq[clear(prefix,lambda q:read(table)(64+q*8),target),True],
        hit: Eq[read(table)(64+index*8),target],resident: Eq[live(target),True],
        vacancy: Eq[live(read(table)(64+slot*8)),False],
        nonzero: Eq[key==0,False],different: Eq[key==target,False]) -> Eq[
        probe(append(prefix,[index,*tail]),lambda q:bind_table(read,table,cap,slot,key,span,table,64+q*8),
              target,first),Hit(index)]:
    apart=differ(index,slot,lambda same:true_is_false(live(read(table)(64+slot*8)),
        trans(cong(live,trans(sym(cong(lambda q:read(table)(64+q*8),same)),hit)),resident),vacancy))
    return first_hit(prefix,index,tail,lambda q:bind_table(read,table,cap,slot,key,span,table,64+q*8),
        target,first,resident_clear(prefix,read,table,cap,slot,key,span,target,inside,path,nonzero,different),
        not_true(target==0,band_left(not(target==0),not(target==1),resident)),
        trans(other_key_unchanged(read,table,cap,slot,key,span,index,fits,apart),hit))


def vacant_slot_apart(read: Fn[Nat,Nat],index: Nat,slot: Nat,
        resident: Eq[live(read(index)),True],vacancy: Eq[live(read(slot)),False]) -> Eq[index==slot,False]:
    return differ(index,slot,lambda same:true_is_false(live(read(slot)),
        trans(sym(cong(lambda q:live(read(q)),same)),resident),vacancy))


def new_clear(prefix: list[Nat],read: Fn[Nat,Fn[Nat,Nat]],table: Nat,cap: Nat,
        slot: Nat,key: Nat,span: Nat,inside: Eq[inside_prefix(prefix,cap),True],
        path: Eq[occupied(prefix,lambda q:read(table)(64+q*8),key),True],
        vacancy: Eq[live(read(table)(64+slot*8)),False]) -> Eq[
        clear(prefix,lambda q:bind_table(read,table,cap,slot,key,span,table,64+q*8),key),True]:
    match prefix:
        case []:
            return Refl()
        case [i,*rest]:
            old: Fn[Nat,Nat] = lambda q:read(table)(64+q*8)
            fits=band_left(i<cap,inside_prefix(rest,cap),inside)
            fits_rest=band_right(i<cap,inside_prefix(rest,cap),inside)
            present=band_left(not(old(i)==0),not(old(i)==key) and (not(old(i)==1) and occupied(rest,old,key)),path)
            later=band_right(not(old(i)==0),not(old(i)==key) and (not(old(i)==1) and occupied(rest,old,key)),path)
            not_hit=band_left(not(old(i)==key),not(old(i)==1) and occupied(rest,old,key),later)
            last=band_right(not(old(i)==key),not(old(i)==1) and occupied(rest,old,key),later)
            not_tomb=band_left(not(old(i)==1),occupied(rest,old,key),last)
            remaining=band_right(not(old(i)==1),occupied(rest,old,key),last)
            resident: Eq[live(old(i)),True] = rewrite(not_true(old(i)==0,present),rewrite(not_true(old(i)==1,not_tomb),Refl()))
            apart=vacant_slot_apart(old,i,slot,resident,vacancy)
            return rewrite(other_key_unchanged(read,table,cap,slot,key,span,i,fits,apart),
                rewrite(not_true(old(i)==0,present),rewrite(not_true(old(i)==key,not_hit),
                    new_clear(rest,read,table,cap,slot,key,span,fits_rest,remaining,vacancy))))


def inserted_hit(prefix: list[Nat],tail: list[Nat],read: Fn[Nat,Fn[Nat,Nat]],table: Nat,cap: Nat,
        slot: Nat,key: Nat,span: Nat,first: Maybe[Nat],inside: Eq[inside_prefix(prefix,cap),True],
        path: Eq[occupied(prefix,lambda q:read(table)(64+q*8),key),True],
        vacancy: Eq[live(read(table)(64+slot*8)),False],key_live: Eq[live(key),True]) -> Eq[
        probe(append(prefix,[slot,*tail]),lambda q:bind_table(read,table,cap,slot,key,span,table,64+q*8),
              key,first),Hit(slot)]:
    return first_hit(prefix,slot,tail,lambda q:bind_table(read,table,cap,slot,key,span,table,64+q*8),
        key,first,new_clear(prefix,read,table,cap,slot,key,span,inside,path,vacancy),
        not_true(key==0,band_left(not(key==0),not(key==1),key_live)),
        published_key(read,table,cap,slot,key,span))


def bind_first_empty(prefix: list[Nat],slot: Nat,tail: list[Nat],read: Fn[Nat,Fn[Nat,Nat]],
        table: Nat,cap: Nat,key: Nat,span: Nat,inside: Eq[inside_prefix(prefix,cap),True],
        path: Eq[occupied(prefix,lambda q:read(table)(64+q*8),key),True],
        empty: Eq[read(table)(64+slot*8),0],key_live: Eq[live(key),True]) -> And[
        Eq[probe(append(prefix,[slot,*tail]),lambda q:read(table)(64+q*8),key,Nothing()),Vacancy(slot)],
        Eq[probe(append(prefix,[slot,*tail]),lambda q:bind_table(read,table,cap,slot,key,span,table,64+q*8),key,Nothing()),Hit(slot)]]:
    vacant: Eq[live(read(table)(64+slot*8)),False] = rewrite(empty,Refl())
    return Both(first_empty(prefix,slot,tail,lambda q:read(table)(64+q*8),key,path,empty),
        inserted_hit(prefix,tail,read,table,cap,slot,key,span,Nothing(),inside,path,vacant,key_live))


def bind_first_tombstone(prefix: list[Nat],slot: Nat,middle: list[Nat],hole: Nat,tail: list[Nat],
        read: Fn[Nat,Fn[Nat,Nat]],table: Nat,cap: Nat,key: Nat,span: Nat,
        inside: Eq[inside_prefix(prefix,cap),True],
        path: Eq[occupied(prefix,lambda q:read(table)(64+q*8),key),True],
        rest: Eq[clear(middle,lambda q:read(table)(64+q*8),key),True],
        dead: Eq[read(table)(64+slot*8),1],empty: Eq[read(table)(64+hole*8),0],
        key_live: Eq[live(key),True]) -> And[
        Eq[probe(append(prefix,[slot,*append(middle,[hole,*tail])]),lambda q:read(table)(64+q*8),key,Nothing()),Vacancy(slot)],
        Eq[probe(append(prefix,[slot,*append(middle,[hole,*tail])]),lambda q:bind_table(read,table,cap,slot,key,span,table,64+q*8),key,Nothing()),Hit(slot)]]:
    vacant: Eq[live(read(table)(64+slot*8)),False] = rewrite(dead,Refl())
    not_tomb=not_true(key==1,band_right(not(key==0),not(key==1),key_live))
    target_live=differ(1,key,lambda same:distinct(key,1,not_tomb,sym(same)))
    return Both(first_tombstone(prefix,slot,middle,hole,tail,lambda q:read(table)(64+q*8),key,path,rest,dead,target_live,empty),
        inserted_hit(prefix,append(middle,[hole,*tail]),read,table,cap,slot,key,span,Nothing(),inside,path,vacant,key_live))
