"""Generated admission fold for all four literal pools.

The Boolean list is the actual signed-negative registration result for
each literal, in emitted order. The single ready store follows the zero-
failure branch and is release-ordered; the acquire fast path depends on
the lifetime of the admitted image and an earlier successful ready store.
Duplicate valid registrations rely on the exact-index idempotence contract.
The failure branch traps and has no normal continuation.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat

def fail_fold(failed: Bool,flags: list[Bool])->Bool:
    match flags:
        case []: return failed
        case [head,*rest]: return fail_fold(failed or head,rest)

def any_failed(flags: list[Bool])->Bool:
    match flags:
        case []: return False
        case [head,*rest]: return head or any_failed(rest)

def failure_at(flags: list[Bool],index: Nat)->Bool:
    match flags,index:
        case [],_: return False
        case [head,*rest],0: return head
        case [head,*rest],_: return failure_at(rest,index-1)

def publish_ready(flags: list[Bool])->Bool:
    return not fail_fold(False,flags)
