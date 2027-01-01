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
        "_open_deferred_drops": "53d92e48d90303dbd998ed5d1cfe202e392bf82a25ba15cc53fcbce6b262d1c2",
        "_close_deferred_drops": "8db5f3db0659fdda91ebcd910b8f195eba6f334b05b276ee210642ef9ec7c906",
        "pcc_gc_defer_last_drop": "7ca66c5f74ef8192e7d37bcb76a072bdd99659de5f4bccd825e237f254240b07",
        "_drain_deferred_drops": "cfdb20fad9b7ba93583720c037c60d3bfa98e8b08434b01d29ca9419cf1be8f2",
    },
    "py_obj.py": {
        "_defer_collector_last_owner": "3a99d813b4f29d09e2704507513c276173dd284e6ee78f0a730b343aac3175e0",
        "_py_decref_prepare": "f0459709428cbd9969cfbcbdb2b0dcccda310b39c8262aa359542233756cbc69",
        "_py_decref_checked_tail": "6afe39b6c654ad9c1891595678130e5b2456ad0836165293a45e7ba0980ec700",
        "_release_known_counted": "549c1e1ec6ea1992bf60e74fa375911f6105bb2aab524531c925326cd922edc4",
        "_end_alone": "2e3b87add9563c9bb4ee83fd605a10f6d1818f2f06125d145e2b12a99b055ba9",
        "_leaf_ends_alone": "8b16b8e55d292df751f4397f180409fbf2536aad05d6827b94183bc0f1ac68ae",
        "_end_sequence_alone": "76fc59e66b6fcef7a414cdacbdddbbda1d9dca2d8ccfa628c02901e69879338e",
        "_end_dict_alone": "a5a5a551479f70a4596d211357ca69143650f362e9556c279a691796af6da38e",
        "_gc_maybe_auto_collect": "5312f59d9303b360a384314a33f169b10a1668ee7f572d8c342e738bf1b1a031",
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
    def naming(word):
        return {
            (path.name,f.name) for path in root.glob("*.py") for f in ast.parse(path.read_text()).body
            if isinstance(f,ast.FunctionDef) and any(isinstance(n,ast.Constant) and n.value==word for n in ast.walk(f))
        }

    if naming("pcc_gc_deferred_drop_scope") != {
        ("freestanding_gc_cycle_collector.py","_open_deferred_drops"),
        ("freestanding_gc_cycle_collector.py","_close_deferred_drops"),
        ("freestanding_gc_cycle_collector.py","pcc_gc_defer_last_drop"),
    }:
        raise ValueError("unexpected deferred drop scope access")
    # The only thread asks a word of the process whether the scope is open.
    # It is stored with the scope, in both functions that store that.
    if naming("pcc_last_drops_deferred") != {
        ("freestanding_gc_cycle_collector.py","_open_deferred_drops"),
        ("freestanding_gc_cycle_collector.py","_close_deferred_drops"),
        ("py_obj.py","_end_sequence_alone"),
        ("py_obj.py","_end_dict_alone"),
    }:
        raise ValueError("unexpected deferred drop word access")
    collector = ast.parse((root/"freestanding_gc_cycle_collector.py").read_text())
    for name, scope, value in (("_open_deferred_drops","pending",1),("_close_deferred_drops","null()",0)):
        if [ast.unparse(n) for n in function(collector,name).body[-2:]] != [
            f"global_store_ptr('pcc_gc_deferred_drop_scope', {scope})",
            f"store_i32(global_addr('pcc_last_drops_deferred'), 0, {value})",
        ]:
            raise ValueError("the deferred drop word differs from the scope: "+name)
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
The short ends of a list, a tuple and a dict on the only thread decline
while the word that is stored with the scope says that it is open.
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
