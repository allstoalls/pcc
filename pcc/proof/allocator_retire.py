"""Preserve a surviving live key's probe reachability across tombstoning."""
from __future__ import annotations

from pcc.proof.allocator_hash_probe_source import Hit, probe, clear
from pcc.proof.allocator_hash_probe import first_hit
from pcc.proof.allocator_retire_source import retire_word
from pcc.proof.allocator_rehash_source import live
from pcc.proof.allocator_rehash import word_other
from pcc.proof.allocator_probe_roster_source import occupancy
from pcc.proof.allocator_reserve import occupancy_reuse
from pcc.proof.arithmetic import band_left, band_right, not_true
from pcc.proof.collector_refinement import true_is_false
from pcc.proof.loops import known
from pcc.proof.lists import append
from pcc.proof.prelude import Eq, Refl, Inl, Inr, Maybe, trans, absurd, cong, sym
from pcc.proof.runtime import Nat, Fn, rewrite


def tombstone_clear(prefix: list[Nat],read: Fn[Nat,Nat],slot: Nat,target: Nat,
        path: Eq[clear(prefix,read,target),True],target_live: Eq[1==target,False]) -> Eq[
        clear(prefix,lambda q:retire_word(read,Hit(slot),q),target),True]:
    match prefix:
        case []:
            return Refl()
        case [i,*rest]:
            later=band_right(not(read(i)==0),not(read(i)==target) and clear(rest,read,target),path)
            remaining=band_right(not(read(i)==target),clear(rest,read,target),later)
            proof=tombstone_clear(rest,read,slot,target,remaining,target_live)
            match known(i==slot):
                case Inl(same):
                    return rewrite(same,rewrite(target_live,proof))
                case Inr(away):
                    return rewrite(away,rewrite(
                        not_true(read(i)==0,band_left(not(read(i)==0),not(read(i)==target) and clear(rest,read,target),path)),
                        rewrite(not_true(read(i)==target,band_left(not(read(i)==target),clear(rest,read,target),later)),proof)))


def surviving_hit(prefix: list[Nat],index: Nat,tail: list[Nat],read: Fn[Nat,Nat],
        slot: Nat,target: Nat,first: Maybe[Nat],path: Eq[clear(prefix,read,target),True],
        nonzero: Eq[target==0,False],target_live: Eq[1==target,False],
        hit: Eq[read(index),target],different: Eq[index==slot,False]) -> Eq[
        probe(append(prefix,[index,*tail]),lambda q:retire_word(read,Hit(slot),q),target,first),Hit(index)]:
    return first_hit(prefix,index,tail,lambda q:retire_word(read,Hit(slot),q),target,first,
        tombstone_clear(prefix,read,slot,target,path,target_live),nonzero,
        trans(word_other(read,slot,1,index,different),hit))


def retirement_occupancy(read: Fn[Nat,Nat],slot: Nat,n: Nat,
        inside: Eq[slot<n,True],nonempty: Eq[read(slot)==0,False]) -> Eq[
        occupancy(lambda q:retire_word(read,Hit(slot),q),n),occupancy(read,n)]:
    return occupancy_reuse(read,slot,1,n,inside,nonempty,Refl())


def surviving_word(read: Fn[Nat,Nat],slot: Nat,index: Nat,
        survives: Eq[live(retire_word(read,Hit(slot),index)),True]) -> Eq[
        retire_word(read,Hit(slot),index),read(index)]:
    match known(index==slot):
        case Inr(away):
            return word_other(read,slot,1,index,away)
        case Inl(same):
            equal: Eq[retire_word(read,Hit(slot),index),1] = rewrite(same,Refl())
            dead: Eq[False,True] = trans(sym(cong(live,equal)),survives)
            return absurd(true_is_false(False,dead,Refl()))


def retirement_preserves_pairwise_uniqueness(read: Fn[Nat,Nat],slot: Nat,i: Nat,j: Nat,
        left: Eq[live(retire_word(read,Hit(slot),i)),True],
        right: Eq[live(retire_word(read,Hit(slot),j)),True],
        distinct: Fn[Eq[live(read(i)),True],Eq[live(read(j)),True],Eq[read(i)==read(j),False]]) -> Eq[
        retire_word(read,Hit(slot),i)==retire_word(read,Hit(slot),j),False]:
    old_left=surviving_word(read,slot,i,left)
    old_right=surviving_word(read,slot,j,right)
    old=distinct(rewrite(sym(old_left),left))(rewrite(sym(old_right),right))
    return rewrite(old_left,rewrite(old_right,old))
