"""Read the actual bounded/concurrent full collector's callback admission."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT = Path(extract.RUNTIME)
FILES = {
    "freestanding_gc_cycle_incremental.py": {
        "_stop": "c4f79411f619abf9a4bb981ec7948c9d967d1faa238df7de3a764ced104cb991",
        "_concurrent_batch": "b36a7193dcc00302fd72851956bc310fe27e586a5c3ab25dbebdc29b522795d2",
        "pcc_gc_cycle_full_begin": "c68f983d6e42620cc03922dc0a5512fcaec036050fce3e1bda0c1d96ca805be4",
        "pcc_gc_cycle_full_step": "71540ca6709ef4a36b2ef1ab56e67e3ebf639ac567e778e6958e35474171da79",
        "pcc_gc_cycle_full_worker_main": "82cc9a707accce10c91388219d4c1945acdda56043b0c4f266e8b88aa8cd38db",
    },
    "freestanding_runtime_high_substrate.py": {
        "pcc_py_gc_minor_graph_lock": "e9ad513627885e7b5f052cf08e4fb24c3c264d3b5281f4d7ae196175dec00fc8",
        "pcc_py_gc_minor_graph_unlock": "7982b49cd6b55ca67fe077ab5613f84103673fc73dc798a7f68ae028c5035f16",
    },
    "freestanding_thread_kernel_pthread.py": {
        "pcc_thread_graph_lock_acquire_for": "7f4d005e07ed0bd2fea18ed243c91f1be9fc39090dcf58ef94ff4ed84838b302",
        "pcc_thread_graph_lock_release": "955efcba42291f1c6c53c9bde2f66cfb597638829d1ce96975a61670f3c01bbf",
        "pcc_thread_safepoint": "e61cf07bfc899ece9ccfb69790cf79bfff1c3dfcceae0134e33945931f8bcff2",
    },
}


def translate(root=ROOT):
    for file, hashes in FILES.items():
        tree = ast.parse((Path(root) / file).read_text())
        validate_bindings(tree, {n: ("function", n) for n in hashes})
        for name, expected in hashes.items():
            if hashlib.sha256(normalized(function(tree, name)).encode()).hexdigest() != expected:
                raise ValueError("unsupported collection admission source: " + name)
        if file == "freestanding_gc_cycle_incremental.py":
            callers = []
            for node in tree.body:
                if isinstance(node, ast.FunctionDef):
                    for child in ast.walk(node):
                        if isinstance(child, ast.Call) and isinstance(child.func, ast.Name) and child.func.id in ("_start", "_advance"):
                            callers.append((node.name, child.func.id))
            if sorted(callers) != sorted([("_stop", "_start"), ("_stop", "_advance"), ("_concurrent_batch", "_advance")]):
                raise ValueError("full collection entry bypasses admission")
    return '''"""Actual incremental/full collector admission guard projection.

The stopped entry reads collecting/materialized after the stop, and
the concurrent entry reads them inside its graph lock. Only those
entries call the internal start/advance bodies in the runtime module.
The phase-active, demote and awaits-verdict values reflect actual reads.
Successful registration, no-park ownership, memory visibility, and the
runtime world-stop theorem's state correspondence are explicit premises.
Raw internal C ABI calls bypassing the official entry contract are not
certified.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool


def may_start(collecting: Bool,materialized: Bool,begin: Bool,active: Bool) -> Bool:
    return not (collecting or materialized) and (begin and not active)


def may_stop_advance(collecting: Bool,materialized: Bool,begin: Bool,active: Bool) -> Bool:
    return not (collecting or materialized) and (not begin and active)


def may_concurrent_advance(collecting: Bool,materialized: Bool,active: Bool,demote: Bool,awaits: Bool) -> Bool:
    return active and (not collecting and (not materialized and (not demote or not awaits)))
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
