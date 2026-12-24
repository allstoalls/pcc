"""The operations of compiled code on registers and on the words of memory.

A register holds a ``Word`` of ``collector_counted_memory``: a number or an
address. Compiled code computes with addresses, compares them and takes their two
lowest bits for the mark of a constant. Each operation here has a result only
where the machine's is the one of the model:

* a distance is added to an address, and two addresses are compared within one
  block;
* no object begins at the address 0 or 1, so an address is neither number;
* a shift and a sum stay below ``1 << 63``, as counts and sizes do.

A word of memory may change from a number to an address. The count of a dead
object that waits for its end links the next one, and so does the number of
elements of an object that the program keeps.
"""
from __future__ import annotations

from pcc.proof.collector_counted_memory import Address, Number, Word, load_word, rest_of_four
from pcc.proof.integer import int_add, int_eq, int_sub
from pcc.proof.memory import At, Cell, Count, Done, Fault, Link, Memory, Null, Out, Ptr, Raw, Zero, bind, cell, put
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Bool, Fn, Int, Nat, nonneg, suc


# -- registers ---------------------------------------------------------------

def plus(m: Memory, a: Word, b: Word) -> Out[Word]:
    match a, b:
        case (Number(x), Number(y)):
            return Done(m, Number(x + y))
        case (Address(At(block, offset)), Number(nonneg(distance))):
            return Done(m, Address(At(block, offset + distance)))
        case _:
            return Fault()


def minus(m: Memory, a: Word, b: Word) -> Out[Word]:
    match a, b:
        case (Number(x), Number(y)):
            return Done(m, Number(x - y))
        case _:
            return Fault()


def times_number(m: Memory, a: Word, n: Nat) -> Out[Word]:
    """A shift to the left, or the distance of an index."""
    match a:
        case Number(nonneg(x)):
            return Done(m, Number(nonneg(x * n)))
        case _:
            return Fault()


def carry(full: Bool, q: Nat) -> Nat:
    return suc(q) if full else q


def fourth(n: Nat) -> Nat:
    """``n >> 2``."""
    match n:
        case 0:
            return 0
        case _:
            return carry(rest_of_four(n) == 0, fourth(n - 1))


def quarter(m: Memory, a: Word) -> Out[Word]:
    match a:
        case Number(nonneg(x)):
            return Done(m, Number(nonneg(fourth(x))))
        case _:
            return Fault()


def is_number(m: Memory, a: Word, n: Nat) -> Out[Bool]:
    """Whether a register holds ``n``, which is 0 or 1."""
    match a:
        case Number(x):
            return Done(m, x == nonneg(n))
        case Address(At(_, _)):
            return Done(m, False)
        case Address(Null()):
            return Done(m, n == 0)
        case _:
            return Fault()


def below(m: Memory, a: Word, b: Word) -> Out[Bool]:
    match a, b:
        case (Number(nonneg(x)), Number(nonneg(y))):
            return Done(m, x < y)
        case (Address(At(one, x)), Address(At(two, y))):
            return Done(m, x < y) if one == two else Fault()
        case _:
            return Fault()


def low_and_none(m: Memory, a: Word, b: Word, most: Nat) -> Out[Bool]:
    """``a | b << 16 <= most`` for a ``most`` below ``1 << 16``."""
    match a, b:
        case (Number(nonneg(x)), Number(nonneg(y))):
            return Done(m, x <= most and y == 0)
        case _:
            return Fault()


# -- memory ------------------------------------------------------------------

def load_at(m: Memory, a: Word, offset: Nat) -> Out[Word]:
    match a:
        case Address(p):
            return load_word(m, p, offset)
        case Number(_):
            return Fault()


def word_cell(a: Word) -> Cell:
    match a:
        case Number(x):
            return Count(x)
        case Address(p):
            return Link(p)


def takes_word(c: Cell) -> Bool:
    """Whether eight bytes hold a number or an address, or nothing yet."""
    match c:
        case Count(_):
            return True
        case Link(_):
            return True
        case Zero():
            return True
        case Raw():
            return True
        case _:
            return False


def store_at(m: Memory, a: Word, offset: Nat, new: Word) -> Out[Unit]:
    match a:
        case Address(p):
            return Done(put(m, p, offset, word_cell(new)), Tt()) if takes_word(cell(m, p, offset)) else Fault()
        case Number(_):
            return Fault()


# -- the runtime -------------------------------------------------------------

def frees_word(a: Word, call: Fn[Ptr, Out[Unit]]) -> Out[Unit]:
    match a:
        case Address(p):
            return call(p)
        case Number(_):
            return Fault()


def makes_word(a: Word, n: Word, call: Fn[Ptr, Int, Out[Ptr]]) -> Out[Word]:
    match a, n:
        case (Address(p), Number(elements)):
            return bind(call(p)(elements), lambda m: lambda made: Done(m, Address(made)))
        case _:
            return Fault()
