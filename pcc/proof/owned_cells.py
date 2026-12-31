"""The cell of a name owns what it holds, or it is empty, so nothing has to note which.

Compiled code keeps the value of a local name in a stack cell. Two flags went
with a cell: whether it owns its value, asked before the cell gets another
value and at each way out of the function, and whether the name has a value at
all, asked where it is read. Where every value that goes to the cell is owned,
each flag says what the cell says itself.

``same_releases``: for every order of assignments and deletions, a function
that asks the flag releases the same objects in the same order as one that
releases what the cell holds. ``bound_is_not_null``: the flag that says that a
name has a value is whether its cell is not null. ``one_exit``: a way out that
empties the cells of all names releases what the way out for the names with a
value does, so one serves every return and every error. ``emptied_before``: a
cell that is empty at the exit on every way there releases nothing, so a result
that leaves at once goes to the caller without a cell of its own.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Eq, Refl, cong, trans
from pcc.proof.runtime import Bool, Data, Nat


class Program(Data):
    """What a function does with one name until it leaves."""


@dataclass(frozen=True)
class Leave(Program):
    pass


@dataclass(frozen=True)
class Assign(Program):
    """The name gets the object ``value + 1``: 0 is null in a cell."""
    value: Nat
    then: Program


@dataclass(frozen=True)
class Delete(Program):
    then: Program


class Released(Data):
    """The objects that lose a reference, in order."""


@dataclass(frozen=True)
class NoMore(Released):
    pass


@dataclass(frozen=True)
class Release(Released):
    value: Nat
    then: Released


class Cells(Data):
    """The cells of the names of a function."""


@dataclass(frozen=True)
class NoCell(Cells):
    pass


@dataclass(frozen=True)
class Cell(Cells):
    value: Nat
    others: Cells


def has_value(cell: Nat) -> Bool:
    match cell:
        case 0:
            return False
        case _:
            return True


def let_go(cell: Nat, then: Released) -> Released:
    """pcc_gc_clear_root: null has no reference to give back."""
    match cell:
        case 0:
            return then
        case _:
            return Release(cell, then)


def let_go_if(owned: Bool, cell: Nat, then: Released) -> Released:
    if owned:
        return let_go(cell, then)
    return then


def with_flag(program: Program, cell: Nat, owned: Bool) -> Released:
    match program:
        case Leave():
            return let_go_if(owned, cell, NoMore())
        case Assign(value, then):
            return let_go_if(owned, cell, with_flag(then, value + 1, True))
        case Delete(then):
            return let_go_if(owned, cell, with_flag(then, 0, False))


def without_flag(program: Program, cell: Nat) -> Released:
    match program:
        case Leave():
            return let_go(cell, NoMore())
        case Assign(value, then):
            return let_go(cell, without_flag(then, value + 1))
        case Delete(then):
            return let_go(cell, without_flag(then, 0))


def asked(cell: Nat, then: Released) -> Eq[let_go_if(has_value(cell), cell, then), let_go(cell, then)]:
    match cell:
        case 0:
            return Refl()
        case _:
            return Refl()


def same_releases(program: Program, cell: Nat) -> Eq[with_flag(program, cell, has_value(cell)), without_flag(program, cell)]:
    match program:
        case Leave():
            return asked(cell, NoMore())
        case Assign(value, then):
            return trans(asked(cell, with_flag(then, value + 1, True)),
                         cong(lambda rest: let_go(cell, rest), same_releases(then, value + 1)))
        case Delete(then):
            return trans(asked(cell, with_flag(then, 0, False)),
                         cong(lambda rest: let_go(cell, rest), same_releases(then, 0)))


def cell_after(program: Program, cell: Nat) -> Nat:
    match program:
        case Leave():
            return cell
        case Assign(value, then):
            return cell_after(then, value + 1)
        case Delete(then):
            return cell_after(then, 0)


def bound_after(program: Program, bound: Bool) -> Bool:
    match program:
        case Leave():
            return bound
        case Assign(_, then):
            return bound_after(then, True)
        case Delete(then):
            return bound_after(then, False)


def bound_is_not_null(program: Program, cell: Nat) -> Eq[bound_after(program, has_value(cell)), has_value(cell_after(program, cell))]:
    match program:
        case Leave():
            return Refl()
        case Assign(value, then):
            return bound_is_not_null(then, value + 1)
        case Delete(then):
            return bound_is_not_null(then, 0)


def empty_all(cells: Cells) -> Released:
    match cells:
        case NoCell():
            return NoMore()
        case Cell(value, others):
            return let_go(value, empty_all(others))


def with_value(cells: Cells) -> Cells:
    """The cells that hold something, in their order."""
    match cells:
        case NoCell():
            return NoCell()
        case Cell(value, others):
            match value:
                case 0:
                    return with_value(others)
                case _:
                    return Cell(value, with_value(others))


def one_exit(cells: Cells) -> Eq[empty_all(with_value(cells)), empty_all(cells)]:
    match cells:
        case NoCell():
            return Refl()
        case Cell(value, others):
            match value:
                case 0:
                    return one_exit(others)
                case _:
                    return cong(lambda rest: Release(value, rest), one_exit(others))


def emptied_before(cells: Cells) -> Eq[empty_all(Cell(0, cells)), empty_all(cells)]:
    return Refl()
