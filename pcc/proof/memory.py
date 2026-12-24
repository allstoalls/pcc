"""The runtime's raw memory, as the collector's source uses it.

A pointer is null, a tagged integer, a named global, or an offset into a
block. A block is one allocation. Memory gives each offset of a block one
cell, and a cell has a kind: a 64-bit count, 32-bit flags or a pointer. An
access with the wrong kind, or to an offset that holds nothing, is a
``Fault``. A theorem that a function ends in ``Done`` is therefore also a
proof that it touches no freed or foreign storage.

``pcc.proof.extract`` writes the runtime's functions over these operations.

A new block has a number that no block had before, as if addresses were never
used twice. A local array of a function is a block that ends with the call.

Counts are unbounded integers here, and flags are the seven bits that the
collector uses. The parts of the runtime that the verdict calls and does not
change are parameters of a ``World``: the index from objects to their nodes,
the reference slots of an object, for which blocks ``malloc`` finds storage,
the native frames of all threads, and whether this thread stopped the world.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Cons, List, Nil, Tt, Unit
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Type, nonneg, suc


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


@dataclass(frozen=True)
class Raw(Cell):
    """Storage that nothing was written to yet."""


@dataclass(frozen=True)
class Zero(Cell):
    """Storage that was cleared. Until it is written it holds zero, no flags or null."""


class Memory(Data):
    pass


@dataclass(frozen=True)
class Mem(Memory):
    """``next`` is the block that the next allocation gets."""
    heap: Fn[Nat, Nat, Cell]
    globals: Fn[Nat, Cell]
    next: Nat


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
            return Mem(poke(m.heap, block, start + offset, new), m.globals, m.next)
        case Global(symbol):
            return Mem(m.heap, lambda s: new if s == symbol else m.globals(s), m.next)
        case Null():
            return m
        case Tagged(_):
            return m


def as_count(m: Memory, c: Cell) -> Out[Int]:
    match c:
        case Count(n):
            return Done(m, n)
        case Zero():
            return Done(m, nonneg(0))
        case _:
            return Fault()


def as_flags(m: Memory, c: Cell) -> Out[Flags]:
    match c:
        case State(f):
            return Done(m, f)
        case Zero():
            return Done(m, Bits(False, False, False, False, False, False, False))
        case _:
            return Fault()


def as_ptr(m: Memory, c: Cell) -> Out[Ptr]:
    match c:
        case Link(p):
            return Done(m, p)
        case Zero():
            return Done(m, Null())
        case _:
            return Fault()


def load_i64(m: Memory, p: Ptr, offset: Nat) -> Out[Int]:
    return as_count(m, cell(m, p, offset))


def load_i32(m: Memory, p: Ptr, offset: Nat) -> Out[Flags]:
    return as_flags(m, cell(m, p, offset))


def load_ptr(m: Memory, p: Ptr, offset: Nat) -> Out[Ptr]:
    return as_ptr(m, cell(m, p, offset))


def load_number(m: Memory, p: Ptr, offset: Nat) -> Out[Int]:
    """A 32-bit word that holds a number instead of flags."""
    return as_count(m, cell(m, p, offset))


def same_kind(old: Cell, new: Cell) -> Bool:
    match old, new:
        case (Count(_), Count(_)):
            return True
        case (State(_), State(_)):
            return True
        case (Link(_), Link(_)):
            return True
        case (Raw(), _):
            return True
        case (Zero(), _):
            return True
        case _:
            return False


def store(m: Memory, p: Ptr, offset: Nat, new: Cell) -> Out[Unit]:
    return Done(put(m, p, offset, new), Tt()) if same_kind(cell(m, p, offset), new) else Fault()


# -- storage -----------------------------------------------------------------

def is_gone(c: Cell) -> Bool:
    match c:
        case Gone():
            return True
        case _:
            return False


def carved(old: Fn[Nat, Nat, Cell], block: Nat, size: Nat) -> Fn[Nat, Nat, Cell]:
    """The heap with ``size`` unwritten bytes as ``block``. Each cell is a word of eight."""
    return lambda b: lambda o: (Raw() if o + 8 <= size else Gone()) if b == block else old(b)(o)


def carve(m: Memory, size: Int) -> Out[Ptr]:
    match size:
        case nonneg(n):
            return Done(Mem(carved(m.heap, m.next, n), m.globals, suc(m.next)), At(m.next, 0))
        case _:
            return Fault()


def cleared(old: Fn[Nat, Nat, Cell], block: Nat) -> Fn[Nat, Nat, Cell]:
    return lambda b: lambda o: Gone() if b == block else old(b)(o)


def free(m: Memory, p: Ptr) -> Out[Unit]:
    """End a block. A block that ended already, or a pointer into one, is a fault."""
    match p:
        case At(block, 0):
            return Fault() if is_gone(m.heap(block)(0)) else Done(Mem(cleared(m.heap, block), m.globals, m.next), Tt())
        case Null():
            return Done(m, Tt())
        case _:
            return Fault()


def present(row: Fn[Nat, Cell], words: Nat) -> Bool:
    match words:
        case 0:
            return True
        case _:
            return not is_gone(row((words - 1) * 8)) and present(row, words - 1)


def copied(old: Fn[Nat, Nat, Cell], target: Nat, source: Nat, words: Nat) -> Fn[Nat, Nat, Cell]:
    return lambda b: lambda o: (old(source)(o) if o < words * 8 else old(target)(o)) if b == target else old(b)(o)


def copy_words(m: Memory, to: Ptr, source: Ptr, count: Int) -> Out[Unit]:
    """``memmove`` of ``count`` words between the starts of two blocks."""
    match to, source, count:
        case (At(a, 0), At(b, 0), nonneg(n)):
            return (
                Done(Mem(copied(m.heap, a, b, n), m.globals, m.next), Tt())
                if present(m.heap(a), n) and present(m.heap(b), n) else Fault()
            )
        case _:
            return Fault()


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
    room: Fn[Nat, Bool]
    frames: List[Ptr]
    stopped: Bool
    pending: Fn[Nat, Ptr, Bool]
    """Whether an object has a finalizer to run: one of the program (0) or of a C extension (1)."""


def malloc(w: World, m: Memory, size: Int) -> Out[Ptr]:
    """New storage, or null when the system has none for this block."""
    return carve(m, size) if w.room(m.next) else Done(m, Null())


def retain(m: Memory, p: Ptr) -> Out[Unit]:
    """``py_incref`` of a counted object."""
    return bind(load_i64(m, p, 0), lambda m: lambda count: store(m, p, 0, Count(count + nonneg(1))))


def release(m: Memory, p: Ptr) -> Out[Unit]:
    """``py_decref`` of a counted object, which must have a count left to give.

    At zero the runtime goes on and frees the object. That is a step of its
    own, ``Dispose`` in the model, and not a part of this one.
    """
    return bind(load_i64(m, p, 0), lambda m: lambda count: (
        store(m, p, 0, Count(count - nonneg(1))) if nonneg(0) < count else Fault()
    ))


def visit_frames(action: Fn[Memory, Ptr, Out[Unit]], m: Memory, frames: List[Ptr]) -> Out[Unit]:
    """The threads' kernel: call the action on each native frame in turn."""
    match frames:
        case Nil():
            return Done(m, Tt())
        case Cons(frame, rest):
            return bind(action(m)(frame), lambda m: lambda _: visit_frames(action, m, rest))


def visit_slots(action: Fn[Memory, Ptr, Int, Out[Unit]], m: Memory, slots: List[Slot]) -> Out[Unit]:
    """The visitor: call the action on each slot in turn."""
    match slots:
        case Nil():
            return Done(m, Tt())
        case Cons(Field(place, role), rest):
            return bind(action(m)(place)(role), lambda after: lambda _: visit_slots(action, after, rest))


def end_owned(m: Memory, slot: Ptr) -> Out[Unit]:
    return bind(load_ptr(m, slot, 0), lambda m: lambda child: Done(m, Tt()) if is_null(child) or is_tagged(child) else Fault())


def end_base(m: Memory, slot: Ptr) -> Out[Unit]:
    return bind(load_ptr(m, slot, 0), lambda m: lambda child: Done(m, Tt()) if is_null(child) or is_tagged(child) else release(m, child))


def end_slot(m: Memory, slot: Ptr, role: Int) -> Out[Unit]:
    """What a deallocator does with one slot. An owned one must be empty by then."""
    return end_owned(m, slot) if role == nonneg(1) else (end_base(m, slot) if role == nonneg(2) else Done(m, Tt()))


def dispose(w: World, m: Memory, p: Ptr) -> Out[Unit]:
    """The deallocator of a dead object whose owned slots are clear: its class loses a count and its block ends.

    Other blocks that belong to the object, such as the entries of a list,
    keep their cells here.
    """
    return bind(visit_slots(lambda m: lambda slot: lambda role: end_slot(m, slot, role), m, w.slots_of(p)), lambda m: lambda _: free(m, p))
