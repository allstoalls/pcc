"""Preserve distinct live keys for the actual locked successful hash bind.

The source-bound hash probe and span-before-key publication are imported
from the checked allocator projections. A resident matching the requested
key must be reachable by its actual probe, a still-explicit invariant.
The result proves absence from a vacancy and preserves pairwise uniqueness;
it does not establish reachability for every resident or concurrent safety.
Keys use the probe projection's encoding (0 empty, 1 tombstone, live
positive machine key plus one). Geometry, valid disjoint storage,
non-wrapping arithmetic and exclusive ownership are still premises.
The separate source projections establish key/span writes and occupancy;
this theorem is about the post-publication live key identity only.
"""
from __future__ import annotations

from pcc.proof.allocator_hash_probe_source import probe, Hit, Vacancy
from pcc.proof.allocator_probe_roster_source import vacant
from pcc.proof.allocator_radix_slab_source import bind_table
from pcc.proof.allocator_hash_probe import published_key, other_key_unchanged
from pcc.proof.allocator_rehash_source import live
from pcc.proof.arithmetic import nat_eq_true, nat_eq_refl
from pcc.proof.collector_refinement import differ, distinct, true_is_false
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Refl, Inl, Inr, Nothing, absurd, cong, sym, trans
from pcc.proof.runtime import Nat, Fn, rewrite


def vacancy_absent(read: Fn[Nat,Nat],roster: list[Nat],key: Nat,slot: Nat,index: Nat,
        result: Eq[probe(roster,read,key,Nothing()),Vacancy(slot)],
        reachable: Fn[Eq[read(index),key],Eq[probe(roster,read,key,Nothing()),Hit(index)]]) -> Eq[read(index)==key,False]:
    return differ(read(index),key,lambda same:
        true_is_false(vacant(probe(roster,read,key,Nothing())),cong(vacant,result),cong(vacant,reachable(same))))


def key_after_bind(read: Fn[Nat,Fn[Nat,Nat]],table: Nat,cap: Nat,slot: Nat,key: Nat,span: Nat,
        index: Nat,inside: Eq[index<cap,True]) -> Eq[
        bind_table(read,table,cap,slot,key,span,table,64+index*8),
        key if index==slot else read(table)(64+index*8)]:
    match known(index==slot):
        case Inl(same):
            return rewrite(nat_eq_true(index,slot,same),rewrite(nat_eq_refl(slot),published_key(read,table,cap,slot,key,span)))
        case Inr(away):
            return rewrite(away,other_key_unchanged(read,table,cap,slot,key,span,index,inside,away))


def bind_live_pair_unique(read: Fn[Nat,Fn[Nat,Nat]],table: Nat,cap: Nat,slot: Nat,key: Nat,span: Nat,
        roster: list[Nat],i: Nat,j: Nat,inside_i: Eq[i<cap,True],inside_j: Eq[j<cap,True],
        apart: Eq[i==j,False],
        result: Eq[probe(roster,lambda q:read(table)(64+q*8),key,Nothing()),Vacancy(slot)],
        reach_i: Fn[Eq[read(table)(64+i*8),key],Eq[probe(roster,lambda q:read(table)(64+q*8),key,Nothing()),Hit(i)]],
        reach_j: Fn[Eq[read(table)(64+j*8),key],Eq[probe(roster,lambda q:read(table)(64+q*8),key,Nothing()),Hit(j)]],
        left: Eq[live(bind_table(read,table,cap,slot,key,span,table,64+i*8)),True],
        right: Eq[live(bind_table(read,table,cap,slot,key,span,table,64+j*8)),True],
        uniqueness: Fn[Eq[live(read(table)(64+i*8)),True],Eq[live(read(table)(64+j*8)),True],
            Eq[read(table)(64+i*8)==read(table)(64+j*8),False]]) -> Eq[
        bind_table(read,table,cap,slot,key,span,table,64+i*8)==bind_table(read,table,cap,slot,key,span,table,64+j*8),False]:
    current: Fn[Nat,Nat] = lambda q:bind_table(read,table,cap,slot,key,span,table,64+q*8)
    old: Fn[Nat,Nat] = lambda q:read(table)(64+q*8)
    match known(i==slot):
        case Inl(same_i):
            match known(j==slot):
                case Inl(same_j):
                    return absurd(distinct(i,j,apart,trans(nat_eq_true(i,slot,same_i),sym(nat_eq_true(j,slot,same_j)))))
                case Inr(away_j):
                    new_i: Eq[current(i),key] = rewrite(nat_eq_true(i,slot,same_i),published_key(read,table,cap,slot,key,span))
                    old_j: Eq[current(j),old(j)] = other_key_unchanged(read,table,cap,slot,key,span,j,inside_j,away_j)
                    absent=vacancy_absent(old,roster,key,slot,j,result,reach_j)
                    return differ(current(i),current(j),lambda same:
                        distinct(old(j),key,absent,trans(sym(old_j),trans(sym(same),new_i))))
        case Inr(away_i):
            match known(j==slot):
                case Inl(same_j):
                    old_i: Eq[current(i),old(i)] = other_key_unchanged(read,table,cap,slot,key,span,i,inside_i,away_i)
                    new_j: Eq[current(j),key] = rewrite(nat_eq_true(j,slot,same_j),published_key(read,table,cap,slot,key,span))
                    absent=vacancy_absent(old,roster,key,slot,i,result,reach_i)
                    return differ(current(i),current(j),lambda same:
                        distinct(old(i),key,absent,trans(sym(old_i),trans(same,new_j))))
                case Inr(away_j):
                    old_i: Eq[current(i),old(i)] = other_key_unchanged(read,table,cap,slot,key,span,i,inside_i,away_i)
                    old_j: Eq[current(j),old(j)] = other_key_unchanged(read,table,cap,slot,key,span,j,inside_j,away_j)
                    old_unique=uniqueness(rewrite(sym(old_i),left))(rewrite(sym(old_j),right))
                    return rewrite(old_i,rewrite(old_j,old_unique))
