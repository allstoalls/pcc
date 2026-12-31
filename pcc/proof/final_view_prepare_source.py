"""Actual final memoryview preparation control flow with scalar call interface."""
from __future__ import annotations
from pcc.proof.memory import (
    Bits,Done,Memory,Out,Ptr,Unfinished,World,bind,flags_and,flags_zero,is_null,item,
    load_ptr,load_i32,load_number,
)
from pcc.proof.prelude import Tt,Unit
from pcc.proof.runtime import Nat,Int,Fn,nonneg
from pcc.proof.positive_export_admission_source import retain_exported_views
from pcc.proof.raw_weak_rearm_source import rearm_raw_weak_candidates


def prepare_memoryview_exports_loop1(fuel: Nat, w: World, m: Memory, unreachable: Ptr, count: Int, i: Int, prepare: Fn[Memory,Ptr,Out[Unit]]) -> Out[Unit]:
    match fuel:
        case 0:
            return Unfinished()
        case _:
            return (bind(load_ptr(m, item(unreachable, (i * nonneg(8))), 0), lambda m: lambda t2: bind(Done(m, t2), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t3: bind((bind(load_i32(m, node, 16), lambda m: lambda t4: Done(m, flags_zero(flags_and(t4, Bits(True, False, False, False, False, False, False))))) if (not is_null(t3)) else Done(m, False)), lambda m: lambda t5: Done(m, t5))) if (not is_null(node)) else Done(m, False)), lambda m: lambda t6: bind((bind(load_ptr(m, node, 0), lambda m: lambda t7: bind(Done(m, t7), lambda m: lambda obj: bind(load_number(m, obj, 8), lambda m: lambda t8: bind((bind(prepare(m)(obj), lambda m: lambda _: Done(m, Tt())) if (t8 == nonneg(19)) else Done(m, Tt())), lambda m: lambda _: Done(m, Tt()))))) if t6 else Done(m, Tt())), lambda m: lambda _: bind(Done(m, (i + nonneg(1))), lambda m: lambda i: prepare_memoryview_exports_loop1(fuel - 1, w, m, unreachable, count, i, prepare)))))) if (i < count) else Done(m, Tt()))


def prepare_memoryview_exports(fuel: Nat, w: World, m: Memory, unreachable: Ptr, count: Int, prepare: Fn[Memory,Ptr,Out[Unit]]) -> Out[Unit]:
    return bind(retain_exported_views(fuel, w, m, unreachable, count), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda admitted: (Done(m, Tt()) if (admitted == nonneg(0)) else bind((bind(rearm_raw_weak_candidates(fuel, w, m, unreachable, count), lambda m: lambda _: Done(m, Tt())) if (admitted < nonneg(0)) else Done(m, Tt())), lambda m: lambda _: bind(Done(m, nonneg(0)), lambda m: lambda i: bind(prepare_memoryview_exports_loop1(fuel, w, m, unreachable, count, i, prepare), lambda m: lambda _: Done(m, Tt())))))))


def prepare_memoryview_row(w: World, m: Memory, unreachable: Ptr, i: Int, prepare: Fn[Memory,Ptr,Out[Unit]]) -> Out[Unit]:
    return bind(load_ptr(m, item(unreachable, (i * nonneg(8))), 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t2: bind((bind(load_i32(m, node, 16), lambda m: lambda t3: Done(m, flags_zero(flags_and(t3, Bits(True, False, False, False, False, False, False))))) if (not is_null(t2)) else Done(m, False)), lambda m: lambda t4: Done(m, t4))) if (not is_null(node)) else Done(m, False)), lambda m: lambda t5: bind((bind(load_ptr(m, node, 0), lambda m: lambda t6: bind(Done(m, t6), lambda m: lambda obj: bind(load_number(m, obj, 8), lambda m: lambda t7: bind((bind(prepare(m)(obj), lambda m: lambda _: Done(m, Tt())) if (t7 == nonneg(19)) else Done(m, Tt())), lambda m: lambda _: Done(m, Tt()))))) if t5 else Done(m, Tt())), lambda m: lambda _: Done(m, Tt())))))


def prepare_memoryview_row_then(w: World, m: Memory, unreachable: Ptr, i: Int, prepare: Fn[Memory,Ptr,Out[Unit]], finish: Fn[Memory,Out[Unit]]) -> Out[Unit]:
    return bind(load_ptr(m, item(unreachable, (i * nonneg(8))), 0), lambda m: lambda t1: bind(Done(m, t1), lambda m: lambda node: bind((bind(load_ptr(m, node, 0), lambda m: lambda t2: bind((bind(load_i32(m, node, 16), lambda m: lambda t3: Done(m, flags_zero(flags_and(t3, Bits(True, False, False, False, False, False, False))))) if (not is_null(t2)) else Done(m, False)), lambda m: lambda t4: Done(m, t4))) if (not is_null(node)) else Done(m, False)), lambda m: lambda t5: bind((bind(load_ptr(m, node, 0), lambda m: lambda t6: bind(Done(m, t6), lambda m: lambda obj: bind(load_number(m, obj, 8), lambda m: lambda t7: bind((bind(prepare(m)(obj), lambda m: lambda _: Done(m, Tt())) if (t7 == nonneg(19)) else Done(m, Tt())), lambda m: lambda _: Done(m, Tt()))))) if t5 else Done(m, Tt())), lambda m: lambda _: finish(m)))))
