"""A direct call passes for an omitted argument the very object that the function object binds, and it is alive.

``def f(x, limit=LIMIT)`` puts the object of a default into the signature of
the function and into a cell of the image (pcc/frontends/python/codegen/
default_cells.py). ``one_object``: after any number of runs of the module, a
direct call that reads the cell and the binder that reads the signature have
the same object, and ``one_product`` the same of the factory of a dataclass
field. ``lives``: the cell has a reference of its own and nothing takes it
away, so whatever the holders of the object let go of, no release is the last
one, also of an object whose cell got another one by a later run. A module
that gives a function other defaults makes no such call (``defaults_stay``).
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Eq, Refl, cong, monus
from pcc.proof.runtime import Bool, Data, Fn, Nat


class Places(Data):
    """Where a default is kept."""


@dataclass(frozen=True)
class Nowhere(Places):
    """No def statement ran: no name leads to the function."""


@dataclass(frozen=True)
class Kept(Places):
    signature: Nat
    cell: Nat


def after(runs: list[Nat], now: Places) -> Places:
    """Each run of the def statement evaluates the default once and puts that object into both places."""
    match runs:
        case []:
            return now
        case [made, *rest]:
            return after(rest, Kept(made, made))


def by_signature(places: Places) -> Nat:
    match places:
        case Nowhere():
            return 0
        case Kept(signature, _):
            return signature


def by_cell(places: Places) -> Nat:
    match places:
        case Nowhere():
            return 0
        case Kept(_, cell):
            return cell


def one_object_from(runs: list[Nat], now: Places, alike: Eq[by_cell(now), by_signature(now)]) -> Eq[
        by_cell(after(runs, now)), by_signature(after(runs, now))]:
    match runs:
        case []:
            return alike
        case [made, *rest]:
            return one_object_from(rest, Kept(made, made), Refl())


def one_object(runs: list[Nat]) -> Eq[by_cell(after(runs, Nowhere())), by_signature(after(runs, Nowhere()))]:
    return one_object_from(runs, Nowhere(), Refl())


def one_product(product: Fn[Nat, Nat], runs: list[Nat]) -> Eq[
        product(by_cell(after(runs, Nowhere()))), product(by_signature(after(runs, Nowhere())))]:
    return cong(product, one_object(runs))


# -- the count of an object that a cell got -----------------------------------------------

class Move(Data):
    """What happens to the object after its def statement."""


@dataclass(frozen=True)
class Takes(Move):
    """Somebody takes a reference, as a call does that reads the cell."""


@dataclass(frozen=True)
class LetsGo(Move):
    """One of those who have a reference lets go of it."""


@dataclass(frozen=True)
class RunsAgain(Move):
    """The cell gets the object of a later run. It keeps the reference to this one."""


def ends(moves: list[Move], by: Nat, now: Nat) -> Bool:
    """Whether py_decref finds the count 1 in a header that says ``now``. ``by`` is
    how many references somebody else than the cell has: nobody lets go of
    one that he has not."""
    match moves:
        case []:
            return False
        case [Takes(), *rest]:
            return ends(rest, by + 1, now + 1)
        case [LetsGo(), *rest]:
            match by:
                case 0:
                    return ends(rest, 0, now)
                case _:
                    return now == 1 or ends(rest, by - 1, monus(now, 1))
        case [RunsAgain(), *rest]:
            return ends(rest, by, now)


def lives(moves: list[Move], by: Nat) -> Eq[ends(moves, by, by + 1), False]:
    match moves:
        case []:
            return Refl()
        case [Takes(), *rest]:
            return lives(rest, by + 1)
        case [LetsGo(), *rest]:
            match by:
                case 0:
                    return lives(rest, 0)
                case _:
                    return lives(rest, by - 1)
        case [RunsAgain(), *rest]:
            return lives(rest, by)
