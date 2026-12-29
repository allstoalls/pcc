"""Actual direct tracked-table scope ledger.

Exactly eleven function bodies directly call the raw table lock/unlock;
the collector and all-depth handoff are proved separately. The incremental
stop always adds one successful world level and one table level on the
work path, releases them in reverse order; conflict exits before the
table acquisition release the world alone. Node-pool count/drain and
first flag-mode transition each take and give one recursive table level.

Snapshot and permanent generation enter borrow a preexisting stopped
world independently of table depth, otherwise acquire one world stop.
Snapshot acquires a materialized view only if in flag mode and not yet
materialized. A failed materialization releases the table and only its
owned world level; the materialization rollback contract is separate.
On success both ownership bits are returned, and the snapshot caller's
try/finally always consumes that exact token. The permanent change and
count consume their own world token after flag/metadata operations,
with no user dispatch in the pinned source scope. The lexical model
is conditional on successful underlying lock/world primitives and
materialization contracts, not a bound on lock waiting or proof of
arbitrary third-party callbacks.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat,Data
from pcc.proof.prelude import monus
from dataclasses import dataclass


class Scope(Data):
    pass


@dataclass(frozen=True)
class Scopes(Scope):
    table: Nat
    world: Nat
    materialized: Bool


class Token(Data):
    pass


@dataclass(frozen=True)
class Tokens(Token):
    world: Bool
    view: Bool


def owns_world(before: Scope) -> Bool:
    return before.world==0


def owns_view(before: Scope,flag: Bool) -> Bool:
    return flag and not before.materialized


def snapshot_token(before: Scope,flag: Bool) -> Token:
    return Tokens(owns_world(before),owns_view(before,flag))


def snapshot_entered(before: Scope,flag: Bool) -> Scope:
    return Scopes(before.table+1,1 if owns_world(before) else before.world,
        before.materialized or flag)


def snapshot_leave(inside: Scope,token: Token) -> Scope:
    return Scopes(monus(inside.table,1),monus(inside.world,1) if token.world else inside.world,
        False if token.view else inside.materialized)


def failed_snapshot(before: Scope) -> Scope:
    return snapshot_leave(Scopes(before.table+1,1 if owns_world(before) else before.world,before.materialized),
        Tokens(owns_world(before),False))


def permanent_entered(before: Scope) -> Scope:
    return Scopes(before.table+1,1 if owns_world(before) else before.world,before.materialized)


def permanent_leave(inside: Scope,own: Bool) -> Scope:
    return snapshot_leave(inside,Tokens(own,False))


def direct_table_scope(before: Scope) -> Scope:
    return Scopes(monus(before.table+1,1),before.world,before.materialized)


def incremental_stop_scope(before: Scope) -> Scope:
    return Scopes(monus(before.table+1,1),monus(before.world+1,1),before.materialized)
