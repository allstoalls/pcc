"""No operand gets a cell in which another one still has its object.

The code generator keeps the operands of a function in a stack of cells and
gives a cell back when the expression or the statement that took it is over, so
that later code has it again. ``operand_owner.py`` says that an operand's cell
keeps its object alive until the operation has read it. That needs a cell of
its own.

``never_given`` looks at the cell of one owner from its birth on, through every
sequence of the things that the generator does with the stack: cells taken and
made, ends written, expressions and statements that are over. As long as no end
was written for this owner, the next cell that the stack gives is another one.
It does not ask that the expressions are nested, nor where they started.

``operand_cells_source.py`` has the loop and the marks that the generator has.
What ``del`` does to a list is said here (``without``). A premise is what an end
means: the release, the take or the error's cleanup that the generator writes
leaves the cell null on every way to the code behind the expression. A program
compiled with PCC_CHECK_OPERAND_CELLS=1 asks that where it takes a cell again.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, band_right, both, monus_enough, nat_eq_of_eq, nat_eq_refl, nat_eq_true, not_true
from pcc.proof.loops import known
from pcc.proof.operand_cells_source import give_back, leaves, when_ended, when_new, when_taken
from pcc.proof.prelude import Empty, Eq, Inl, Inr, Refl, absurd, monus, subst, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, impossible, linear, rewrite


class Cell(Data):
    """The cell of one owner, in the stack as it is now."""


@dataclass(frozen=True)
class Has(Cell):
    """It is at ``place`` and no end was written for its owner."""
    ended: Fn[Nat, Bool]
    count: Nat
    cursor: Nat
    place: Nat


@dataclass(frozen=True)
class Over(Cell):
    """An end was written for the owner."""


@dataclass(frozen=True)
class Away(Cell):
    """It left the stack with its owner: nothing takes it from there again."""


@dataclass(frozen=True)
class Stopped(Cell):
    """The generator has raised an IndexError and writes no program."""


class Move(Data):
    """What the generator does with the stack."""


@dataclass(frozen=True)
class Take(Move):
    """An operand gets the cell at the cursor, or a new one behind the last."""


@dataclass(frozen=True)
class End(Move):
    index: Nat


@dataclass(frozen=True)
class GiveBack(Move):
    start: Nat
    result: Nat


@dataclass(frozen=True)
class EndStatement(Move):
    start: Nat


def marked(ended: Fn[Nat, Bool], index: Nat, mark: Bool) -> Fn[Nat, Bool]:
    return lambda j: mark if j == index else ended(j)


def without(ended: Fn[Nat, Bool], index: Nat) -> Fn[Nat, Bool]:
    """The list after ``del ended[index]``."""
    return lambda j: ended(j) if j < index else ended(j + 1)


def swept(ended: Fn[Nat, Bool], count: Nat, place: Nat, start: Nat, above: Nat) -> Cell:
    """The loop of ``end_statement``; the next index that it looks at is the one below ``above``."""
    match above:
        case 0:
            return Has(ended, count, start, place)
        case _:
            if start < above:
                if count < above:
                    return Stopped()
                return (Away() if above - 1 == place else swept(
                    without(ended, above - 1), monus(count, 1), monus(place, 1) if above - 1 < place else place, start, above - 1)
                ) if leaves(ended(above - 1)) else swept(ended, count, place, start, above - 1)
            return Has(ended, count, start, place)


def after(move: Move, cell: Cell) -> Cell:
    match cell:
        case Has(ended, count, cursor, place):
            match move:
                case Take():
                    if cursor < count:
                        return Has(marked(ended, cursor, when_taken()), count, cursor + 1, place)
                    return Has(marked(ended, count, when_new()), count + 1, count + 1, place)
                case End(index):
                    if index == place:
                        return Over()
                    return Has(marked(ended, index, when_ended()), count, cursor, place)
                case GiveBack(start, result):
                    return Has(ended, count, give_back(ended, start, result, cursor), place)
                case EndStatement(start):
                    return swept(ended, count, place, start, cursor)
        case Over():
            return Over()
        case Away():
            return Away()
        case Stopped():
            return Stopped()


def through(moves: list[Move], cell: Cell) -> Cell:
    match moves:
        case []:
            return cell
        case [move, *rest]:
            return through(rest, after(move, cell))


def born(ended: Fn[Nat, Bool], count: Nat, cursor: Nat) -> Cell:
    """The owner that the stack has just given a cell, taken or new."""
    if cursor < count:
        return Has(marked(ended, cursor, when_taken()), count, cursor + 1, cursor)
    return Has(marked(ended, count, when_new()), count + 1, count + 1, count)


def given(cell: Cell) -> Bool:
    """Whether the next operand gets this cell although its owner has no end."""
    match cell:
        case Has(_, count, cursor, place):
            return cursor < count and cursor == place
        case Over():
            return False
        case Away():
            return False
        case Stopped():
            return False


def safe(cell: Cell) -> Bool:
    """What holds between two moves."""
    match cell:
        case Has(ended, count, cursor, place):
            return (not ended(place)) and (place < cursor and place < count)
        case Over():
            return True
        case Away():
            return True
        case Stopped():
            return True


# -- one cell --------------------------------------------------------------------

def clash(b: Bool, yes: Eq[b, True], no: Eq[b, False]) -> Empty:
    both_ways: Eq[True, False] = trans(sym(yes), no)
    return impossible(both_ways)


def open_of(ended: Fn[Nat, Bool], place: Nat, rest: Bool, ok: Eq[(not ended(place)) and rest, True]) -> Eq[ended(place), False]:
    return not_true(ended(place), band_left(not ended(place), rest, ok))


def is_safe(ended: Fn[Nat, Bool], count: Nat, cursor: Nat, place: Nat, open: Eq[ended(place), False],
            below: Eq[place < cursor, True], inside: Eq[place < count, True]) -> Eq[safe(Has(ended, count, cursor, place)), True]:
    return rewrite(open, both(below, inside))


def other_mark(ended: Fn[Nat, Bool], index: Nat, mark: Bool, place: Nat, other: Eq[place == index, False],
               open: Eq[ended(place), False]) -> Eq[marked(ended, index, mark)(place), False]:
    return rewrite(other, open)


def differs(a: Nat, b: Nat, less: Eq[a < b, True]) -> Eq[a == b, False]:
    match known(a == b):
        case Inl(yes):
            return absurd(linear(nat_eq_true(a, b, yes), less))
        case Inr(no):
            return no


def turned(a: Nat, b: Nat, no: Eq[a == b, False]) -> Eq[b == a, False]:
    match known(b == a):
        case Inl(yes):
            return absurd(clash(a == b, nat_eq_of_eq(a, b, sym(nat_eq_true(b, a, yes))), no))
        case Inr(other):
            return other


def lower(place: Nat, index: Nat, below: Eq[place < index + 1, True], other: Eq[index == place, False]) -> Eq[place < index, True]:
    match known(place < index):
        case Inl(yes):
            return yes
        case Inr(no):
            return absurd(clash(index == place, nat_eq_of_eq(index, place, linear(below, no)), other))


def told(ended: Fn[Nat, Bool], index: Nat, place: Nat, here: Eq[index == place, True], open: Eq[ended(place), False]) -> Eq[ended(index), False]:
    return subst(lambda i: Eq[ended(i), False], sym(nat_eq_true(index, place, here)), open)


# -- the moves -------------------------------------------------------------------

def stays_above(ended: Fn[Nat, Bool], start: Nat, result: Nat, cursor: Nat, place: Nat, open: Eq[ended(place), False],
                below: Eq[place < cursor, True]) -> Eq[place < give_back(ended, start, result, cursor), True]:
    """Going back stops at the cell of an owner without an end."""
    match cursor:
        case 0:
            return absurd(linear(below))
        case _:
            match known(start < cursor and ended(cursor - 1) and (not cursor - 1 == result)):
                case Inr(stops):
                    return rewrite(stops, below)
                case Inl(goes):
                    over = band_right(start < cursor, ended(cursor - 1), band_left(
                        start < cursor and ended(cursor - 1), not cursor - 1 == result, goes))
                    match known(cursor - 1 == place):
                        case Inl(here):
                            return absurd(clash(ended(cursor - 1), over, told(ended, cursor - 1, place, here, open)))
                        case Inr(other):
                            return rewrite(goes, stays_above(
                                ended, start, result, cursor - 1, place, open, lower(place, cursor - 1, below, other)))


def sweeps(ended: Fn[Nat, Bool], count: Nat, place: Nat, start: Nat, above: Nat, open: Eq[ended(place), False],
           below: Eq[place < above, True], inside: Eq[place < count, True]) -> Eq[safe(swept(ended, count, place, start, above)), True]:
    """The end of a statement takes the cell out of the stack, or did not reach it."""
    match above:
        case 0:
            return absurd(linear(below))
        case _:
            match known(start < above):
                case Inr(stops):
                    return rewrite(stops, is_safe(ended, count, start, place, open, linear(below, stops), inside))
                case Inl(goes):
                    match known(count < above):
                        case Inl(outside):
                            return rewrite(goes, rewrite(outside, Refl()))
                        case Inr(there):
                            return rewrite(goes, rewrite(there, one_sweep(ended, count, place, start, above - 1, open, below, inside, there)))


def one_sweep(ended: Fn[Nat, Bool], count: Nat, place: Nat, start: Nat, index: Nat, open: Eq[ended(place), False],
              below: Eq[place < index + 1, True], inside: Eq[place < count, True], there: Eq[count < index + 1, False]) -> Eq[
        safe((Away() if index == place else swept(without(ended, index), monus(count, 1), monus(place, 1) if index < place else place, start, index))
             if leaves(ended(index)) else swept(ended, count, place, start, index)), True]:
    match known(index == place):
        case Inl(here):
            drops: Eq[leaves(ended(index)), True] = rewrite(told(ended, index, place, here, open), Refl())
            return rewrite(drops, rewrite(here, Refl()))
        case Inr(other):
            under = lower(place, index, below, other)
            match known(leaves(ended(index))):
                case Inr(keeps):
                    return rewrite(keeps, sweeps(ended, count, place, start, index, open, under, inside))
                case Inl(drops):
                    same: Eq[without(ended, index)(place), False] = rewrite(under, open)
                    still: Eq[index < place, False] = linear(under)
                    fewer: Eq[place < monus(count, 1), True] = linear(under, there, monus_enough(count, 1))
                    return rewrite(drops, rewrite(other, rewrite(still, sweeps(
                        without(ended, index), monus(count, 1), place, start, index, same, under, fewer))))


def kept_safe(move: Move, cell: Cell, ok: Eq[safe(cell), True]) -> Eq[safe(after(move, cell)), True]:
    """Every move keeps the cell of an owner without an end below the cursor."""
    match cell:
        case Over():
            return Refl()
        case Away():
            return Refl()
        case Stopped():
            return Refl()
        case Has(ended, count, cursor, place):
            open = open_of(ended, place, place < cursor and place < count, ok)
            bounds = band_right(not ended(place), place < cursor and place < count, ok)
            below = band_left(place < cursor, place < count, bounds)
            inside = band_right(place < cursor, place < count, bounds)
            match move:
                case Take():
                    match known(cursor < count):
                        case Inl(again):
                            return rewrite(again, is_safe(
                                marked(ended, cursor, when_taken()), count, cursor + 1, place,
                                other_mark(ended, cursor, when_taken(), place, differs(place, cursor, below), open), linear(below), inside))
                        case Inr(new):
                            return rewrite(new, is_safe(
                                marked(ended, count, when_new()), count + 1, count + 1, place,
                                other_mark(ended, count, when_new(), place, differs(place, count, inside), open), linear(inside), linear(inside)))
                case End(index):
                    match known(index == place):
                        case Inl(here):
                            return rewrite(here, Refl())
                        case Inr(other):
                            return rewrite(other, is_safe(
                                marked(ended, index, when_ended()), count, cursor, place,
                                other_mark(ended, index, when_ended(), place, turned(index, place, other), open), below, inside))
                case GiveBack(start, result):
                    return is_safe(ended, count, give_back(ended, start, result, cursor), place, open,
                                   stays_above(ended, start, result, cursor, place, open, below), inside)
                case EndStatement(start):
                    return sweeps(ended, count, place, start, cursor, open, below, inside)


def all_through(moves: list[Move], cell: Cell, ok: Eq[safe(cell), True]) -> Eq[safe(through(moves, cell)), True]:
    match moves:
        case []:
            return ok
        case [move, *rest]:
            return all_through(rest, after(move, cell), kept_safe(move, cell, ok))


def safe_from_birth(ended: Fn[Nat, Bool], count: Nat, cursor: Nat) -> Eq[safe(born(ended, count, cursor)), True]:
    match known(cursor < count):
        case Inl(again):
            return rewrite(again, is_safe(marked(ended, cursor, when_taken()), count, cursor + 1, cursor,
                                          rewrite(nat_eq_refl(cursor), Refl()), linear(), again))
        case Inr(new):
            return rewrite(new, is_safe(marked(ended, count, when_new()), count + 1, count + 1, count,
                                        rewrite(nat_eq_refl(count), Refl()), linear(), linear()))


def not_given(cell: Cell, ok: Eq[safe(cell), True]) -> Eq[given(cell), False]:
    match cell:
        case Over():
            return Refl()
        case Away():
            return Refl()
        case Stopped():
            return Refl()
        case Has(ended, count, cursor, place):
            below = band_left(place < cursor, place < count, band_right(not ended(place), place < cursor and place < count, ok))
            apart = turned(place, cursor, differs(place, cursor, below))
            match known(cursor < count):
                case Inl(more):
                    return rewrite(more, apart)
                case Inr(none):
                    return rewrite(none, Refl())


def never_given(moves: list[Move], ended: Fn[Nat, Bool], count: Nat, cursor: Nat) -> Eq[
        given(through(moves, born(ended, count, cursor))), False]:
    """Until an end is written for an owner, no other operand gets its cell."""
    start = born(ended, count, cursor)
    return not_given(through(moves, start), all_through(moves, start, safe_from_birth(ended, count, cursor)))
