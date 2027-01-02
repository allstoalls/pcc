"""Selected actual successful weak creation in/out of the open window.

The real `_weakref_create` chooses `_link_late` on a nonzero window
counter, otherwise `_link_main`; both insert at their own list head.
The actual current `py_weakref_call` assigns `resolved = target` before
its only conditional call to `_retarget_weak`. Thus this currently
nonmoving path has no effective retarget. This does not model a future
moving remap or arbitrary foreign target writes. Raw allocation, list
geometry, all other field writes and callback ownership are separate.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,nonneg
from pcc.proof.memory import Ptr,Memory,same_ptr
from pcc.proof.late_weakref_source import late_scan
from pcc.proof.runtime import Fn


def early_target_scan(m:Memory,rows:list[Nat],hit:Fn[Nat,Bool])->Memory:
    # The admitted completed main/bucket target-clear stream has the
    # same actual target@16 NULL store as the late scan.
    return late_scan(m,rows,hit)


def new_main(rows:list[Nat],wr:Nat,windows:Int)->list[Nat]:
    return rows if not windows==nonneg(0) else [wr,*rows]


def new_late(rows:list[Nat],wr:Nat,windows:Int)->list[Nat]:
    return [wr,*rows] if not windows==nonneg(0) else rows


def call_retargets(target:Ptr)->Bool:return not same_ptr(target,target)
