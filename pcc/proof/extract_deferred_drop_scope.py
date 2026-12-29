"""Bind the collector's local last-owner queue and actual terminal gates."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof import extract_private_return as tail
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT = Path(extract.RUNTIME)
FILES = {
    "freestanding_gc_backend0_collector.py": {
        "_settle_late_finalizers": "86c54f385b7e6894c96a48fe0489de22a8cad32ba6bc6e4c4c27a0a1aa6626b3",
        "_collect": "3962ab3edced17a8a9de5e55c79647c87a4a19a7014b0a955056ddb4747e524e",
        "_settle_value_only_clear": "d462b5219ab869996fa7b7a766d6a11fabf3811bfd38815f0603c0bc7e95f641",
        "_open_deferred_drops": "134dd7cdeb514a33306ec625683c884f2260aa5bc1020e0aaab389760f27e454",
        "_close_deferred_drops": "24838e019678169cd2f74ca45fa06dd36f62a19a16b5122fa74e3c599bf802c7",
        "pcc_gc_defer_last_drop": "7ca66c5f74ef8192e7d37bcb76a072bdd99659de5f4bccd825e237f254240b07",
        "_drain_deferred_drops": "ab361e26b386da7a47d11e17179d3756bd41c6f3574e97632c5a915a057b9507",
    },
    "py_obj.py": {
        "_defer_collector_last_owner": "3a99d813b4f29d09e2704507513c276173dd284e6ee78f0a730b343aac3175e0",
        "_py_decref_prepare": "201a932f85b1faf68dc23da9c3b64480a749795282d0f0a807cb8dc1a4a6c2b5",
        "_py_decref_checked_tail": "b1b0c8480d5df4946a04875002414928cd1cf0edc4c0f51d7eb9aaa2d91c0710",
        "_release_known_counted": "549c1e1ec6ea1992bf60e74fa375911f6105bb2aab524531c925326cd922edc4",
        "_end_alone": "de01bd11baedb83fc72621792889713b23414ececdf7d75998116fde444cc625",
        "_gc_maybe_auto_collect": "584dd8329684db425b9ac794ff5662811ddab1be7fa5688adea4b46570a716b2",
    },
}


def translate(root=ROOT):
    root = Path(root)
    for file, hashes in FILES.items():
        t = ast.parse((root/file).read_text())
        validate_bindings(t, {n: ("function",n) for n in hashes})
        for n,wanted in hashes.items():
            if hashlib.sha256(normalized(function(t,n)).encode()).hexdigest()!=wanted:
                raise ValueError("unsupported deferred drop source: "+n)
    scopes = set()
    name = "pcc_gc_deferred_drop_scope"
    for path in root.glob("*.py"):
        for f in ast.parse(path.read_text()).body:
            if isinstance(f,ast.FunctionDef) and any(isinstance(n,ast.Constant) and n.value==name for n in ast.walk(f)):
                scopes.add((path.name,f.name))
    if scopes != {
        ("freestanding_gc_backend0_collector.py","_open_deferred_drops"),
        ("freestanding_gc_backend0_collector.py","_close_deferred_drops"),
        ("freestanding_gc_backend0_collector.py","pcc_gc_defer_last_drop"),
    }:
        raise ValueError("unexpected deferred drop scope access")
    managed = ast.parse((root/"py_obj.py").read_text())
    binding = ast.parse('pcc_gc_defer_last_drop = extern("pcc_gc_defer_last_drop", (c_ptr,), c_int64)').body[0]
    if sum(normalized(n)==normalized(binding) for n in managed.body)!=1:
        raise ValueError("changed last-drop TLS-owner ABI")
    # Actual whole collector publication, ordinary/extension survivor
    # handoff and all-depth table/world transitions remain separately bound.
    tail.translate(root)
    return '''"""Actual last counted owner transfer during stopped GC.

The source's TLS scope points to a private collector stack FIFO. Opening
requires a stopped world and no previously open scope. The helper checks
its own TLS scope (no cross-module raw TLS access), stopped-world ownership
and actual count=1, and appends
a record without changing that count. NULL allocation fail-stops; it
does not run a terminal drop under lock. Closing checks the exact pointer.
The four terminal paths (prepared, checked fast-last, checked general,
known) return before any decrement or terminal finish when the helper
takes this owner; the single-thread quiet leaf bypass has no user code.
The collector opens before preparing weak callbacks, closes before
releasing all table/world levels for user callbacks, reopens after
reacquiring both, and closes after its final dematerialization. The
late-finalizer settlement may repeat the close/user/open sequence; its
actual source and bounded repeated window are separately proved in
late_finalizers, then the same active scope resumes.
The private FIFO detaches both ends, loads the next record before
returning the original owner, and frees each record. It is drained
after the final all-depth release, even with no survivor-array entries.
The ordinary refcount proof's zero is a logical debit; physical count 1
and the transferred owner remain until the FIFO is consumed. Private
allocator disjointness, valid original counted owners and exact STW
admission are the remaining refinement premises.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat, Bool, Data
from dataclasses import dataclass
from pcc.proof.lists import append


def may_defer(active: Bool,stopped: Bool,count: Nat) -> Bool:
    return active and stopped and count==1


def enqueue(items: list[Nat],owner: Nat) -> list[Nat]:
    return append(items,[owner])


class Event(Data):
    pass


@dataclass(frozen=True)
class Open(Event):
    pass


@dataclass(frozen=True)
class Close(Event):
    pass


@dataclass(frozen=True)
class RunUser(Event):
    pass


@dataclass(frozen=True)
class Disposal(Event):
    pass


@dataclass(frozen=True)
class Drain(Event):
    pass


def source_scope(user: Bool) -> list[Event]:
    return [Open(),Close(),RunUser(),Open(),Disposal(),Close(),Drain()] if user else [
        Open(),Disposal(),Close(),Drain()]


def next_scope(active: Bool,event: Event) -> Bool:
    match event:
        case Open():
            return True
        case Close():
            return False
        case _:
            return active


def allowed(active: Bool,event: Event) -> Bool:
    match event:
        case Open():
            return not active
        case Close():
            return active
        case RunUser():
            return not active
        case Disposal():
            return active
        case Drain():
            return not active
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
