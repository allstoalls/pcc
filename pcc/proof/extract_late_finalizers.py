"""Source-bound retry and conservative retention of newly installed finalizers."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.proof.extract_primary_side_index import function

ROOT = Path(extract.RUNTIME)
FILES = {
    "freestanding_gc_backend0_collector.py": {
        "_recheck_batch_mode": "14155a130eae1b1236f45aa3dcca1f02b483d7cc720e62469f5aea0fe5fcd1a4",
        "_collect": "6bd99244e4bbbe4090f58fd312cecb1dc3368f45d44fcbde23ea56acd4cb3f64",
        "_settle_value_only_clear": "d462b5219ab869996fa7b7a766d6a11fabf3811bfd38815f0603c0bc7e95f641",
        "_pending_finalizer_index": "947276899ceee36d87236a25f4d94170a88566f5b55fe90423bf2e9fd160dae3",
        "_settle_late_finalizers": "86c54f385b7e6894c96a48fe0489de22a8cad32ba6bc6e4c4c27a0a1aa6626b3",
        "_maybe_finalize_unreachable": "ba575563acd486131170658d7f65579d97bf4190762124628eedb46c6a520b81",
        "_revalidate_callback_holds": "40a3339623dee6947efe14767441d20aa21d5dec2354390b9f4c05003dbfb43b",
        "_recheck_batch": "a251f1284cb1f16ee6a25e7e4b48a48871c1a948137e4fae4eb472ea85012b49",
    },
    "freestanding_gc_backend0_slots.py": {
        "pcc_gc_backend0_mark_reachable": "374c4294184fb0a9437b0f2eb2633de94831c8b74e81a1ee64ffba8ab3e891c9",
        "_in_collection": "a73a3b15525532321886a8fcf43f30de74c45417702e0cc6935238642d1d7330",
        "pcc_gc_backend0_mark_slot": "ff5bbbb1958e2d0edf7d0bd2a02cce8b12d4c38f38b3221ece0541711dbbac83",
    },
    "py_dunder.py": {
        "py_user_del_pending": "fc69c9e924c52b08f5677104c4ca798f5e643852a813e32fdf72f9f2a44da9a8",
        "py_user_del_dispatch": "9269cc2d014ee6691fd3715c4245a80c0370adababa44c6f5909c9512a21660b",
    },
    "py_gen.py": {
        "py_gen_finalize_pending": "08da348fb2b31d6bd1addda3e8f8de178f5c513dc3dd428116a80f2bbb294d8f",
        "_gen_finalize_mode": "fdaad058d8e21aa442fda3e2322d0fdc8394a8c429bbc65560f803b35b551a57",
    },
    "py_capi_object_runtime.py": {
        "pcc_capi_cext_finalize_pending": "5fb4e63e57c0a1628f0ebf5590dbda8dd7627905c54fc09e0262a119124bfb51",
        "pcc_capi_finalize_cext_object": "79eb79d2c6c457483ae1dcb6455471b2d3c32ad0eb51b85f1a5cbf3dd8cd11a1",
    },
}


def translate(root=ROOT):
    root = Path(root)
    for file, hashes in FILES.items():
        tree = ast.parse((root/file).read_text())
        validate_bindings(tree, {name: ("function", name) for name in hashes})
        for name, wanted in hashes.items():
            if hashlib.sha256(normalized(function(tree, name)).encode()).hexdigest() != wanted:
                raise ValueError("unsupported late-finalizer source: " + name)
    # Bind the concrete scanner's index/limit arithmetic, the two loops,
    # and exact selected-record and lease operations, not their names alone.
    tree = ast.parse((root/"freestanding_gc_backend0_collector.py").read_text())
    for name, value in {
        "_SUBSET_REACHABLE": "1",
        "_CALLBACK_RECORD_BYTES": "16",
        "py_user_del_pending": 'extern("py_user_del_pending", (c_ptr,), c_int64)',
        "pcc_capi_cext_finalize_pending": 'extern("pcc_capi_cext_finalize_pending", (c_ptr,), c_int64)',
        "pcc_gc_backend0_mark_reachable": 'extern("pcc_gc_backend0_mark_reachable", (c_ptr,), c_void)',
        "pcc_platform_abort": 'extern("pcc_platform_abort", (), c_void)',
    }.items():
        expected = normalized(ast.parse(name + " = " + value).body[0])
        bindings = [s for s in tree.body if isinstance(s, (ast.Assign, ast.AnnAssign))
                    and any(isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and n.id == name for n in ast.walk(s))]
        if len(bindings) != 1 or normalized(bindings[0]) != expected:
            raise ValueError("unsupported late-finalizer binding: " + name)
    retry = function(tree, "_settle_late_finalizers")
    loops = [s for s in retry.body if isinstance(s, ast.While)]
    if len(loops) != 2 or ast.unparse(loops[0].test) != "index < count and attempts < count" or ast.unparse(loops[1].test) != "index < count":
        raise ValueError("changed retry bounds")
    return '''"""Actual finalizer resettlement: bounded retries, then stopped retention.

The pending predicate projects the current validated row: a live node,
unmarked and with a pending Python/generator or C-extension finalizer.
The scanner tests successive row indices, stopping on the first such row,
or returns count. The first retry scan starts at zero. At most count
retries are admitted, incrementing attempts once each. In each retry
the chosen owned record (one record, not its borrowed node) supplies the
object; scope is closed, all depth tokens released, user dispatch runs,
tokens restored, scope reopened, every hold revalidated and batch reachability
recomputed. The next scan starts at zero on the new verdict.

If a retry cannot finish (including a concurrent change to the class),
the stopped fallback visits pending rows in increasing order: mark its
whole graph and fail-stop if the selected row did not become marked; the
next search starts at index+1. Marking is monotone and valid graph
reachability is the existing mark proof premise; no mutator can change
pending predicates while stopped. Equivalence to one forward scan follows
from the first-match/skipped-prefix theorems. The finite retry counter
bounds windows, not arbitrary user callback wall time.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Fn, Nat


def search(p: Fn[Nat,Bool],start: Nat,left: Nat) -> Nat:
    match left:
        case 0:
            return start
        case _:
            return start if p(start) else search(p,start+1,left-1)


def retry_allowed(index: Nat,count: Nat,attempts: Nat) -> Bool:
    return index < count and attempts < count


def retry_count(index: Nat,count: Nat,attempts: Nat) -> Nat:
    return attempts+1 if retry_allowed(index,count,attempts) else attempts


def fallback_next(index: Nat) -> Nat:
    return index+1


def retain_scan(p: Fn[Nat,Bool],mark: Fn[Fn[Nat,Bool],Nat,Nat,Bool],
        start: Nat,left: Nat) -> Fn[Nat,Bool]:
    match left:
        case 0:
            return p
        case _:
            return retain_scan(mark(p)(start) if p(start) else p,mark,start+1,left-1)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
