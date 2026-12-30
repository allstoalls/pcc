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
    "freestanding_gc_cycle_incremental.py":{
        "_queue_release":"b1d6e424023aadd55ca818340d44960431910c7e2b6c2bfdd6bf1c5c8580613e",
        "_release":"c3f577513dc14e7decc6ff96ab4739ea857361c513d763b4c80def1968e6fa75",
        "pcc_gc_cycle_full_drain_releases":"784114914cc1748a11f70d12ba80381d5cfb2e8bf4339cb55ca4a0355b3424d0",
        "_hold":"8b10767435d65b07d06988209fd92af542a7edb7d5162e1fa55f86b27809df8f",
        "_scan":"5bf92a8d1f36f5df6e9205c9d17794205765650f13859addef21983237311304",
        "_scan_requires_stop":"d9a4516e1caccdafa6a9bf01dabe2bc35cc3f850d9255eca010e8a26868102bf",
        "_concurrent_batch":"b36a7193dcc00302fd72851956bc310fe27e586a5c3ab25dbebdc29b522795d2",
        "pcc_gc_cycle_worker_shutdown":"11ff4c5dd0b8aa3815f22fffb80ea549e0c6d26eec057eff10ec6633c1a9dca7",
    },
    "py_obj.py":{
        "_gc_maybe_auto_collect":"0a233ebea4f054e447ceb858feeb8dcd13e7df63d2cac86666450e9c0b477a96",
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
    tree=ast.parse((root/"freestanding_gc_cycle_incremental.py").read_text())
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
        ("freestanding_gc_cycle_incremental.py","_queue_release"),
        ("freestanding_gc_cycle_incremental.py","pcc_gc_cycle_full_drain_releases"),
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
