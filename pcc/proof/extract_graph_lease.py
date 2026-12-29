"""Bind packed graph-lock/no-park transitions to their actual source."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT = Path(extract.RUNTIME)
KERNEL = {
    "pcc_thread_graph_lock_acquire_for": "7f4d005e07ed0bd2fea18ed243c91f1be9fc39090dcf58ef94ff4ed84838b302",
    "pcc_thread_graph_lock_release": "955efcba42291f1c6c53c9bde2f66cfb597638829d1ce96975a61670f3c01bbf",
    "pcc_thread_no_park_enter": "35e9605db76669de6f1a20fada2775786e8a4e54518df79cfec95ed9a1600224",
    "pcc_thread_no_park_exit": "d1b5eb6257b065d59f893de953cb1b0767921280aaa932223a05f2f68dfad6c3",
    "pcc_thread_no_park_depth": "17a2b588b3be199268197c9879ddc44797e788bf61188d1e42ea59776a51da60",
    "pcc_thread_graph_lock_depth": "73ebd6c3cde4fb2debc3ad9feda855dfd5f6bd44babc797d793c32e0c2960f63",
    "_graph_wait_acquire": "55f81a5ca5691a290a86d3d8018b84cafa876c8a73b5f6844cd75286090401ed",
    "_graph_wait_release": "820742df868d88edba78f9d3d0d80fce13851c981c35c7af1bd897c4b7e0da67",
    "_suspend_permitted": "3daf67dffc513af1a5728552e8ff51f63512309500968e2342ab461cd75ed43d",
    "pcc_thread_safepoint": "e61cf07bfc899ece9ccfb69790cf79bfff1c3dfcceae0134e33945931f8bcff2",
    "pcc_thread_safepoint_gate": "5ea8201e6095e8ea67ff439e1d46c3c5e55fd8ece38aab877a229c839d9ee3f8",
}
SUBSTRATE = {
    "pcc_py_gc_minor_graph_lock": "e9ad513627885e7b5f052cf08e4fb24c3c264d3b5281f4d7ae196175dec00fc8",
    "pcc_py_gc_minor_graph_unlock": "7982b49cd6b55ca67fe077ab5613f84103673fc73dc798a7f68ae028c5035f16",
}


def translate(root=ROOT):
    for filename, hashes in (("freestanding_thread_kernel_pthread.py", KERNEL),
                             ("freestanding_runtime_high_substrate.py", SUBSTRATE)):
        tree = ast.parse((Path(root) / filename).read_text())
        validate_bindings(tree, {n: ("function", n) for n in hashes})
        for name, wanted in hashes.items():
            if hashlib.sha256(normalized(function(tree, name)).encode()).hexdigest() != wanted:
                raise ValueError("unsupported graph lease source: " + name)
    return '''"""Actual packed graph/no-park field project and successful updates.

The no-park field is the low 24 bits; graph nesting occupies the next
24. These source masks project into quotient/remainder over a positive
word (compiler bitfield semantics). Successful direct acquisition adds
both fields; queued acquisition already entered no-park, and increments
only graph depth. Nested acquisition/release changes just graph depth.
Outermost unlock physically releases or hands off first, then exits
no-park, including the deferred-tripwire wrapper path. Saturated depths
abort; high state bits, registration/queue ownership and caller lease
discipline remain separately witnessed.
"""
from __future__ import annotations

from pcc.proof.runtime import Nat, Bool
from pcc.proof.prelude import monus


def radix() -> Nat:
    return 16777216


def park_mask() -> Nat:
    return 16777215


def graph_mask() -> Nat:
    return 281474959933440


def park_depth(word: Nat) -> Nat:
    return word % radix()


def graph_depth(word: Nat) -> Nat:
    return (word // radix()) % radix()


def direct_acquire(word: Nat) -> Nat:
    return word + 16777217


def nested_acquire(word: Nat) -> Nat:
    return word + 16777216


def enter_no_park(word: Nat) -> Nat:
    return word + 1


def leave_graph(word: Nat) -> Nat:
    return monus(word,16777216)


def leave_no_park(word: Nat) -> Nat:
    return monus(word,1)


def may_poll(word: Nat) -> Bool:
    return park_depth(word)==0


def may_suspend(word: Nat,scheduler_locked: Bool,blocking: Bool) -> Bool:
    return may_poll(word) and (not scheduler_locked and not blocking)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
