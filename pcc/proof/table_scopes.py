"""Exact nested world, table and snapshot-view ownership restoration."""
from __future__ import annotations
from pcc.proof.table_scopes_source import (
    Scope,Scopes,Token,Tokens,owns_world,owns_view,snapshot_token,snapshot_entered,snapshot_leave,
    failed_snapshot,permanent_entered,permanent_leave,direct_table_scope,incremental_stop_scope,
)
from pcc.proof.prelude import And,Both,Eq,Refl
from pcc.proof.runtime import Bool,Nat


def snapshot_restores(table: Nat,world: Nat,view: Bool,flag: Bool) -> Eq[
        snapshot_leave(snapshot_entered(Scopes(table,world,view),flag),
            snapshot_token(Scopes(table,world,view),flag)),Scopes(table,world,view)]:
    match world,view,flag:
        case 0,False,False:
            return Refl()
        case 0,False,True:
            return Refl()
        case 0,True,True:
            return Refl()
        case 0,True,False:
            return Refl()
        case _,False,False:
            return Refl()
        case _,False,True:
            return Refl()
        case _,True,True:
            return Refl()
        case _,True,False:
            return Refl()


def snapshot_failure_restores(table: Nat,world: Nat,view: Bool) -> Eq[
        failed_snapshot(Scopes(table,world,view)),Scopes(table,world,view)]:
    match world:
        case 0:
            return Refl()
        case _:
            return Refl()


def permanent_restores(table: Nat,world: Nat,view: Bool) -> Eq[
        permanent_leave(permanent_entered(Scopes(table,world,view)),owns_world(Scopes(table,world,view))),
        Scopes(table,world,view)]:
    match world:
        case 0:
            return Refl()
        case _:
            return Refl()


def table_level_restores(table: Nat,world: Nat,view: Bool) -> Eq[
        direct_table_scope(Scopes(table,world,view)),Scopes(table,world,view)]:
    return Refl()


def incremental_stop_restores(table: Nat,world: Nat,view: Bool) -> Eq[
        incremental_stop_scope(Scopes(table,world,view)),Scopes(table,world,view)]:
    return Refl()


def snapshot_nested_borrows_existing_view(table: Nat,world: Nat) -> And[
        Eq[snapshot_token(Scopes(table,world+1,True),True),Tokens(False,False)],
        Eq[snapshot_leave(snapshot_entered(Scopes(table,world+1,True),True),Tokens(False,False)),
            Scopes(table,world+1,True)]]:
    return Both(Refl(),Refl())


from pcc.proof.table_callback_handoff_source import lock_steps,unlock_steps,world_stop_steps,world_release_steps

def one_table_level_in_actual_depth_model(table: Nat) -> Eq[
        unlock_steps(1,lock_steps(1,table)),table]:
    return Refl()


def one_world_level_in_actual_depth_model(world: Nat) -> Eq[
        world_release_steps(1,world_stop_steps(1,world)),world]:
    return Refl()
