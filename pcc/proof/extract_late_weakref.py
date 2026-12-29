"""Bind the late weak-target stores and auxiliary phase calls to runtime source."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.proof import extract

ROOT = Path(extract.RUNTIME)
FINGERPRINTS = {
    "_clear_gc0_late_targets": "6686ec10f78145075376d4a287b180effa5b9bfa56db9ca064e47e4fcf1447bb",
    "py_weakref_clear_gc0_candidates_open": "7a43338d4aa5a7fb8b888657667c76f28a92a1951525e6e8701987beca57fc1a",
    "py_weakref_clear_gc0_candidates": "9528e30a66799e3734005d90f8289349212e1b21d4b95f9f06b75ceca7f338d6",
    "_restore_late_refs": "03a244bee8f4603886eaa92a5064103ed91be8f9b380049bdce96caa92650a14",
    "_close_late_window": "813628897ba5ad492ff475f23727f399bad4098ed60fbd6a5213af29836940f7",
    "_invalidate_layer_snapshot": "4c5300a13a529c38d9aff3d3d53d8fd286988521ea0083f78d426fb6d6796d2b",
    "_target_directory_link_locked": "4569ee6c8a55135433815da52ef3cf503d197db4fbad04d28050ade20211e22d",
}
CANDIDATE = "4a2601ecb0f236dd3451f365689a415c0c626be300a49ca2d33bf3626d019fcc"


def verify_body(tree, name, digest):
    if hashlib.sha256(normalized(function(tree, name)).encode()).hexdigest() != digest:
        raise ValueError("unsupported late weak source: " + name)


def constant(tree, name, value):
    found = [n for n in tree.body if isinstance(n, ast.Assign) and
             any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
    expected = ast.parse(f"{name} = {value}").body[0]
    if len(found) != 1 or normalized(found[0]) != normalized(expected):
        raise ValueError("unsupported weak layout: " + name)


def translate(weak=ROOT / "py_weakref.py", collector=ROOT / "freestanding_gc_backend0_collector.py"):
    tree = ast.parse(Path(weak).read_text())
    validate_bindings(tree, {
        **{n: ("function", n) for n in FINGERPRINTS},
        **{n: ("pcc.unsafe", n) for n in ("null", "load_ptr", "store_ptr", "load_i32", "store_i32",
                                         "global_load_ptr", "global_store_ptr", "global_addr",
                                         "ptr_is_null", "is_tagged_int", "malloc", "free")},
        **{n: ("other", n) for n in ("_WEAKREF_TARGET", "_WEAKREF_PREV", "_WEAKREF_NEXT",
                                    "pcc_gc_backend0_is_weak_candidate", "pcc_thread_owns_stopped_world",
                                    "pcc_diagnostics_runtime_log_event_code")},
        **{n: ("pcc.extern", n) for n in ("extern", "c_abi_export", "c_ptr", "c_int32", "c_int64", "c_void")},
    })
    for name, digest in FINGERPRINTS.items():
        verify_body(tree, name, digest)
    for name, value in (("_WEAKREF_TARGET", 16), ("_WEAKREF_PREV", 32), ("_WEAKREF_NEXT", 40)):
        constant(tree, name, value)
    for name, signature in (("pcc_gc_backend0_is_weak_candidate", "(c_ptr,), c_int64"),
                            ("pcc_thread_owns_stopped_world", "(), c_int64"),
                            ("pcc_diagnostics_runtime_log_event_code",
                             "(c_int32, c_int32, c_int64, c_int64, c_ptr), c_void")):
        expected = ast.parse(f'{name} = extern("{name}", {signature})').body[0]
        found = [n for n in tree.body if isinstance(n, ast.Assign) and
                 any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
        if len(found) != 1 or normalized(found[0]) != normalized(expected):
            raise ValueError("unsupported weak binding: " + name)
    other = ast.parse(Path(collector).read_text())
    validate_bindings(other, {
        "pcc_gc_backend0_is_weak_candidate": ("function", "pcc_gc_backend0_is_weak_candidate"),
        **{n: ("pcc.unsafe", n) for n in ("ptr_is_null", "is_tagged_int", "load_i32",
                                         "load_ptr", "global_addr", "ptr_eq")},
        **{n: ("pcc.extern", n) for n in ("extern", "c_abi_export", "c_ptr")},
        "_COLLECTOR_WEAK_CANDIDATE": ("other", "_COLLECTOR_WEAK_CANDIDATE"),
        "py_gc_index_find": ("other", "py_gc_index_find"),
    })
    verify_body(other, "pcc_gc_backend0_is_weak_candidate", CANDIDATE)
    constant(other, "_COLLECTOR_WEAK_CANDIDATE", 16)
    expected = ast.parse('py_gc_index_find = extern("py_gc_index_find", (c_ptr,), c_ptr)').body[0]
    found = [n for n in other.body if isinstance(n, ast.Assign) and
             any(isinstance(t, ast.Name) and t.id == "py_gc_index_find" for t in n.targets)]
    if len(found) != 1 or normalized(found[0]) != normalized(expected):
        raise ValueError("unsupported weak candidate index binding")
    return '''"""Successful stopped-world late weak-clear target-store projection.

The stable late chain supplies each visited weakref and the actual candidate
predicate result (nonnull, untagged, collecting, matching indexed node owner,
weak-candidate bit). Each affirmative result clears only target @16.
The diagnostic hook, directory restore, raw allocation/hash operations and
window close are phase interfaces. Their memory frame and the chain's
identity/termination, live weakref cells and predicate correctness remain
explicit premises. This is not a proof of those opaque callees.
"""
from __future__ import annotations

from pcc.proof.memory import At, Cell, Link, Memory, Null, put
from pcc.proof.runtime import Bool, Fn, Nat

def clear_target(m: Memory, wr: Nat, hit: Bool) -> Memory:
    return put(m,At(wr,0),16,Link(Null())) if hit else m

def late_scan(m: Memory, rows: list[Nat], hit: Fn[Nat,Bool]) -> Memory:
    match rows:
        case []:
            return m
        case [wr,*rest]:
            return late_scan(clear_target(m,wr,hit(wr)),rest,hit)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
