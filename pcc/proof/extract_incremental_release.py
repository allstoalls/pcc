"""Bind the incremental collector's actual last-owner publication and drain."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.proof.extract_primary_side_index import function

ROOT=Path(extract.RUNTIME)
FILES={
    "freestanding_gc_backend0_incremental.py":{
        "_queue_release":"c9e22b640c5c4c57a6d76632bde92bcd4233e5937ef20ca2ed5cced60c31d16e",
        "_release":"ca93639bde3490faf84901e68b7c360fa0634a33696338b1ebefa11c8467a095",
        "pcc_gc_backend0_full_drain_releases":"62dc9f743586484e71aa8402afd32a40cec06db2f83c02b55d57a0567032cb59",
        "_hold":"f017e092436cc69c2d2e64e9f9f7d428017d5be05ca4970cafd63f3f4826636e",
        "_scan":"53f4cf5795c6182fee0af19adbe1ca20cec3fd9ce024f0c1029f79519cc1c82c",
        "_scan_requires_stop":"6c2d8982e313da34ea4bdfe3cc73271c625520dd12c6b2e1de1f7efb41740162",
        "_concurrent_batch":"977104aa55c4fd4a51cd7d471a40cdcb68b3db9e79b05dd6a1bf008545c6563b",
        "pcc_gc_backend0_worker_shutdown":"b5875226f9dc9c02ce33016c2091bce64c0a689afd8553a868e01f570e3a117f",
    },
    "py_obj.py":{
        "_gc_maybe_auto_collect":"584dd8329684db425b9ac794ff5662811ddab1be7fa5688adea4b46570a716b2",
    },
    "freestanding_runtime_high_substrate.py":{
        "pcc_py_gc_minor_graph_lock_depth":"7d3e9e37d32f9610f15091056c2a916e19e1ce581ad602549f2e311adda92906",
        "pcc_py_gc_minor_graph_lock":"e9ad513627885e7b5f052cf08e4fb24c3c264d3b5281f4d7ae196175dec00fc8",
        "pcc_py_gc_minor_graph_unlock":"7982b49cd6b55ca67fe077ab5613f84103673fc73dc798a7f68ae028c5035f16",
    },
    "freestanding_thread_kernel_pthread.py":{
        "pcc_thread_no_park_depth":"17a2b588b3be199268197c9879ddc44797e788bf61188d1e42ea59776a51da60",
        "pcc_thread_graph_lock_depth":"73ebd6c3cde4fb2debc3ad9feda855dfd5f6bd44babc797d793c32e0c2960f63",
        "pcc_thread_owns_stopped_world":"a74c8b589560f4672fada704270d92e7b569df41a494cbd20f38aee931c6962d",
    },
}


def translate(root=ROOT):
    root=Path(root)
    for file, hashes in FILES.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{name:("function",name) for name in hashes})
        for name,wanted in hashes.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
                raise ValueError("unsupported incremental release source: "+name)
    tree=ast.parse((root/"freestanding_gc_backend0_incremental.py").read_text())
    for name,sig in {
        "pcc_thread_no_park_depth":"(), c_int64",
        "pcc_py_gc_minor_graph_lock_depth":"(), c_int64",
        "pcc_thread_owns_stopped_world":"(), c_int64",
        "pcc_platform_abort":"(), c_void",
        "py_decref":"(c_ptr,), c_void",
    }.items():
        expected=normalized(ast.parse(f"{name} = extern({name!r}, {sig})").body[0])
        bindings=[s for s in tree.body if isinstance(s,(ast.Assign,ast.AnnAssign))
                  and any(isinstance(n,ast.Name) and isinstance(n.ctx,ast.Store) and n.id==name for n in ast.walk(s))]
        if len(bindings)!=1 or normalized(bindings[0])!=expected:
            raise ValueError("unsupported incremental release ABI: "+name)
    census=set()
    for path in root.glob("*.py"):
        for fn in ast.parse(path.read_text()).body:
            if isinstance(fn,ast.FunctionDef) and any(isinstance(n,ast.Constant) and n.value=="pcc_gc_full_release_head" for n in ast.walk(fn)):
                census.add((path.name,fn.name))
    if census!={
        ("freestanding_gc_backend0_incremental.py","_queue_release"),
        ("freestanding_gc_backend0_incremental.py","pcc_gc_backend0_full_drain_releases"),
        ("py_obj.py","_gc_maybe_auto_collect"),
    }:
        raise ValueError("unexpected release head access")
    state=ast.parse((root/"freestanding_gc_state.py").read_text())
    expected=normalized(ast.parse('define_global_i64("pcc_gc_full_release_head", 0)').body[0])
    if sum(normalized(s)==expected for s in state.body)!=1:
        raise ValueError("changed release head initial state")
    return '''"""Actual incremental release head ownership projection.

The concurrent scanner's positive counted hold is returned by CAS when
count>1, or, at count==1, transferred unchanged into a private 16-byte
record. Count<=0 and failed allocation fail-stop without user dispatch.
The producer initializes the record's object word and refreshes its
next word before each acq_rel CAS; only CAS success publishes it.
It never dereferences the observed head, so reuse of an address
between attempts cannot create a dangling next pointer on success:
the pointer then denotes the *current* published head. Record allocation
must be fresh/disjoint from all live/private records.

The sole detacher first checks all three actual local lease predicates;
when blocked, it preserves the head and re-requests a gate (atomic OR,
without clearing other pending bits). Only the unlocked path atomically
exchanges the head with zero, obtains its exclusive private chain,
loads the next pointer before running decref, and frees each record
once. Other producers publish only to the shared head, never modify
detached records. The gate reader does not mutate the head. Shutdown
calls this same checked detacher after releasing its lifecycle gate.
Queue transitions abstract atomic linearization; successful malloc,
legitimate counted owners, platform atomic memory order and exact
thread depth contracts are required. The number of failed CAS attempts
and eventual user callback completion are not bounded here.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat
from pcc.proof.lists import append


def blocked(park: Nat,graph: Nat,world: Nat) -> Bool:
    return park!=0 or graph!=0 or world!=0


def publish(head: list[Nat],owner: Nat,success: Bool) -> list[Nat]:
    return [owner,*head] if success else head


def shared_after_detach(head: list[Nat],park: Nat,graph: Nat,world: Nat) -> list[Nat]:
    return head if blocked(park,graph,world) else []


def detached_after(head: list[Nat],private: list[Nat],park: Nat,graph: Nat,world: Nat) -> list[Nat]:
    return private if blocked(park,graph,world) else append(head,private)


def returned_after_one(owner: Nat,returned: list[Nat]) -> list[Nat]:
    return [owner,*returned]
'''


if __name__=="__main__":
    sys.stdout.write(translate())
