"""Transform an actual successful vacancy result into a post-bind hit.

The induction consumes the original source-bound probe, including the
remembered tombstone, without an externally supplied probe prefix.
Physical roster generation, valid table geometry and exclusive publication
remain separate premises.
"""
from __future__ import annotations

from pcc.proof.allocator_hash_probe_source import Probe, Hit, Vacancy, probe, occupied, remember, vacancy
from pcc.proof.allocator_probe_roster_source import vacant
from pcc.proof.allocator_bind_reachability import inside_prefix, vacant_slot_apart
from pcc.proof.allocator_hash_probe import published_key, other_key_unchanged, first_hit, advance_clean
from pcc.proof.allocator_radix_slab_source import bind_table
from pcc.proof.allocator_rehash_source import live
from pcc.proof.arithmetic import band_left, band_right, not_true, nat_eq_true
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Refl, And, Both, Inl, Inr, Maybe, Nothing, Just, cong, sym, trans, absurd
from pcc.proof.collector_refinement import true_is_false
from pcc.proof.runtime import Nat, Bool, Fn, rewrite


def vacancy_index(result: Probe) -> Nat:
    match result:
        case Vacancy(i):
            return i
        case _:
            return 0


def remembered_slot(roster: list[Nat],read: Fn[Nat,Nat],key: Nat,remembered: Nat,slot: Nat,
        result: Eq[probe(roster,read,key,Just(remembered)),Vacancy(slot)]) -> Eq[remembered,slot]:
    match roster:
        case []:
            return absurd(true_is_false(False,cong(vacant,result),Refl()))
        case [i,*rest]:
            match known(read(i)==0):
                case Inl(empty):
                    reduced: Eq[probe(roster,read,key,Just(remembered)),Vacancy(remembered)] = rewrite(empty,Refl())
                    return cong(vacancy_index,trans(sym(reduced),result))
                case Inr(nonempty):
                    match known(read(i)==key):
                        case Inl(hit):
                            reduced: Eq[probe(roster,read,key,Just(remembered)),Hit(i)] = rewrite(nonempty,rewrite(hit,Refl()))
                            return absurd(true_is_false(False,cong(vacant,trans(sym(reduced),result)),Refl()))
                        case Inr(miss):
                            reduced: Eq[probe(roster,read,key,Just(remembered)),probe(rest,read,key,Just(remembered))] = rewrite(nonempty,rewrite(miss,Refl()))
                            return remembered_slot(rest,read,key,remembered,slot,trans(sym(reduced),result))


def at_vacant_slot(i: Nat,rest: list[Nat],read: Fn[Nat,Fn[Nat,Nat]],table: Nat,cap: Nat,
        slot: Nat,key: Nat,span: Nat,same: Eq[i,slot],key_live: Eq[live(key),True]) -> Eq[
        probe([i,*rest],lambda q:bind_table(read,table,cap,slot,key,span,table,64+q*8),key,Nothing()),Hit(slot)]:
    new: Eq[bind_table(read,table,cap,slot,key,span,table,64+i*8),key] = rewrite(same,published_key(read,table,cap,slot,key,span))
    return trans(first_hit([],i,rest,lambda q:bind_table(read,table,cap,slot,key,span,table,64+q*8),key,Nothing(),Refl(),
        not_true(key==0,band_left(not(key==0),not(key==1),key_live)),new),cong(Hit,same))


def vacancy_becomes_hit(roster: list[Nat],read: Fn[Nat,Fn[Nat,Nat]],table: Nat,cap: Nat,
        slot: Nat,key: Nat,span: Nat,inside: Eq[inside_prefix(roster,cap),True],key_live: Eq[live(key),True],
        result: Eq[probe(roster,lambda q:read(table)(64+q*8),key,Nothing()),Vacancy(slot)]) -> And[
        Eq[live(read(table)(64+slot*8)),False],
        Eq[probe(roster,lambda q:bind_table(read,table,cap,slot,key,span,table,64+q*8),key,Nothing()),Hit(slot)]]:
    match roster:
        case []:
            return absurd(true_is_false(False,cong(vacant,result),Refl()))
        case [i,*rest]:
            old: Fn[Nat,Nat] = lambda q:read(table)(64+q*8)
            fits=band_left(i<cap,inside_prefix(rest,cap),inside)
            fits_rest=band_right(i<cap,inside_prefix(rest,cap),inside)
            match known(old(i)==0):
                case Inl(empty):
                    reduced: Eq[probe(roster,old,key,Nothing()),Vacancy(i)] = rewrite(empty,Refl())
                    same=cong(vacancy_index,trans(sym(reduced),result))
                    dead: Eq[live(old(i)),False] = rewrite(nat_eq_true(old(i),0,empty),Refl())
                    return Both(rewrite(sym(same),dead),at_vacant_slot(i,rest,read,table,cap,slot,key,span,same,key_live))
                case Inr(nonempty):
                    match known(old(i)==key):
                        case Inl(hit):
                            reduced: Eq[probe(roster,old,key,Nothing()),Hit(i)] = rewrite(nonempty,rewrite(hit,Refl()))
                            return absurd(true_is_false(False,cong(vacant,trans(sym(reduced),result)),Refl()))
                        case Inr(miss):
                            match known(old(i)==1):
                                case Inl(tomb):
                                    reduced: Eq[probe(roster,old,key,Nothing()),probe(rest,old,key,Just(i))] = rewrite(nonempty,rewrite(miss,rewrite(tomb,Refl())))
                                    same=remembered_slot(rest,old,key,i,slot,trans(sym(reduced),result))
                                    dead: Eq[live(old(i)),False] = rewrite(nat_eq_true(old(i),1,tomb),Refl())
                                    return Both(rewrite(sym(same),dead),at_vacant_slot(i,rest,read,table,cap,slot,key,span,same,key_live))
                                case Inr(not_tomb):
                                    reduced: Eq[probe(roster,old,key,Nothing()),probe(rest,old,key,Nothing())] = rewrite(nonempty,rewrite(miss,rewrite(not_tomb,Refl())))
                                    match vacancy_becomes_hit(rest,read,table,cap,slot,key,span,fits_rest,key_live,trans(sym(reduced),result)):
                                        case Both(dead,found):
                                            resident: Eq[live(old(i)),True] = rewrite(nonempty,rewrite(not_tomb,Refl()))
                                            away=vacant_slot_apart(old,i,slot,resident,dead)
                                            current: Fn[Nat,Nat] = lambda q:bind_table(read,table,cap,slot,key,span,table,64+q*8)
                                            path: Eq[occupied([i],current,key),True] = rewrite(other_key_unchanged(read,table,cap,slot,key,span,i,fits,away),rewrite(nonempty,rewrite(miss,rewrite(not_tomb,Refl()))))
                                            return Both(dead,trans(advance_clean([i],rest,current,key,path),found))


def found(result: Probe) -> Bool:
    match result:
        case Hit(_):
            return True
        case _:
            return False


def hit_position(result: Probe) -> Nat:
    match result:
        case Hit(i):
            return i
        case _:
            return 0


def vacancy_not_found(index: Nat,first: Maybe[Nat]) -> Eq[found(vacancy(index,first)),False]:
    match first:
        case Nothing():
            return Refl()
        case Just(_):
            return Refl()


def resident_step(read: Fn[Nat,Fn[Nat,Nat]],table: Nat,cap: Nat,slot: Nat,key: Nat,span: Nat,
        i: Nat,target: Nat,fits: Eq[i<cap,True],
        old_nonempty: Eq[read(table)(64+i*8)==0,False],old_miss: Eq[read(table)(64+i*8)==target,False],
        nonzero: Eq[key==0,False],different: Eq[key==target,False]) -> And[
        Eq[bind_table(read,table,cap,slot,key,span,table,64+i*8)==0,False],
        Eq[bind_table(read,table,cap,slot,key,span,table,64+i*8)==target,False]]:
    match known(i==slot):
        case Inl(same):
            change: Eq[bind_table(read,table,cap,slot,key,span,table,64+i*8),key] = rewrite(nat_eq_true(i,slot,same),published_key(read,table,cap,slot,key,span))
            return Both(rewrite(change,nonzero),rewrite(change,different))
        case Inr(away):
            change=other_key_unchanged(read,table,cap,slot,key,span,i,fits,away)
            return Both(rewrite(change,old_nonempty),rewrite(change,old_miss))


def old_hit_survives(roster: list[Nat],read: Fn[Nat,Fn[Nat,Nat]],table: Nat,cap: Nat,
        slot: Nat,key: Nat,span: Nat,target: Nat,index: Nat,old_first: Maybe[Nat],new_first: Maybe[Nat],
        inside: Eq[inside_prefix(roster,cap),True],resident: Eq[live(target),True],
        vacant_slot: Eq[live(read(table)(64+slot*8)),False],nonzero: Eq[key==0,False],different: Eq[key==target,False],
        result: Eq[probe(roster,lambda q:read(table)(64+q*8),target,old_first),Hit(index)]) -> Eq[
        probe(roster,lambda q:bind_table(read,table,cap,slot,key,span,table,64+q*8),target,new_first),Hit(index)]:
    match roster:
        case []:
            return absurd(true_is_false(False,cong(found,result),Refl()))
        case [i,*rest]:
            old: Fn[Nat,Nat] = lambda q:read(table)(64+q*8)
            current: Fn[Nat,Nat] = lambda q:bind_table(read,table,cap,slot,key,span,table,64+q*8)
            fits=band_left(i<cap,inside_prefix(rest,cap),inside)
            fits_rest=band_right(i<cap,inside_prefix(rest,cap),inside)
            match known(old(i)==0):
                case Inl(empty):
                    reduced: Eq[probe(roster,old,target,old_first),vacancy(i,old_first)] = rewrite(empty,Refl())
                    return absurd(true_is_false(found(vacancy(i,old_first)),
                        cong(found,trans(sym(reduced),result)),vacancy_not_found(i,old_first)))
                case Inr(old_nonempty):
                    match known(old(i)==target):
                        case Inl(hit):
                            reduced: Eq[probe(roster,old,target,old_first),Hit(i)] = rewrite(old_nonempty,rewrite(hit,Refl()))
                            same=cong(hit_position,trans(sym(reduced),result))
                            old_live: Eq[live(old(i)),True] = rewrite(nat_eq_true(old(i),target,hit),resident)
                            away=vacant_slot_apart(old,i,slot,old_live,vacant_slot)
                            unchanged=other_key_unchanged(read,table,cap,slot,key,span,i,fits,away)
                            return trans(first_hit([],i,rest,current,target,new_first,Refl(),
                                not_true(target==0,band_left(not(target==0),not(target==1),resident)),
                                trans(unchanged,nat_eq_true(old(i),target,hit))),cong(Hit,same))
                        case Inr(old_miss):
                            reduced: Eq[probe(roster,old,target,old_first),probe(rest,old,target,remember(old(i),i,old_first))] = rewrite(old_nonempty,rewrite(old_miss,Refl()))
                            match resident_step(read,table,cap,slot,key,span,i,target,fits,old_nonempty,old_miss,nonzero,different):
                                case Both(new_nonempty,new_miss):
                                    next_probe: Eq[probe(roster,current,target,new_first),probe(rest,current,target,remember(current(i),i,new_first))] = rewrite(new_nonempty,rewrite(new_miss,Refl()))
                                    return trans(next_probe,old_hit_survives(rest,read,table,cap,slot,key,span,target,index,
                                        remember(old(i),i,old_first),remember(current(i),i,new_first),
                                        fits_rest,resident,vacant_slot,nonzero,different,trans(sym(reduced),result)))


def successful_bind_preserves_hit(new_roster: list[Nat],old_roster: list[Nat],read: Fn[Nat,Fn[Nat,Nat]],
        table: Nat,cap: Nat,slot: Nat,key: Nat,span: Nat,target: Nat,index: Nat,
        new_inside: Eq[inside_prefix(new_roster,cap),True],old_inside: Eq[inside_prefix(old_roster,cap),True],
        key_live: Eq[live(key),True],resident: Eq[live(target),True],different: Eq[key==target,False],
        chosen: Eq[probe(new_roster,lambda q:read(table)(64+q*8),key,Nothing()),Vacancy(slot)],
        prior: Eq[probe(old_roster,lambda q:read(table)(64+q*8),target,Nothing()),Hit(index)]) -> And[
        Eq[probe(new_roster,lambda q:bind_table(read,table,cap,slot,key,span,table,64+q*8),key,Nothing()),Hit(slot)],
        Eq[probe(old_roster,lambda q:bind_table(read,table,cap,slot,key,span,table,64+q*8),target,Nothing()),Hit(index)]]:
    match vacancy_becomes_hit(new_roster,read,table,cap,slot,key,span,new_inside,key_live,chosen):
        case Both(dead,new_hit):
            return Both(new_hit,old_hit_survives(old_roster,read,table,cap,slot,key,span,target,index,
                Nothing(),Nothing(),old_inside,resident,dead,
                not_true(key==0,band_left(not(key==0),not(key==1),key_live)),different,prior))
