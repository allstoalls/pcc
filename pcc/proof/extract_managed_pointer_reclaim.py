"""Source guard for the managed-index reclaim admission and leaf reader."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract_world, world_source, extract_managed_pointer_publication
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

RUNTIME = Path(extract_world.RUNTIME)
FINGERPRINTS = {
    "py_gc_backend.py": {
        "pcc_gc_reclaim_retired_index_tables": "d26dc92717d2859df9ad78807a3665cc637694410dac78b28270e47795350f1c",
        "pcc_gc_reclaim_retired_index_tables_if_alone": "f65e2f2fc6e9e72162bc1fb196f6c0b9315563c4f8d5f5ecd388440e0dfd8f5e",
    },
    "freestanding_gc_index_table.py": {
        "pcc_gc_index_reclaim_retired": "02f3d29427d7c39bc436cada0e7abf5a65ebff592671cbd5c2bafdd07858f325",
        "pcc_gc_index_py_seen": "944373cb7088d74cec68f18878d2806e6933817cebb7f83a815aec06acb31d8e",
        "pcc_gc_managed_pointer_index_seen": "0b614b50848743b619266eec2f8fec8b016debfaf8033cf6f049e9276f07611c",
        "pcc_gc_index_py_hash_ptr": "cb9de918b0b3e265742832a1135a557d0ff732b4f16e2cd4c6c0c58a919a2838",
    },
    "freestanding_thread_kernel_pthread.py": {
        "pcc_thread_world_lock_if_sole": "10f8e2818d7a24ae4ffe8e0bbd072a40b550b11e919ce8b53003a837353586b6",
        "pcc_thread_world_unlock": "539cb83d053d03d547c4919a66636772b3865e3a0c64c90786b74ce4a63eed91",
        "pcc_thread_owns_stopped_world": "a74c8b589560f4672fada704270d92e7b569df41a494cbd20f38aee931c6962d",
    },
}
EXTERNS = {
    "pcc_gc_index_reclaim_retired": "c_int64",
    "pcc_thread_world_lock_if_sole": "c_int64",
    "pcc_thread_owns_stopped_world": "c_int64",
    "pcc_thread_world_unlock": "c_void",
}


def translate(root=RUNTIME):
    root = Path(root)
    if extract_world.translate(str(root)) != Path(world_source.__file__).read_text():
        raise ValueError("world projection changed")
    extract_managed_pointer_publication.translate(root / "freestanding_gc_index_table.py")
    for filename, entries in FINGERPRINTS.items():
        tree = ast.parse((root / filename).read_text())
        validate_bindings(tree, {name: ("function", name) for name in entries})
        for name, digest in entries.items():
            if hashlib.sha256(normalized(function(tree, name)).encode()).hexdigest() != digest:
                raise ValueError("unsupported reclaim path: " + name)
        if filename == "py_gc_backend.py":
            validate_bindings(tree, {"extern": ("pcc.extern", "extern")})
            for name, result in EXTERNS.items():
                assignment = ast.parse(f'{name} = extern("{name}", (), {result})').body[0]
                owners = [node for node in tree.body if isinstance(node, ast.Assign)
                          and any(isinstance(t, ast.Name) and t.id == name for t in node.targets)]
                if len(owners) != 1 or normalized(owners[0]) != normalized(assignment):
                    raise ValueError("unsupported reclaim extern: " + name)
        if filename == "freestanding_gc_index_table.py":
            flags = [node for node in tree.body if isinstance(node, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == "__pcc_freestanding__" for t in node.targets)]
            if len(flags) != 1 or normalized(flags[0]) != normalized(ast.parse("__pcc_freestanding__ = True").body[0]):
                raise ValueError("reader must be freestanding")
            validate_bindings(tree, {
                **{n: ("pcc.unsafe", n) for n in (
                    "global_addr", "global_load_ptr", "global_store_ptr", "ptr_is_null", "ptr_diff", "null",
                    "atomic_load_i64", "int_to_ptr", "load_ptr", "load_i64", "free",
                    "logical_shift_right_i64", "wrapping_mul_i64",
                )},
                "c_abi_export": ("pcc.extern", "c_abi_export"),
            })
    # The sole exported raw reclaim routine must not acquire a new runtime caller.
    uses = []
    external_bindings = []
    for p in root.glob("*.py"):
        tree = ast.parse(p.read_text())
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "extern" and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and node.args[0].value == "pcc_gc_index_reclaim_retired"):
                external_bindings.append(p.name)
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                count = sum(isinstance(c, ast.Call) and isinstance(c.func, ast.Name)
                            and c.func.id == "pcc_gc_index_reclaim_retired" for c in ast.walk(node))
                if count:
                    uses.append((p.name, node.name, count))
    if uses != [("py_gc_backend.py", "pcc_gc_reclaim_retired_index_tables", 2)] or external_bindings != ["py_gc_backend.py"]:
        raise ValueError("unexpected production raw reclaim caller")
    return '''"""Reclaim admission translated from production source; generated by extract_managed_pointer_reclaim.

The sole path keeps the registration mutex through reclaim; the stopped
path admits only its owner. A denied path never detaches the retirement list.
The raw loop takes the head, clears the global and visits each finite retired
node, freeing its block and then the node. The source proof uses the existing
world protocol. The leaf reader and its hash have no implicit stop polls;
generated IR must independently validate their closed call graph.
Registration, mutex/atomic semantics, actual stopped-world admission (not
reentrant in a stop-in-progress), no parked or blocking reader, and valid
finite uniquely owned retired nodes remain explicit assumptions.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool, Data

class Grant(Data):
    pass

@dataclass(frozen=True)
class Denied(Grant):
    pass

@dataclass(frozen=True)
class SoleLock(Grant):
    pass

@dataclass(frozen=True)
class StoppedOwner(Grant):
    pass

def admit_reclaim(sole: Bool, owner: Bool) -> Grant:
    if sole:
        return SoleLock()
    if owner:
        return StoppedOwner()
    return Denied()

def frees_retired(grant: Grant) -> Bool:
    match grant:
        case Denied():
            return False
        case _:
            return True
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
