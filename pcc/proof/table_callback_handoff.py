"""Exact borrowed table depth and no-park ownership across GC callbacks."""
from __future__ import annotations
from pcc.proof.arithmetic import suc_add, zero_add, monus_back
from pcc.proof.lock_handoff import acquired_prefix, fill, final_unlock_releases_all, rollback
from pcc.proof.lock_handoff_source import shards, table_level
from pcc.proof.table_callback_handoff_source import (
    lock_steps, unlock_steps, world_release_steps, world_stop_steps,
    note_world_released, note_world_restored,
)
from pcc.proof.prelude import And, Both, Eq, Refl, cong, trans
from pcc.proof.runtime import Nat, suc, linear


def releases_every_level(depth: Nat) -> Eq[unlock_steps(depth,depth),0]:
    match depth:
        case 0:
            return Refl()
        case _:
            return releases_every_level(depth-1)


def acquires_every_level(n: Nat,depth: Nat) -> Eq[lock_steps(n,depth),depth+n]:
    match n:
        case 0:
            return Refl()
        case _:
            return trans(acquires_every_level(n-1,suc(depth)),suc_add(depth,n-1))


def callback_all_table_levels_zero(depth: Nat,other: Nat) -> And[
        Eq[unlock_steps(depth,depth),0],
        Eq[other+table_level(unlock_steps(depth,depth)),other]]:
    return Both(releases_every_level(depth),
        cong(lambda d:other+table_level(d),releases_every_level(depth)))


def callback_every_shard_released(depth_more: Nat,shard: Nat) -> And[
        Eq[unlock_steps(suc(depth_more),suc(depth_more)),0],
        Eq[rollback(shards(),shard,fill(shards(),0,shard,False)),False]]:
    return Both(releases_every_level(suc(depth_more)),final_unlock_releases_all(shard))


def callback_restores_depth(depth: Nat) -> Eq[
        lock_steps(depth,unlock_steps(depth,depth)),depth]:
    return trans(cong(lambda d:lock_steps(depth,d),releases_every_level(depth)),
        trans(acquires_every_level(depth,0),zero_add(depth)))


def callback_restores_caller_lease(depth: Nat,other: Nat) -> Eq[
        other+table_level(lock_steps(depth,unlock_steps(depth,depth))),other+table_level(depth)]:
    return cong(lambda d:other+table_level(d),callback_restores_depth(depth))

def world_releases_every_level(depth: Nat) -> Eq[world_release_steps(depth,depth),0]:
    match depth:
        case 0:
            return Refl()
        case _:
            return world_releases_every_level(depth-1)


def world_acquires_every_level(n: Nat,depth: Nat) -> Eq[world_stop_steps(n,depth),depth+n]:
    match n:
        case 0:
            return Refl()
        case _:
            return trans(world_acquires_every_level(n-1,suc(depth)),suc_add(depth,n-1))


def world_restores_depth(depth: Nat) -> Eq[world_stop_steps(depth,world_release_steps(depth,depth)),depth]:
    return trans(cong(lambda d:world_stop_steps(depth,d),world_releases_every_level(depth)),
        trans(world_acquires_every_level(depth,0),zero_add(depth)))


def released_record_restored(old: Nat,depth: Nat) -> Eq[
        note_world_restored(note_world_released(old,depth),depth),old]:
    return linear(monus_back(old+depth,depth,linear()))


def both_open(table: Nat,world: Nat,other: Nat) -> And[
        Eq[unlock_steps(table,table),0],
        And[Eq[world_release_steps(world,world),0],
            Eq[other+table_level(unlock_steps(table,table)),other]]]:
    return Both(releases_every_level(table),Both(world_releases_every_level(world),
        callback_all_table_levels_zero(table,other).right))


def both_restored(table: Nat,world: Nat,other: Nat,record: Nat) -> And[
        Eq[lock_steps(table,unlock_steps(table,table)),table],
        And[Eq[world_stop_steps(world,world_release_steps(world,world)),world],
            And[Eq[other+table_level(lock_steps(table,unlock_steps(table,table))),other+table_level(table)],
                Eq[note_world_restored(note_world_released(record,world),world),record]]]]:
    return Both(callback_restores_depth(table),Both(world_restores_depth(world),
        Both(callback_restores_caller_lease(table,other),released_record_restored(record,world))))
