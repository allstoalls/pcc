"""Bind the actual recursive table-depth transfer at callback boundaries."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof import extract_collector_finalization_schedule as schedule
from pcc.proof import extract_lock_handoff as locks
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT = Path(extract.RUNTIME)
HASHES = {
    "pcc_gc_default_table_release_held": "5190a063c67f1f67cb8f0d936ffe950f808f07761f84067dc532df3e4122448a",
    "pcc_gc_default_table_reacquire_held": "3cfcfdb02d05101330109d25a58bb38c782b1bfd62b315af5041cabea8235f66",
}


WORLD = {
    "pcc_thread_world_release_held": "5024c78d5a328f0deded7b3ff169bcd223078494d33e58cafff5df8f42c26220",
    "pcc_thread_world_reacquire_held": "45d92fee916b47d81084b910830aeeba6077ef5896616bfae65c66c719163ad3",
    "_stop_until_held": "0d444a4170854499574577b3ffdea79c868537177e6483f8411cd431f92f1fff",
    "pcc_thread_world_stop_epoch_held": "7be25b6d79285f382894a71a49df5a6789351dde016265ef63fa4e6d653505f0",
    "pcc_stop_the_world": "0b4559899a06dcb42c7083f94d55a7a6b73fb9dce6c24eff46a227fd3248fb8a",
    "pcc_resume_world": "c1a58014b559ea86dade7adc9aa2fe7fc0cc5966490a46e6dfb7b1a18e4a3983",
}


def every_release_is_restored(tree):
    """Each function of the collector restores exactly the depths it saved."""
    for f in (n for n in tree.body if isinstance(n, ast.FunctionDef)):
        for lock in ("pcc_gc_default_table", "pcc_thread_world"):
            saved, restored = [], []
            for node in ast.walk(f):
                if isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(node.value, ast.Call) \
                        and ast.unparse(node.value) == lock + "_release_held()":
                    saved.append(ast.unparse(node.target if isinstance(node, ast.AnnAssign) else node.targets[0]))
                elif isinstance(node, ast.Call) and ast.unparse(node.func) == lock + "_reacquire_held":
                    restored.append(", ".join(ast.unparse(argument) for argument in node.args))
            if sorted(saved) != sorted(restored):
                raise ValueError(f"unbalanced callback depth in {f.name}: {lock} saves {saved}, restores {restored}")


def translate(root=ROOT):
    root = Path(root)
    locks.translate(root)
    tree = ast.parse((root / "freestanding_gc_tracking.py").read_text())
    validate_bindings(tree, {n: ("function", n) for n in HASHES})
    for name, wanted in HASHES.items():
        f = function(tree, name)
        if hashlib.sha256(normalized(f).encode()).hexdigest() != wanted:
            raise ValueError("unsupported table callback handoff: " + name)
        if [ast.unparse(d) for d in f.decorator_list] != [f"c_abi_export('{name}')"]:
            raise ValueError("changed table handoff export: " + name)
    kernel = ast.parse((root / "freestanding_thread_kernel_pthread.py").read_text())
    validate_bindings(kernel, {n: ("function", n) for n in WORLD})
    for name, wanted in WORLD.items():
        if hashlib.sha256(normalized(function(kernel, name)).encode()).hexdigest() != wanted:
            raise ValueError("unsupported world callback handoff: " + name)
    offsets = [s.value for s in kernel.body if isinstance(s, ast.AnnAssign)
               and isinstance(s.target, ast.Name) and s.target.id == "_THREAD_RELEASED_DEPTH"]
    if len(offsets) != 1 or not isinstance(offsets[0], ast.Constant) or offsets[0].value != 232:
        raise ValueError("changed released-world record field")
    every_release_is_restored(ast.parse((root / "freestanding_gc_backend0_collector.py").read_text()))
    # Verify both the unique all-depth operations and their exact input token
    # are projected inside the actual callback schedule.
    schedule.translate(root / "freestanding_gc_backend0_collector.py")
    return '''"""Actual finite table-depth unlock/reacquire loop projections.

The acquired table depth is read once under owner identity; the source loops
released < depth and acquired < depth each count one successful physical or
nested operation, returning/consuming exactly the saved depth. All table
locks present on entry are removed before the world is resumed and restored
only after reacquiring the world. A released depth of zero is not a lock.
An already owned table on reacquisition aborts rather than silently double
counting a callback's unbalanced ownership. The actual world functions have
the same finite successful depth loops; resume decrements a nested depth
and clears the last stop, stop creates the first and nests subsequent
successful stops. The thread record's released-depth word adds the saved
depth before release and subtracts precisely that token on restoration.
World admission, CAS exclusivity and eventual success are separate premises.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.prelude import monus
from pcc.proof.lock_handoff_source import table_acquire_depth, table_release_depth


def unlock_steps(remaining: Nat,depth: Nat) -> Nat:
    match remaining:
        case 0:
            return depth
        case _:
            return unlock_steps(remaining-1,table_release_depth(depth))


def lock_steps(remaining: Nat,depth: Nat) -> Nat:
    match remaining:
        case 0:
            return depth
        case _:
            return lock_steps(remaining-1,table_acquire_depth(depth))


def world_release_steps(remaining: Nat,depth: Nat) -> Nat:
    match remaining:
        case 0:
            return depth
        case _:
            return world_release_steps(remaining-1,monus(depth,1))


def world_stop_steps(remaining: Nat,depth: Nat) -> Nat:
    match remaining:
        case 0:
            return depth
        case _:
            return world_stop_steps(remaining-1,depth+1)


def note_world_released(old: Nat,token: Nat) -> Nat:
    return old+token


def note_world_restored(old: Nat,token: Nat) -> Nat:
    return monus(old,token)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
