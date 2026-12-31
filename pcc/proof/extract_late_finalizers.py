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
    "freestanding_gc_cycle_collector.py": {
        "_recheck_batch_mode": "2f81ae79655399d52c79fe5af9807166fcb27600495cad06edcf1abcdc2acddb",
        "_collect": "8e804b69b2c7d7ee9c52a3138eb42d2fea6df9b16d591fc69f3f74cdf7634bf8",
        "_settle_value_only_clear": "277f448f9c22c9a936891ae7696a349c0075af234418aeaa6ea4c0b95c15da8e",
        "_pending_finalizer_index": "3c81071f15f8e8afa41c6fd234b3247bc4f8b20d583ff33edae42a1daec84341",
        "_settle_late_finalizers": "cdac96c5c9c1fd45c5670782e2461dc7e6a6834473570033c1484b079b37cd71",
        "_maybe_finalize_unreachable": "3a24ea252400a56b9d9f2218a267898e02cfcb0dce30a1482d1331674f6c7851",
        "_revalidate_callback_holds": "ef2072c8fc2b3421a1e999df54c4e4ee2418e1d92116fe51a82f28066ef7d948",
        "_recheck_batch": "4e021fd845acea30a02caa8cf9d54a8ebda7f60b4417578f67f7cdd1855cc129",
    },
    "freestanding_gc_cycle_slots.py": {
        "pcc_gc_cycle_mark_reachable": "7cbd12df386ed8a00b42d18b63aa68eba9c6c5b5817c8520a43d0d7e96e587af",
        "_in_collection": "d71c1db39c554f67b1a8c085d0874b36b832035c37e1479e4aa915731e42baae",
        "pcc_gc_cycle_mark_slot": "77143f487bd11050f1f6b6e1ef380f0b17f4bec6fc55f99895644c4cf95b8fba",
    },
    "py_dunder.py": {
        "py_user_del_pending": "acbe80115b964243e947d8a6832a8ea9e2821d292d0886056a27a42d4d5b46fa",
        "py_user_del_dispatch": "e27bd5f85dfb792ecb6f25d3eab08cac4ea19366aed210098cc91835fd3d7796",
    },
    "py_gen.py": {
        "py_gen_finalize_pending": "08da348fb2b31d6bd1addda3e8f8de178f5c513dc3dd428116a80f2bbb294d8f",
        "_gen_finalize_mode": "fdaad058d8e21aa442fda3e2322d0fdc8394a8c429bbc65560f803b35b551a57",
    },
    "py_file.py": {
        "py_file_finalize_pending": "dc9b0fbe76e8d7880adc9680f5a7a016f29a76fda384d9298976ea48e13258c5",
        "py_file_finalize": "2ae498678ae12958ed8177ef81d8151ac272c3d9ff7928d3d099c6feaff76081",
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
    tree = ast.parse((root/"freestanding_gc_cycle_collector.py").read_text())
    for name, value in {
        "_SUBSET_REACHABLE": "1",
        "_CALLBACK_RECORD_BYTES": "16",
        "py_user_del_pending": 'extern("py_user_del_pending", (c_ptr,), c_int64)',
        "pcc_capi_cext_finalize_pending": 'extern("pcc_capi_cext_finalize_pending", (c_ptr,), c_int64)',
        "pcc_gc_cycle_mark_reachable": 'extern("pcc_gc_cycle_mark_reachable", (c_ptr,), c_void)',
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
unmarked and with a pending finalizer: a class's, a suspended generator's,
an open file's or a C extension's.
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
