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
    "freestanding_gc_cycle_collector.py": {
        "_settle_late_finalizers": "cdac96c5c9c1fd45c5670782e2461dc7e6a6834473570033c1484b079b37cd71",
        "_collect": "8e804b69b2c7d7ee9c52a3138eb42d2fea6df9b16d591fc69f3f74cdf7634bf8",
        "_settle_value_only_clear": "277f448f9c22c9a936891ae7696a349c0075af234418aeaa6ea4c0b95c15da8e",
        "_settle_managed_buffers": "3bf6fda83f997393ac64c65b27df62923626e794a32b23c4cd5aba62017c3f26",
        "_open_deferred_drops": "170f86621b593c3aa05841b2cf5c13a6ef7ea92be9dd5e788a8fb24d41d95a46",
        "_close_deferred_drops": "0cfd79b9eec66c33b5a0b671c194dd90c6a2eccb959dc19f720cb4658700e6d1",
        "pcc_gc_defers_last_drops": "872091155835c9ea57bfe3160d6b004539f44f83339fed75c4f045848fe29e3d",
        "pcc_gc_defer_last_drop": "7ca66c5f74ef8192e7d37bcb76a072bdd99659de5f4bccd825e237f254240b07",
        "_drain_deferred_drops": "cfdb20fad9b7ba93583720c037c60d3bfa98e8b08434b01d29ca9419cf1be8f2",
    },
    "py_obj.py": {
        "_defer_collector_last_owner": "3a99d813b4f29d09e2704507513c276173dd284e6ee78f0a730b343aac3175e0",
        "_py_decref_prepare": "f0459709428cbd9969cfbcbdb2b0dcccda310b39c8262aa359542233756cbc69",
        "_py_decref_checked_tail": "6afe39b6c654ad9c1891595678130e5b2456ad0836165293a45e7ba0980ec700",
        "_release_known_counted": "549c1e1ec6ea1992bf60e74fa375911f6105bb2aab524531c925326cd922edc4",
        "_end_alone": "24a109a5d5fc96e39c2d95cf7e720416600f98685422c29db6824b9523a127c2",
        "_leaf_ends_alone": "6c0cd099f83d1293fc58126d38bf8ff599191bac77d1665374f405998fd775c2",
        "_sequence_ends_alone": "127152c455a0331e2b545d64e8611701cce6486e94205794e434b17bc53842f4",
        "_gc_maybe_auto_collect": "0a233ebea4f054e447ceb858feeb8dcd13e7df63d2cac86666450e9c0b477a96",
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
        ("freestanding_gc_cycle_collector.py","_open_deferred_drops"),
        ("freestanding_gc_cycle_collector.py","_close_deferred_drops"),
        ("freestanding_gc_cycle_collector.py","pcc_gc_defer_last_drop"),
        ("freestanding_gc_cycle_collector.py","pcc_gc_defers_last_drops"),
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
