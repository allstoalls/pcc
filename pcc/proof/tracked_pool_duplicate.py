"""Conservation of a selected pooled node through duplicate materialization."""
from __future__ import annotations

from pcc.proof.arithmetic import monus_back, nat_eq_refl, nat_eq_true
from pcc.proof.division import mod_less
from pcc.proof.prelude import Eq, Refl, monus, trans
from pcc.proof.runtime import Bool, Nat, impossible, linear, nonneg, rewrite
from pcc.proof.tracked_pool_duplicate_source import (
    duplicate_count, duplicate_head, duplicate_total, recycled_next, probe_shard, skip_scan,
)
from pcc.proof.materialized_node import sharded, side_after_shard
from pcc.proof.memory import At, Done, Link, Memory, cell
from pcc.proof.primary_side_index import duplicate_preserves_node
from pcc.proof.primary_side_index_source import actual_side_insert


def pooled(lengths: list[Nat]) -> Nat:
    match lengths:
        case []:
            return 0
        case [count, *rest]:
            return count + pooled(rest)


def has_donor(lengths: list[Nat]) -> Bool:
    match lengths:
        case []:
            return False
        case [count, *rest]:
            return 0 < count or has_donor(rest)


def empty_scan(lengths: list[Nat], zero: Eq[pooled(lengths), 0]) -> Eq[has_donor(lengths), False]:
    match lengths:
        case []:
            return Refl()
        case [count, *rest]:
            head: Eq[count, 0] = linear(zero)
            tail: Eq[pooled(rest), 0] = linear(zero)
            return rewrite(head, empty_scan(rest, tail))


def merged_skip_has_no_donor(lengths: list[Nat],
        skip: Eq[skip_scan(True, pooled(lengths)), True]) -> Eq[has_donor(lengths), False]:
    return empty_scan(lengths, nat_eq_true(pooled(lengths), 0, skip))


def local_probe_preserved(total: Nat) -> Eq[skip_scan(False, total), False]:
    return Refl()


def occupied_scan_preserved(total: Nat, positive: Eq[0 < total, True]) -> Eq[skip_scan(True, total), False]:
    match total:
        case 0:
            return impossible(positive)
        case _:
            return Refl()


def bounded_probe(index: Nat,probe: Nat) -> Eq[probe_shard(index,probe)<32,True]:
    return mod_less(index+probe,32,Refl())


def shared_total_restored(total: Nat,positive: Eq[0<total,True],
        cap: Eq[total<=4096,True]) -> Eq[duplicate_total(total),total]:
    room: Eq[4096<=monus(total,1),False] = linear(monus_back(total,1,linear(positive)),cap)
    return rewrite(room,linear(monus_back(total,1,linear(positive))))


def same_shard_count_restored(count: Nat,index: Nat,
        positive: Eq[0<count,True]) -> Eq[duplicate_count(count,index,index,index),count]:
    return rewrite(nat_eq_refl(index),linear(monus_back(count,1,linear(positive))))


def donor_count_decreases(count: Nat,donor: Nat,dest: Nat,
        different: Eq[donor==dest,False]) -> Eq[
        duplicate_count(count,donor,donor,dest),monus(count,1)]:
    return rewrite(different,rewrite(nat_eq_refl(donor),Refl()))


def destination_count_increases(count: Nat,donor: Nat,dest: Nat,
        different: Eq[dest==donor,False]) -> Eq[
        duplicate_count(count,dest,donor,dest),count+1]:
    return rewrite(different,rewrite(nat_eq_refl(dest),Refl()))


def other_count_preserved(count: Nat,index: Nat,donor: Nat,dest: Nat,
        not_donor: Eq[index==donor,False],not_dest: Eq[index==dest,False]) -> Eq[
        duplicate_count(count,index,donor,dest),count]:
    return rewrite(not_donor,rewrite(not_dest,Refl()))


def transfer_pair_conserves(a: Nat,b: Nat,positive: Eq[0<a,True]) -> Eq[
        monus(a,1)+(b+1),a+b]:
    return linear(monus_back(a,1,linear(positive)))


def dest_head_is_candidate(head: Nat,donor: Nat,dest: Nat,candidate: Nat,following: Nat) -> Eq[
        duplicate_head(head,dest,donor,dest,candidate,following),candidate]:
    return rewrite(nat_eq_refl(dest),Refl())


def donor_head_is_successor(head: Nat,donor: Nat,dest: Nat,candidate: Nat,following: Nat,
        distinct: Eq[donor==dest,False]) -> Eq[
        duplicate_head(head,donor,donor,dest,candidate,following),following]:
    return rewrite(distinct,rewrite(nat_eq_refl(donor),Refl()))


def same_shard_recycle_links_following(head: Nat,index: Nat,following: Nat) -> Eq[
        recycled_next(head,index,index,following),following]:
    return rewrite(nat_eq_refl(index),Refl())


def transferred_recycle_links_destination(head: Nat,donor: Nat,dest: Nat,following: Nat,
        distinct: Eq[dest==donor,False]) -> Eq[
        recycled_next(head,donor,dest,following),head]:
    return rewrite(distinct,Refl())


def retagged_duplicate_preserves_index(m: Memory,obj: Nat,candidate: Nat,shard: Nat,
        side_block: Nat,side_offset: Nat,existing: Nat,
        apart: Eq[side_block==candidate,False],
        occupied: Eq[cell(m,At(side_block,side_offset),0),Link(At(existing,0))]) -> Eq[
        actual_side_insert(sharded(m,candidate,shard),At(obj,0),At(candidate,0),At(side_block,side_offset)),
        Done(sharded(m,candidate,shard),nonneg(0))]:
    return duplicate_preserves_node(sharded(m,candidate,shard),obj,candidate,side_block,side_offset,
        existing,trans(side_after_shard(m,candidate,shard,side_block,side_offset,apart),occupied))
