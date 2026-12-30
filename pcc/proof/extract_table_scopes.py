"""Census and pair the remaining direct tracked-table leases in runtime."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof.extract_primary_side_index import function

ROOT=Path(extract.RUNTIME)
FILES={
    "freestanding_gc_cycle_collector.py":{
        "_collect":"8e804b69b2c7d7ee9c52a3138eb42d2fea6df9b16d591fc69f3f74cdf7634bf8",
        "_settle_value_only_clear": "277f448f9c22c9a936891ae7696a349c0075af234418aeaa6ea4c0b95c15da8e",
        "_settle_managed_buffers": "473d4a1fb06705b484fc4c9dae23bef2cad3ef8dea2f8c1a36db8c81040793b2",
    },
    "py_obj_gc.py":{
        "_tracked_snapshot_enter":"6d0d739211f22f15806dbac397b9639622533bb9bc9e871da2436de33187d83f",
        "_tracked_snapshot_leave":"8a05a548760d143eeaf3e8acdce12860f4910437d924fbecfbb36abfee266235",
        "py_gc_get_objects":"d42695c5d6f41d2e0e8f27343e1940040597850e56aaa53e707897eb17e7f18f",
    },
    "freestanding_gc_tracking.py":{
        "pcc_gc_default_table_release_held":"5190a063c67f1f67cb8f0d936ffe950f808f07761f84067dc532df3e4122448a",
        "pcc_gc_default_table_reacquire_held":"3cfcfdb02d05101330109d25a58bb38c782b1bfd62b315af5041cabea8235f66",
        "pcc_gc_tracked_node_pool_cached_count":"32147c5ab50b26eecd2dae12e9d80ed449dd36f874401f5e52fa8e32c22a5641",
        "pcc_gc_tracked_node_pool_drain":"d637c772b11cd6e9b7567fb4189611f9a25b364fc2d699a0041abd24910a5632",
        "pcc_gc_tracking_enter_flag_mode":"a8ba2868fe71d37cc938aaf268c2677f06a5042c855e48c806fb26d5a300b5fa",
    },
    "freestanding_gc_permanent.py":{
        "_enter":"981066dc6c31172c991fa40d6fab9e49f3cd087f11290da5ad2fcf202078abe4",
        "_leave":"cf6a004bf931271a5fe9e729c322cc2432edef214627c38ab41fe8da3af3f7fd",
        "_change":"4930505c812037ea3a70524a2043709c96dc047379a52e3e8ea2383942f6faad",
        "_each":"7a15d27bdbe99658cb82cd0240c6b31861523644abd5cfd8120c064a466554eb",
        "py_gc_get_freeze_count":"6393ad968e9e3ca43358fc1544ded00f277b531c4e82d5b5f9e301f1ac548c47",
    },
    "freestanding_gc_cycle_incremental.py":{
        "_stop":"c4f79411f619abf9a4bb981ec7948c9d967d1faa238df7de3a764ced104cb991",
    },
}
DIRECT={
    ("freestanding_gc_cycle_collector.py","_collect"):(1,3),
    ("py_obj_gc.py","_tracked_snapshot_enter"):(1,1),
    ("py_obj_gc.py","_tracked_snapshot_leave"):(0,1),
    ("freestanding_gc_tracking.py","pcc_gc_default_table_release_held"):(0,1),
    ("freestanding_gc_tracking.py","pcc_gc_default_table_reacquire_held"):(1,0),
    ("freestanding_gc_tracking.py","pcc_gc_tracked_node_pool_cached_count"):(1,1),
    ("freestanding_gc_tracking.py","pcc_gc_tracked_node_pool_drain"):(1,1),
    ("freestanding_gc_tracking.py","pcc_gc_tracking_enter_flag_mode"):(1,2),
    ("freestanding_gc_permanent.py","_enter"):(1,0),
    ("freestanding_gc_permanent.py","_leave"):(0,1),
    ("freestanding_gc_cycle_incremental.py","_stop"):(1,1),
}


def translate(root=ROOT):
    root=Path(root)
    for file,hashes in FILES.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{name:("function",name) for name in hashes})
        for name,wanted in hashes.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
                raise ValueError("unsupported direct table scope: "+name)
    actual={}
    pair_callers={}
    for path in root.glob("*.py"):
        for fn in ast.parse(path.read_text()).body:
            if not isinstance(fn,ast.FunctionDef):
                continue
            calls=[n.func.id for n in ast.walk(fn) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)]
            names=("pcc_gc_default_table_lock","pcc_gc_default_table_unlock")
            counts=tuple(calls.count(name) for name in names)
            # No unexamined function takes a callable alias of the leases.
            references=sum(isinstance(n,ast.Name) and n.id in names for n in ast.walk(fn))
            if references!=sum(counts):
                raise ValueError("aliased direct table lease")
            if any(counts):
                actual[(path.name,fn.name)]=counts
            local={
                "py_obj_gc.py":("_tracked_snapshot_enter","_tracked_snapshot_leave"),
                "freestanding_gc_permanent.py":("_enter","_leave"),
            }.get(path.name)
            if local:
                c=tuple(calls.count(name) for name in local)
                if any(c):
                    pair_callers[(path.name,fn.name)]=c
    if actual!=DIRECT:
        raise ValueError("unaccounted direct table lease caller")
    if pair_callers!={("py_obj_gc.py","py_gc_get_objects"):(1,1),
                      ("freestanding_gc_permanent.py","_change"):(1,1),
                      ("freestanding_gc_permanent.py","py_gc_get_freeze_count"):(1,1)}:
        raise ValueError("unaccounted paired table scope caller")
    return '''"""Actual direct tracked-table scope ledger.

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
'''


if __name__=="__main__":
    sys.stdout.write(translate())
