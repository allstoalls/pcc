"""Production positive-export admission loop (stopped-world acquire projection)."""
from __future__ import annotations
from pcc.proof.memory import (
    Bits,Count,Done,Flags,Global,Link,Memory,Null,Out,Ptr,State,Unfinished,World,
    bind,flags_and,flags_not,flags_or,flags_zero,is_null,item,load_i32,load_ptr,load_i64,load_number,store,
)
from pcc.proof.prelude import Tt,Unit
from pcc.proof.runtime import Int,Nat,Fn,nonneg
from pcc.proof.collector_source import pcc_gc_cycle_mark_reachable


def pcc_memoryview_gc_has_exports(w: World, m: Memory, view: Ptr) -> Out[Int]:
    return bind(load_i64(m, view, 72), lambda m: lambda t1: Done(m, (nonneg(1) if (nonneg(0) < t1) else nonneg(0))))


def retain_exported_views_loop1(fuel: Nat, w: World, m: Memory, unreachable: Ptr, count: Int, result: Int, i: Int) -> Out[Int]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, item(unreachable, (i * nonneg(8))), 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t2: bind((bind(load_i32(m, node, 16), lambda m: lambda t3: Done(m, flags_zero(flags_and(t3, Bits(True, False, False, False, False, False, False))))) if (not is_null(t2)) else Done(m, False)), lambda m: lambda t4: Done(m, t4))) if (not is_null(node)) else Done(m, False)), lambda m: lambda t5: bind((bind(load_ptr(m, node, 0), lambda m: lambda t6: bind(Done(m, t6), lambda m: lambda obj: bind(load_number(m, obj, 8), lambda m: lambda t7: bind((bind(pcc_memoryview_gc_has_exports(w, m, obj), lambda m: lambda t8: bind((bind(pcc_gc_cycle_mark_reachable(fuel, w, m, obj), lambda m: lambda _: bind(Done(m, (nonneg(0) - nonneg(1))), lambda m: lambda result: Done(m, result))) if (not (t8 == nonneg(0))) else bind((bind(Done(m, nonneg(1)), lambda m: lambda result: Done(m, result)) if (result == nonneg(0)) else Done(m, result)), lambda m: lambda result: Done(m, result))), lambda m: lambda result: Done(m, result))) if (t7 == nonneg(19)) else Done(m, result)), lambda m: lambda result: Done(m, result))))) if t5 else Done(m, result)), lambda m: lambda result: bind(Done(m, (i + nonneg(1))), lambda m: lambda i: retain_exported_views_loop1(fuel - 1, w, m, unreachable, count, result, i)))))) if (i < count) else Done(m, result))


def retain_exported_views(fuel: Nat, w: World, m: Memory, unreachable: Ptr, count: Int) -> Out[Int]:
    return bind(Done(m, nonneg(0)), lambda m: lambda result: bind(Done(m, nonneg(0)), lambda m: lambda i: bind(retain_exported_views_loop1(fuel, w, m, unreachable, count, result, i), lambda m: lambda result: Done(m, result))))


def retain_exported_row(fuel: Nat, w: World, m: Memory, unreachable: Ptr, result: Int, i: Int) -> Out[Int]:
    return bind(load_ptr(m, item(unreachable, (i * nonneg(8))), 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t2: bind((bind(load_i32(m, node, 16), lambda m: lambda t3: Done(m, flags_zero(flags_and(t3, Bits(True, False, False, False, False, False, False))))) if (not is_null(t2)) else Done(m, False)), lambda m: lambda t4: Done(m, t4))) if (not is_null(node)) else Done(m, False)), lambda m: lambda t5: bind((bind(load_ptr(m, node, 0), lambda m: lambda t6: bind(Done(m, t6), lambda m: lambda obj: bind(load_number(m, obj, 8), lambda m: lambda t7: bind((bind(pcc_memoryview_gc_has_exports(w, m, obj), lambda m: lambda t8: bind((bind(pcc_gc_cycle_mark_reachable(fuel, w, m, obj), lambda m: lambda _: bind(Done(m, (nonneg(0) - nonneg(1))), lambda m: lambda result: Done(m, result))) if (not (t8 == nonneg(0))) else bind((bind(Done(m, nonneg(1)), lambda m: lambda result: Done(m, result)) if (result == nonneg(0)) else Done(m, result)), lambda m: lambda result: Done(m, result))), lambda m: lambda result: Done(m, result))) if (t7 == nonneg(19)) else Done(m, result)), lambda m: lambda result: Done(m, result))))) if t5 else Done(m, result)), lambda m: lambda result: Done(m, result)))))


def retain_exported_row_then(fuel: Nat, w: World, m: Memory, unreachable: Ptr, result: Int, i: Int, finish: Fn[Memory,Int,Out[Int]]) -> Out[Int]:
    return bind(load_ptr(m, item(unreachable, (i * nonneg(8))), 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t2: bind((bind(load_i32(m, node, 16), lambda m: lambda t3: Done(m, flags_zero(flags_and(t3, Bits(True, False, False, False, False, False, False))))) if (not is_null(t2)) else Done(m, False)), lambda m: lambda t4: Done(m, t4))) if (not is_null(node)) else Done(m, False)), lambda m: lambda t5: bind((bind(load_ptr(m, node, 0), lambda m: lambda t6: bind(Done(m, t6), lambda m: lambda obj: bind(load_number(m, obj, 8), lambda m: lambda t7: bind((bind(pcc_memoryview_gc_has_exports(w, m, obj), lambda m: lambda t8: bind((bind(pcc_gc_cycle_mark_reachable(fuel, w, m, obj), lambda m: lambda _: bind(Done(m, (nonneg(0) - nonneg(1))), lambda m: lambda result: Done(m, result))) if (not (t8 == nonneg(0))) else bind((bind(Done(m, nonneg(1)), lambda m: lambda result: Done(m, result)) if (result == nonneg(0)) else Done(m, result)), lambda m: lambda result: Done(m, result))), lambda m: lambda result: Done(m, result))) if (t7 == nonneg(19)) else Done(m, result)), lambda m: lambda result: Done(m, result))))) if t5 else Done(m, result)), lambda m: lambda result: finish(m)(result)))))
