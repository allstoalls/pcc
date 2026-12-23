"""The memory orders of atomic operations."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Cons, List, Nil
from pcc.proof.runtime import Bool, Data


class Order(Data):
    pass


@dataclass(frozen=True)
class Relaxed(Order):
    pass


@dataclass(frozen=True)
class Acquire(Order):
    pass


@dataclass(frozen=True)
class Release(Order):
    pass


@dataclass(frozen=True)
class AcqRel(Order):
    pass


def acquires(o: Order) -> Bool:
    match o:
        case Acquire():
            return True
        case AcqRel():
            return True
        case _:
            return False


def releases(o: Order) -> Bool:
    match o:
        case Release():
            return True
        case AcqRel():
            return True
        case _:
            return False


def all_acquire(orders: List[Order]) -> Bool:
    match orders:
        case Nil():
            return True
        case Cons(o, rest):
            return acquires(o) and all_acquire(rest)


def all_release(orders: List[Order]) -> Bool:
    match orders:
        case Nil():
            return True
        case Cons(o, rest):
            return releases(o) and all_release(rest)
