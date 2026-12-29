"""Bind both actual early weak callback-counting loops and queue acquisition."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof.extract_late_weakref import translate as late_translate
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT = Path(extract.RUNTIME)
FINGERPRINTS = {
    "py_weakref_queue_gc0_candidates": "b03ef970758b97bd508433a6f74a1f05d80ee547bfb0e9e4fa89c9a47b3e93b9",
    "py_weakref_queue_gc0_batch": "153225151773f4b66e9fed55e1a2c1f58315f76e78c48050183fa1aa074d804a",
    "_queue_callback_hold": "c3aa1dbeefb78ee533d592356024622a3863a0c3aa884cf2720931f29766e2c2",
    "_defer_weakref": "fe3919286b8591643ee41f1103df08fb72b3c7342be6b17f3db5352fe080a681",
    "_gc0_clear_entries": "84e2807e57ff5d072d16c3da5ae7df1b9fd98bfb60fe5e1439cab95bf8af1ab9",
    "_open_late_window": "9e2d30deba94cce06d8cd1cd5dfbd2b51ce9a759ddf218508b6ac21fd6530a74",
    "_stands_for": "5472676139edaf78c13493c6c5899762792863571893c23b1a457d0cc272bcc0",
}


def translate(weak=ROOT / "py_weakref.py", collector=ROOT / "freestanding_gc_backend0_collector.py"):
    # Reuse source binding of the exact weak predicate and weak object layout.
    late_translate(weak, collector)
    tree = ast.parse(Path(weak).read_text())
    validate_bindings(tree, {
        **{n: ("function", n) for n in FINGERPRINTS},
        "py_incref": ("other", "py_incref"),
        "_callback_can_run": ("function", "_callback_can_run"),
        "_target_directory_available": ("function", "_target_directory_available"),
        "_target_directory_head": ("function", "_target_directory_head"),
        **{n: ("pcc.unsafe", n) for n in ("load_ptr", "load_i32", "store_ptr", "ptr_is_null",
                                         "ptr_eq", "is_tagged_int", "global_load_ptr", "malloc")},
    })
    for name, digest in FINGERPRINTS.items():
        if hashlib.sha256(normalized(function(tree, name)).encode()).hexdigest() != digest:
            raise ValueError("unsupported early weak source: " + name)
    expected = ast.parse('py_incref = extern("py_incref", (c_ptr,), c_void)').body[0]
    found = [n for n in tree.body if isinstance(n, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id == "py_incref" for t in n.targets)]
    if len(found) != 1 or normalized(found[0]) != normalized(expected):
        raise ValueError("unsupported weak callback hold ABI")
    return '''"""The successful early weak scan counts each acquired callback hold.

Full-list fallback has one ordered stream; directory mode visits an
ordered stream for each candidate node. A present entry names the actual
_stands_for(wr) argument of a successful _queue_callback_hold; its sole
counted owner acquisition is py_incref and the caller increments the
returned queue count exactly once. Absent entries do not call that helper.

Exact eligibility, complete/finite ordered iterator traversals, live
owners, absence of integer overflow, the successful allocation path,
and the frame for weak metadata, diagnostics and raw directory operations
are explicit source correspondence premises. Failure returns -1 directly
and is outside the successful-count theorem.
"""
from __future__ import annotations

from dataclasses import dataclass
from pcc.proof.collector_batch import at
from pcc.proof.prelude import Cons, List, Maybe, Just, Nil, Nothing
from pcc.proof.runtime import Data, Fn, Nat, suc


class Queue(Data):
    pass


@dataclass(frozen=True)
class Queued(Queue):
    count: Nat
    counts: Fn[Nat,Nat]


def acquire(q: Queue,u: Nat) -> Queue:
    return Queued(suc(q.count),at(u,suc(q.counts(u)),q.counts))


def full_scan(q: Queue,rows: List[Maybe[Nat]]) -> Queue:
    match rows:
        case Nil():
            return q
        case Cons(Nothing(),rest):
            return full_scan(q,rest)
        case Cons(Just(u),rest):
            return full_scan(acquire(q,u),rest)


def directory_scan(q: Queue,rows: List[List[Maybe[Nat]]]) -> Queue:
    match rows:
        case Nil():
            return q
        case Cons(entries,rest):
            return directory_scan(full_scan(q,entries),rest)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
