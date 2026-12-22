"""The runtime's raw memory, as the collector's source uses it.

A pointer is null, a tagged integer, a named global, or an offset into a
block. A block is one allocation. Memory gives each offset of a block one
cell, and a cell has a kind: a 64-bit count, 32-bit flags or a pointer. An
access with the wrong kind, or to an offset that holds nothing, is a
``Fault``. A theorem that a function ends in ``Done`` is therefore also a
proof that it touches no freed or foreign storage.

``pcc.proof.extract`` writes the runtime's functions over these operations.

Counts are unbounded integers here, and flags are the seven bits that the
collector uses. The two parts of the runtime that the verdict calls and does
not change are parameters of a ``World``: the index from objects to their
nodes, and the reference slots of an object.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Cons, List, Nil, Tt, Unit
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Type, nonneg


class Ptr(Data):
    pass


@dataclass(frozen=True)
class Null(Ptr):
    pass


@dataclass(frozen=True)
class Tagged(Ptr):
    """A small integer stored in place of an object."""
    payload: Nat


@dataclass(frozen=True)
class Global(Ptr):
    symbol: Nat


@dataclass(frozen=True)
class At(Ptr):
    block: Nat
    offset: Nat


class Flags(Data):
    """The low bits of a node's state word, bit 0 first."""


@dataclass(frozen=True)
class Bits(Flags):
    b0: Bool
    b1: Bool
    b2: Bool
    b3: Bool
    b4: Bool
    b5: Bool
    b6: Bool


# The operators look at their second operand first, because the source writes
# its constant masks there.

def also(a: Bool, b: Bool) -> Bool:
    match b:
        case True:
            return a
        case False:
            return False


def either(a: Bool, b: Bool) -> Bool:
    match b:
        case True:
            return True
        case False:
            return a


def flags_and(x: Flags, y: Flags) -> Flags:
    match x, y:
        case (Bits(a0, a1, a2, a3, a4, a5, a6), Bits(b0, b1, b2, b3, b4, b5, b6)):
            return Bits(
                also(a0, b0), also(a1, b1), also(a2, b2), also(a3, b3), also(a4, b4), also(a5, b5),
                also(a6, b6),
            )


def flags_or(x: Flags, y: Flags) -> Flags:
    match x, y:
        case (Bits(a0, a1, a2, a3, a4, a5, a6), Bits(b0, b1, b2, b3, b4, b5, b6)):
            return Bits(
                either(a0, b0), either(a1, b1), either(a2, b2), either(a3, b3), either(a4, b4),
                either(a5, b5), either(a6, b6),
            )


def flags_not(x: Flags) -> Flags:
    match x:
        case Bits(b0, b1, b2, b3, b4, b5, b6):
            return Bits(not b0, not b1, not b2, not b3, not b4, not b5, not b6)


def flags_zero(x: Flags) -> Bool:
    match x:
        case Bits(b0, b1, b2, b3, b4, b5, b6):
            return not (b0 or b1 or b2 or b3 or b4 or b5 or b6)


# -- cells -------------------------------------------------------------------

class Cell(Data):
    pass


@dataclass(frozen=True)
class Gone(Cell):
    """No storage, or storage that was freed."""


@dataclass(frozen=True)
class Count(Cell):
    count: Int


@dataclass(frozen=True)
class State(Cell):
    flags: Flags


@dataclass(frozen=True)
class Link(Cell):
    target: Ptr


class Memory(Data):
    pass


@dataclass(frozen=True)
class Mem(Memory):
    heap: Fn[Nat, Nat, Cell]
    globals: Fn[Nat, Cell]


class Out[A: Type](Data):
    """How a piece of the runtime ends."""


@dataclass(frozen=True)
class Fault[A: Type](Out[A]):
    """An access that the memory does not allow."""


@dataclass(frozen=True)
class Unfinished[A: Type](Out[A]):
    """The bound on the number of steps was too small."""


@dataclass(frozen=True)
class Done[A: Type](Out[A]):
    memory: Memory
    value: A


def bind[A: Type, B: Type](first: Out[A], then: Fn[Memory, A, Out[B]]) -> Out[B]:
    """Run ``first``, then go on with the memory and the value it leaves."""
    match first:
        case Done(m, value):
            return then(m)(value)
        case Fault():
            return Fault()
        case Unfinished():
            return Unfinished()


# -- access ------------------------------------------------------------------

def cell(m: Memory, p: Ptr, offset: Nat) -> Cell:
    match p:
        case At(block, start):
            return m.heap(block)(start + offset)
        case Global(symbol):
            return m.globals(symbol) if offset == 0 else Gone()
        case Null():
            return Gone()
        case Tagged(_):
            return Gone()


def poke(old: Fn[Nat, Nat, Cell], block: Nat, offset: Nat, new: Cell) -> Fn[Nat, Nat, Cell]:
    return lambda b: lambda o: (new if b == block else old(b)(o)) if o == offset else old(b)(o)


def put(m: Memory, p: Ptr, offset: Nat, new: Cell) -> Memory:
    match p:
        case At(block, start):
            return Mem(poke(m.heap, block, start + offset, new), m.globals)
        case Global(symbol):
            return Mem(m.heap, lambda s: new if s == symbol else m.globals(s))
        case Null():
            return m
        case Tagged(_):
            return m


def as_count(m: Memory, c: Cell) -> Out[Int]:
    match c:
        case Count(n):
            return Done(m, n)
        case _:
            return Fault()


def as_flags(m: Memory, c: Cell) -> Out[Flags]:
    match c:
        case State(f):
            return Done(m, f)
        case _:
            return Fault()


def as_ptr(m: Memory, c: Cell) -> Out[Ptr]:
    match c:
        case Link(p):
            return Done(m, p)
        case _:
            return Fault()


def load_i64(m: Memory, p: Ptr, offset: Nat) -> Out[Int]:
    return as_count(m, cell(m, p, offset))


def load_i32(m: Memory, p: Ptr, offset: Nat) -> Out[Flags]:
    return as_flags(m, cell(m, p, offset))


def load_ptr(m: Memory, p: Ptr, offset: Nat) -> Out[Ptr]:
    return as_ptr(m, cell(m, p, offset))


def same_kind(old: Cell, new: Cell) -> Bool:
    match old, new:
        case (Count(_), Count(_)):
            return True
        case (State(_), State(_)):
            return True
        case (Link(_), Link(_)):
            return True
        case _:
            return False


def store(m: Memory, p: Ptr, offset: Nat, new: Cell) -> Out[Unit]:
    return Done(put(m, p, offset, new), Tt()) if same_kind(cell(m, p, offset), new) else Fault()


# -- pointers ----------------------------------------------------------------

def is_null(p: Ptr) -> Bool:
    match p:
        case Null():
            return True
        case _:
            return False


def is_tagged(p: Ptr) -> Bool:
    match p:
        case Tagged(_):
            return True
        case _:
            return False


def same_ptr(p: Ptr, q: Ptr) -> Bool:
    match p, q:
        case (Null(), Null()):
            return True
        case (Tagged(a), Tagged(b)):
            return a == b
        case (Global(a), Global(b)):
            return a == b
        case (At(a, i), At(b, j)):
            return i == j and a == b
        case _:
            return False


def advance(p: Ptr, distance: Nat) -> Ptr:
    match p:
        case At(block, offset):
            return At(block, offset + distance)
        case _:
            return Null()


def item(p: Ptr, distance: Int) -> Ptr:
    """``p`` moved by a computed distance. Moving down is not modelled."""
    match distance:
        case nonneg(n):
            return advance(p, n)
        case _:
            return Null()


# -- what the verdict calls and does not change ------------------------------

class Slot(Data):
    pass


@dataclass(frozen=True)
class Field(Slot):
    """Where a reference is stored, and the visitor's role number for it."""
    place: Ptr
    role: Int


class World(Data):
    pass


@dataclass(frozen=True)
class Tables(World):
    node_of: Fn[Ptr, Ptr]
    slots_of: Fn[Ptr, List[Slot]]


def visit_slots(action: Fn[Memory, Ptr, Int, Out[Unit]], m: Memory, slots: List[Slot]) -> Out[Unit]:
    """The visitor: call the action on each slot in turn."""
    match slots:
        case Nil():
            return Done(m, Tt())
        case Cons(Field(place, role), rest):
            return bind(action(m)(place)(role), lambda after: lambda _: visit_slots(action, after, rest))
