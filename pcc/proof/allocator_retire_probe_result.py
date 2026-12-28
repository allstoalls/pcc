"""Source-bound retirement preserves an actual successful probe.

Both old hits are results of the recursive search. No externally supplied
clear prefix or distinct-slot assumption is required. Stable exclusive
table ownership and exact runtime probe-roster correspondence are premises.
"""
from __future__ import annotations

from pcc.proof.allocator_hash_probe_source import Hit, probe, remember, vacancy
from pcc.proof.allocator_bind_probe_result import found, hit_position, vacancy_not_found
from pcc.proof.allocator_retire_source import retire_word
from pcc.proof.allocator_rehash import word_other
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collector_refinement import true_is_false
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Refl, Inl, Inr, Maybe, Nothing, trans, sym, cong, absurd
from pcc.proof.runtime import Nat, Fn, rewrite


def hit_word(roster: list[Nat], read: Fn[Nat,Nat], target: Nat, index: Nat,
        first: Maybe[Nat], result: Eq[probe(roster,read,target,first),Hit(index)]) -> Eq[read(index),target]:
    match roster:
        case []:
            return absurd(true_is_false(False,cong(found,result),Refl()))
        case [i,*rest]:
            match known(read(i)==0):
                case Inl(empty):
                    reduced: Eq[probe(roster,read,target,first),vacancy(i,first)] = rewrite(empty,Refl())
                    return absurd(true_is_false(found(vacancy(i,first)),
                        cong(found,trans(sym(reduced),result)),vacancy_not_found(i,first)))
                case Inr(nonempty):
                    match known(read(i)==target):
                        case Inl(hit):
                            reduced: Eq[probe(roster,read,target,first),Hit(i)] = rewrite(nonempty,rewrite(hit,Refl()))
                            same=cong(hit_position,trans(sym(reduced),result))
                            return trans(sym(cong(read,same)),nat_eq_true(read(i),target,hit))
                        case Inr(miss):
                            reduced: Eq[probe(roster,read,target,first),probe(rest,read,target,remember(read(i),i,first))] = rewrite(nonempty,rewrite(miss,Refl()))
                            return hit_word(rest,read,target,index,remember(read(i),i,first),trans(sym(reduced),result))


def retire_preserves_probe(roster: list[Nat], read: Fn[Nat,Nat], slot: Nat, index: Nat,
        retired: Nat, target: Nat, old_first: Maybe[Nat], new_first: Maybe[Nat],
        retired_word: Eq[read(slot),retired], different: Eq[retired==target,False],
        target_not_tomb: Eq[1==target,False],
        result: Eq[probe(roster,read,target,old_first),Hit(index)]) -> Eq[
        probe(roster,lambda q:retire_word(read,Hit(slot),q),target,new_first),Hit(index)]:
    match roster:
        case []:
            return absurd(true_is_false(False,cong(found,result),Refl()))
        case [i,*rest]:
            current: Fn[Nat,Nat] = lambda q:retire_word(read,Hit(slot),q)
            match known(read(i)==0):
                case Inl(empty):
                    reduced: Eq[probe(roster,read,target,old_first),vacancy(i,old_first)] = rewrite(empty,Refl())
                    return absurd(true_is_false(found(vacancy(i,old_first)),
                        cong(found,trans(sym(reduced),result)),vacancy_not_found(i,old_first)))
                case Inr(nonempty):
                    match known(read(i)==target):
                        case Inl(hit):
                            reduced: Eq[probe(roster,read,target,old_first),Hit(i)] = rewrite(nonempty,rewrite(hit,Refl()))
                            match known(i==slot):
                                case Inl(same):
                                    word: Eq[read(i),retired] = rewrite(nat_eq_true(i,slot,same),retired_word)
                                    impossible: Eq[retired==target,True] = rewrite(sym(word),hit)
                                    return absurd(true_is_false(retired==target,impossible,different))
                                case Inr(away):
                                    unchanged=word_other(read,slot,1,i,away)
                                    new_nonempty: Eq[current(i)==0,False] = rewrite(unchanged,nonempty)
                                    new_match: Eq[current(i)==target,True] = rewrite(unchanged,hit)
                                    new_hit: Eq[probe(roster,current,target,new_first),Hit(i)] = rewrite(new_nonempty,rewrite(new_match,Refl()))
                                    return trans(new_hit,trans(sym(reduced),result))
                        case Inr(miss):
                            reduced: Eq[probe(roster,read,target,old_first),probe(rest,read,target,remember(read(i),i,old_first))] = rewrite(nonempty,rewrite(miss,Refl()))
                            later=trans(sym(reduced),result)
                            match known(i==slot):
                                case Inl(same):
                                    changed: Eq[current(i),1] = rewrite(same,Refl())
                                    new_nonempty: Eq[current(i)==0,False] = rewrite(changed,Refl())
                                    new_miss: Eq[current(i)==target,False] = rewrite(changed,target_not_tomb)
                                    step: Eq[probe(roster,current,target,new_first),probe(rest,current,target,remember(current(i),i,new_first))] = rewrite(new_nonempty,rewrite(new_miss,Refl()))
                                    return trans(step,retire_preserves_probe(rest,read,slot,index,retired,target,
                                        remember(read(i),i,old_first),remember(current(i),i,new_first),retired_word,different,target_not_tomb,later))
                                case Inr(away):
                                    unchanged=word_other(read,slot,1,i,away)
                                    new_nonempty: Eq[current(i)==0,False] = rewrite(unchanged,nonempty)
                                    new_miss: Eq[current(i)==target,False] = rewrite(unchanged,miss)
                                    step: Eq[probe(roster,current,target,new_first),probe(rest,current,target,remember(current(i),i,new_first))] = rewrite(new_nonempty,rewrite(new_miss,Refl()))
                                    return trans(step,retire_preserves_probe(rest,read,slot,index,retired,target,
                                        remember(read(i),i,old_first),remember(current(i),i,new_first),retired_word,different,target_not_tomb,later))


def successful_retirement_preserves_hit(retired_roster: list[Nat], survivor_roster: list[Nat],
        read: Fn[Nat,Nat], slot: Nat, index: Nat, retired: Nat, target: Nat,
        different: Eq[retired==target,False], target_not_tomb: Eq[1==target,False],
        retired_result: Eq[probe(retired_roster,read,retired,Nothing()),Hit(slot)],
        survivor_result: Eq[probe(survivor_roster,read,target,Nothing()),Hit(index)]) -> Eq[
        probe(survivor_roster,lambda q:retire_word(read,Hit(slot),q),target,Nothing()),Hit(index)]:
    return retire_preserves_probe(survivor_roster,read,slot,index,retired,target,Nothing(),Nothing(),
        hit_word(retired_roster,read,retired,slot,Nothing(),retired_result),different,target_not_tomb,survivor_result)
