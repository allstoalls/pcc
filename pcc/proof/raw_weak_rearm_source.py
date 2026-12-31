"""Exact translation of the resource-tail raw weak-candidate loop."""
from __future__ import annotations
from pcc.proof.memory import (
    Bits,Count,Done,Flags,Global,Link,Memory,Null,Out,Ptr,State,Unfinished,World,
    bind,flags_and,flags_not,flags_or,flags_zero,is_null,item,load_i32,load_ptr,store,
)
from pcc.proof.prelude import Tt,Unit
from pcc.proof.runtime import Int,Nat,nonneg


def rearm_raw_weak_candidates_loop1(fuel: Nat, w: World, m: Memory, unreachable: Ptr, count: Int, i: Int) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, item(unreachable, (i * nonneg(8))), 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t2: Done(m, (not is_null(t2)))) if (not is_null(node)) else Done(m, False)), lambda m: lambda t3: bind((bind(load_i32(m, node, 16), lambda m: lambda t4: bind(Done(m, flags_and(t4, flags_not(Bits(False, False, False, False, True, False, False)))), lambda m: lambda flags: bind((bind(Done(m, flags_or(flags, Bits(False, False, False, False, True, False, False))), lambda m: lambda flags: Done(m, flags)) if flags_zero(flags_and(flags, Bits(True, False, False, False, False, False, False))) else Done(m, flags)), lambda m: lambda flags: bind(store(m, node, 16, State(flags)), lambda m: lambda _: Done(m, Tt()))))) if t3 else Done(m, Tt())), lambda m: lambda _: bind(Done(m, (i + nonneg(1))), lambda m: lambda i: rearm_raw_weak_candidates_loop1(fuel - 1, w, m, unreachable, count, i)))))) if (i < count) else Done(m, Tt()))


def rearm_raw_weak_candidates(fuel: Nat, w: World, m: Memory, unreachable: Ptr, count: Int) -> Out[Unit]:
    return bind(Done(m, nonneg(0)), lambda m: lambda i: bind(rearm_raw_weak_candidates_loop1(fuel, w, m, unreachable, count, i), lambda m: lambda _: Done(m, Tt())))
