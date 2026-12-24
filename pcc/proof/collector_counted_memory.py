"""What the objects that compiled code counts itself need of the runtime's memory.

A slot of such an object holds a word: a number or an address. An address that
names an object ends in two zero bits, because every object starts at a
multiple of eight. A word whose two lowest bits are not both zero is a constant
of the language, and zero is no value yet.

``Host`` stands for what the translated functions call and do not control: a
gate, where a collection or other threads may run, the answers of the
allocator, and a batch of the collector thread.

The flag word in an object's header has more flags than ``Flags`` has bits.
``pcc.proof.extract_counted`` says which flag each bit stands for here.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.integer import int_eq, int_mul
from pcc.proof.memory import (
    At, Bits, Cell, Count, Done, Fault, Flags, Global, Link, Mem, Memory, Null, Out, Ptr, State, Tagged, Zero, as_count, bind, cell, flags_and,
    flags_not, flags_or, is_gone, is_null, load_i32, load_number, store,
)
from pcc.proof.prelude import Tt, Unit, monus
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, nonneg, suc


# -- words -------------------------------------------------------------------

class Word(Data):
    pass


@dataclass(frozen=True)
class Number(Word):
    value: Int


@dataclass(frozen=True)
class Address(Word):
    target: Ptr


def after_four(r: Nat) -> Nat:
    match r:
        case 3:
            return 0
        case _:
            return suc(r)


def rest_of_four(n: Nat) -> Nat:
    match n:
        case 0:
            return 0
        case _:
            return after_four(rest_of_four(n - 1))


def even_twice(i: Int) -> Bool:
    """Whether the two lowest bits of a number are zero."""
    match i:
        case nonneg(n):
            return rest_of_four(n) == 0
        case _:
            return rest_of_four(~i) == 3


def word_plain(v: Word) -> Bool:
    """``v & 3 == 0``. A tagged pointer has its lowest bit set."""
    match v:
        case Number(i):
            return even_twice(i)
        case Address(At(_, offset)):
            return rest_of_four(offset) == 0
        case Address(Tagged(_)):
            return False
        case Address(Global(_)):
            return True
        case Address(Null()):
            return True


def word_zero(v: Word) -> Bool:
    match v:
        case Number(i):
            return i == nonneg(0)
        case Address(p):
            return is_null(p)


def as_word(m: Memory, c: Cell) -> Out[Word]:
    match c:
        case Count(n):
            return Done(m, Number(n))
        case Link(p):
            return Done(m, Address(p))
        case Zero():
            return Done(m, Number(nonneg(0)))
        case _:
            return Fault()


def load_word(m: Memory, p: Ptr, offset: Nat) -> Out[Word]:
    """Eight bytes of which it is not known whether they are a number or an address."""
    return as_word(m, cell(m, p, offset))


def times(m: Memory, n: Int, c: Cell) -> Out[Int]:
    """``n`` times a word. Nothing times an address is nothing, and no other multiple of one is a number here."""
    match c:
        case Link(_):
            return Done(m, nonneg(0)) if n == nonneg(0) else Fault()
        case _:
            return bind(as_count(m, c), lambda m: lambda v: Done(m, n * v))


def load_times(m: Memory, n: Int, p: Ptr, offset: Nat) -> Out[Int]:
    return times(m, n, cell(m, p, offset))


# -- the host ----------------------------------------------------------------

class Host(Data):
    pass


@dataclass(frozen=True)
class Parts(Host):
    gate: Fn[Memory, Memory]
    """What the rest of the process does to memory while this thread is at a gate."""
    publish: Fn[Ptr, Int]
    """1 for an object in a slab, 0 for one with a mapping of its own, -1 for no room."""
    register: Fn[Ptr, Int]
    batch: Fn[Memory, Out[Int]]
    stop: Fn[Memory, Out[Unit]]


def gate(h: Host, m: Memory) -> Out[Unit]:
    return Done(h.gate(m), Tt())


# -- storage -----------------------------------------------------------------

def zeroed(old: Fn[Nat, Nat, Cell], block: Nat, size: Nat) -> Fn[Nat, Nat, Cell]:
    return lambda b: lambda o: (Zero() if o + 8 <= size else old(b)(o)) if b == block else old(b)(o)


def zero(m: Memory, p: Ptr, size: Int) -> Out[Unit]:
    """``memset`` of a whole block, which must have that many bytes."""
    match p, size:
        case (At(block, 0), nonneg(n)):
            return Fault() if is_gone(m.heap(block)(monus(n, 8))) else Done(Mem(zeroed(m.heap, block, n), m.globals, m.next), Tt())
        case _:
            return Fault()


# -- the header --------------------------------------------------------------

def tracked_bit() -> Flags:
    return Bits(False, True, False, False, False, False, False)


def track(m: Memory, p: Ptr) -> Out[Unit]:
    """``py_gc_track``: the collector looks at this object from here on."""
    return bind(load_i32(m, p, 12), lambda m: lambda f: store(m, p, 12, State(flags_or(f, tracked_bit()))))


def untrack(m: Memory, p: Ptr) -> Out[Unit]:
    return bind(load_i32(m, p, 12), lambda m: lambda f: store(m, p, 12, State(flags_and(f, flags_not(tracked_bit())))))


def set_flags(m: Memory, p: Ptr, offset: Nat, more: Flags) -> Out[Unit]:
    """An atomic ``or``."""
    return bind(load_i32(m, p, offset), lambda m: lambda f: store(m, p, offset, State(flags_or(f, more))))


def swap(m: Memory, p: Ptr, offset: Nat, expected: Int, new: Int) -> Out[Int]:
    """An atomic compare and swap: the old number, and ``new`` in its place when it was the expected one."""
    return bind(load_number(m, p, offset), lambda m: lambda old: (
        bind(store(m, p, offset, Count(new)), lambda m: lambda _: Done(m, old)) if old == expected else Done(m, old)
    ))
