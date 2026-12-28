"""Whole stable-table reachability under insertion and retirement.

All live positions carry the same invariant: the canonical key-specific
probe returns that position. Initially it is vacuous for the zero table.
Successful source-bound bind and retirement preserve it, without a separate
pairwise uniqueness assumption. The caller still supplies canonical physical
rosters and stable exclusive ownership; rehash composition is separate.
"""
from __future__ import annotations

from pcc.proof.allocator_hash_probe_source import Hit, Vacancy, probe
from pcc.proof.allocator_bind_probe_result import vacancy_becomes_hit, old_hit_survives, hit_position
from pcc.proof.allocator_retire_probe_result import successful_retirement_preserves_hit
from pcc.proof.allocator_retire import surviving_word
from pcc.proof.allocator_retire_source import retire_word
from pcc.proof.allocator_bind_reachability import inside_prefix
from pcc.proof.allocator_bind_unique import vacancy_absent
from pcc.proof.allocator_hash_probe import published_key, other_key_unchanged
from pcc.proof.allocator_radix_slab_source import bind_table
from pcc.proof.allocator_rehash_source import live
from pcc.proof.arithmetic import nat_eq_true, nat_eq_refl, band_left, not_true
from pcc.proof.collector_refinement import differ, distinct, true_is_false
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Refl, Both, Nothing, Inl, Inr, Empty, absurd, cong, sym, trans
from pcc.proof.runtime import Nat, Fn, Pi, rewrite


def zero_reachable(roster: Fn[Nat,list[Nat]],index: Nat,
        resident: Eq[live(0),True]) -> Eq[probe(roster(0),lambda _:0,0,Nothing()),Hit(index)]:
    return absurd(true_is_false(False,resident,Refl()))


def same_reached_key_impossible(roster: Fn[Nat,list[Nat]],read: Fn[Nat,Nat],i: Nat,j: Nat,
        apart: Eq[i==j,False],
        left: Eq[probe(roster(read(i)),read,read(i),Nothing()),Hit(i)],
        right: Eq[probe(roster(read(j)),read,read(j),Nothing()),Hit(j)],
        same: Eq[read(i),read(j)]) -> Empty:
    aligned: Eq[probe(roster(read(i)),read,read(i),Nothing()),Hit(j)] = rewrite(same,right)
    return distinct(i,j,apart,cong(hit_position,trans(sym(left),aligned)))


def reachable_keys_unique(roster: Fn[Nat,list[Nat]],read: Fn[Nat,Nat],i: Nat,j: Nat,
        apart: Eq[i==j,False],
        left: Eq[probe(roster(read(i)),read,read(i),Nothing()),Hit(i)],
        right: Eq[probe(roster(read(j)),read,read(j),Nothing()),Hit(j)]) -> Eq[read(i)==read(j),False]:
    return differ(read(i),read(j),lambda same:same_reached_key_impossible(roster,read,i,j,apart,left,right,same))


def bind_reachable(roster: Fn[Nat,list[Nat]],read: Fn[Nat,Fn[Nat,Nat]],table: Nat,cap: Nat,
        slot: Nat,key: Nat,span: Nat,index: Nat,
        inside: Eq[index<cap,True],
        rosters_inside: Pi[Nat,lambda k:Eq[inside_prefix(roster(k),cap),True]],
        key_live: Eq[live(key),True],
        chosen: Eq[probe(roster(key),lambda q:read(table)(64+q*8),key,Nothing()),Vacancy(slot)],
        old_reachable: Pi[Nat,lambda i:Fn[Eq[i<cap,True],Eq[live(read(table)(64+i*8)),True],
            Eq[probe(roster(read(table)(64+i*8)),lambda q:read(table)(64+q*8),read(table)(64+i*8),Nothing()),Hit(i)]]],
        resident: Eq[live(bind_table(read,table,cap,slot,key,span,table,64+index*8)),True]) -> Eq[
        probe(roster(bind_table(read,table,cap,slot,key,span,table,64+index*8)),
            lambda q:bind_table(read,table,cap,slot,key,span,table,64+q*8),
            bind_table(read,table,cap,slot,key,span,table,64+index*8),Nothing()),Hit(index)]:
    old: Fn[Nat,Nat] = lambda q:read(table)(64+q*8)
    current: Fn[Nat,Nat] = lambda q:bind_table(read,table,cap,slot,key,span,table,64+q*8)
    match vacancy_becomes_hit(roster(key),read,table,cap,slot,key,span,rosters_inside(key),key_live,chosen):
        case Both(dead,new_hit):
            match known(index==slot):
                case Inl(same):
                    at: Eq[index,slot] = nat_eq_true(index,slot,same)
                    word: Eq[current(index),key] = rewrite(at,published_key(read,table,cap,slot,key,span))
                    return rewrite(word,trans(new_hit,cong(Hit,sym(at))))
                case Inr(away):
                    unchanged=other_key_unchanged(read,table,cap,slot,key,span,index,inside,away)
                    old_live: Eq[live(old(index)),True] = rewrite(sym(unchanged),resident)
                    prior=old_reachable(index)(inside)(old_live)
                    reach_key: Fn[Eq[old(index),key],Eq[probe(roster(key),old,key,Nothing()),Hit(index)]] = lambda eq:rewrite(sym(eq),prior)
                    absent=vacancy_absent(old,roster(key),key,slot,index,chosen,reach_key)
                    different= differ(key,old(index),lambda eq:distinct(old(index),key,absent,sym(eq)))
                    found=old_hit_survives(roster(old(index)),read,table,cap,slot,key,span,old(index),index,
                        Nothing(),Nothing(),rosters_inside(old(index)),old_live,dead,
                        not_true(key==0,band_left(not(key==0),not(key==1),key_live)),different,prior)
                    return rewrite(unchanged,found)


def retire_reachable(roster: Fn[Nat,list[Nat]],read: Fn[Nat,Nat],cap: Nat,slot: Nat,key: Nat,index: Nat,
        inside: Eq[index<cap,True],key_live: Eq[live(key),True],
        chosen: Eq[probe(roster(key),read,key,Nothing()),Hit(slot)],
        old_reachable: Pi[Nat,lambda i:Fn[Eq[i<cap,True],Eq[live(read(i)),True],
            Eq[probe(roster(read(i)),read,read(i),Nothing()),Hit(i)]]],
        resident: Eq[live(retire_word(read,Hit(slot),index)),True]) -> Eq[
        probe(roster(retire_word(read,Hit(slot),index)),lambda q:retire_word(read,Hit(slot),q),
            retire_word(read,Hit(slot),index),Nothing()),Hit(index)]:
    unchanged=surviving_word(read,slot,index,resident)
    old_live: Eq[live(read(index)),True] = rewrite(sym(unchanged),resident)
    prior=old_reachable(index)(inside)(old_live)
    match known(key==read(index)):
        case Inl(same):
            equality=nat_eq_true(key,read(index),same)
            aligned: Eq[probe(roster(key),read,key,Nothing()),Hit(index)] = rewrite(equality,prior)
            at=cong(hit_position,trans(sym(chosen),aligned))
            dead: Eq[live(retire_word(read,Hit(slot),index)),False] = rewrite(sym(at),rewrite(nat_eq_refl(slot),Refl()))
            return absurd(true_is_false(live(retire_word(read,Hit(slot),index)),resident,dead))
        case Inr(different):
            not_tomb: Eq[1==read(index),False] = differ(1,read(index),lambda eq:
                true_is_false(live(read(index)),old_live,rewrite(sym(eq),Refl())))
            result=successful_retirement_preserves_hit(roster(key),roster(read(index)),read,slot,index,key,read(index),
                different,not_tomb,chosen,prior)
            return rewrite(unchanged,result)
