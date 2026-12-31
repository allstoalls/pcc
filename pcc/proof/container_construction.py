"""An instance of a class over a builtin container is made by the first ``__new__`` and ``__init__`` of its order.

Data model 3.3.1: calling a class runs its ``__new__``, and then the
``__init__`` of the class of what that returned. Each is that of the first
class of the method resolution order that has one: ``first_new`` and
``first_init``. ``object`` ends every order and has both.

The runtime looks at the order once for all calls until a class changes.
``as_looked_up``: whenever the scan does not leave a class to the general call,
what it says about the two methods is what the lookups find. list, dict and
set hide an ``__init__`` that comes after them and leave the arguments of
``__new__`` to their own; tuple does neither.

After the instance exists a class may have changed. ``still_inherited`` is the
question that is asked then, for an order without another builtin class.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.container_construction_source import (
    Answer, Container, General, Inherits, Other, OwnInit, OwnNew, Owner, Program, after, program_initializes, scan,
)
from pcc.proof.prelude import Eq, Refl, absurd
from pcc.proof.runtime import Bool, Data, Nat, linear, rewrite


class Found(Data):
    """Whose method a lookup answers with."""


@dataclass(frozen=True)
class OfProgram(Found):
    pass


@dataclass(frozen=True)
class OfContainer(Found):
    """``leaves``: its ``__new__`` leaves the arguments to its ``__init__``."""

    tag: Nat
    leaves: Bool


@dataclass(frozen=True)
class OfObject(Found):
    pass


@dataclass(frozen=True)
class OfOther(Found):
    pass


def picked(own: Bool, otherwise: Found) -> Found:
    return OfProgram() if own else otherwise


def first_new(order: list[Owner]) -> Found:
    match order:
        case []:
            return OfObject()
        case [owner, *later]:
            match owner:
                case Program(new, _):
                    return picked(new, first_new(later))
                case Container(tag, has_init):
                    return OfContainer(tag, has_init)
                case Other():
                    return OfOther()


def first_init(order: list[Owner]) -> Found:
    match order:
        case []:
            return OfObject()
        case [owner, *later]:
            match owner:
                case Program(_, init):
                    return picked(init, first_init(later))
                case Container(tag, has_init):
                    return OfContainer(tag, True) if has_init else first_init(later)
                case Other():
                    return OfOther()


def of_program(found: Found) -> Bool:
    match found:
        case OfProgram():
            return True
        case OfContainer(_, _):
            return False
        case OfObject():
            return False
        case OfOther():
            return False


def new_of(found: Found, tag: Nat) -> Bool:
    match found:
        case OfProgram():
            return False
        case OfContainer(other, _):
            return other == tag
        case OfObject():
            return False
        case OfOther():
            return False


def leaves_arguments(found: Found) -> Bool:
    match found:
        case OfProgram():
            return False
        case OfContainer(_, leaves):
            return leaves
        case OfObject():
            return False
        case OfOther():
            return False


def init_of(found: Found, tag: Nat) -> Bool:
    """The container's, or for a tuple that of ``object``, which does nothing."""
    match found:
        case OfProgram():
            return False
        case OfContainer(other, _):
            return other == tag
        case OfObject():
            return True
        case OfOther():
            return False


def claimed(answer: Answer, new: Found, init: Found) -> Bool:
    match answer:
        case General():
            return True
        case Inherits(tag):
            return new_of(new, tag) and init_of(init, tag)
        case OwnInit():
            return leaves_arguments(new) and of_program(init)
        case OwnNew(tag, initializes):
            return of_program(new) and (of_program(init) if initializes else init_of(init, tag))


def behind(tag: Nat, has_init: Bool, later: list[Owner]) -> Found:
    """The ``__init__`` from a container on."""
    return OfContainer(tag, True) if has_init else first_init(later)


def after_right(rest: list[Owner], tag: Nat, has_init: Bool, allocates: Bool, initializes: Bool) -> Eq[
        claimed(after(rest, tag, has_init, allocates, initializes), picked(allocates, OfContainer(tag, has_init)),
                picked(initializes, behind(tag, has_init, rest))), True]:
    match rest:
        case []:
            match allocates, initializes, has_init:
                case (True, True, _):
                    return Refl()
                case (True, False, True):
                    return nat_eq_refl(tag)
                case (True, False, False):
                    return Refl()
                case (False, True, True):
                    return Refl()
                case (False, True, False):
                    return Refl()
                case (False, False, True):
                    return rewrite(nat_eq_refl(tag), Refl())
                case (False, False, False):
                    return rewrite(nat_eq_refl(tag), Refl())
        case [owner, *later]:
            match owner:
                case Program(_, init):
                    match initializes, has_init, init:
                        case (True, _, _):
                            return after_right(later, tag, has_init, allocates, True)
                        case (False, True, _):
                            return after_right(later, tag, True, allocates, False)
                        case (False, False, True):
                            return after_right(later, tag, False, allocates, True)
                        case (False, False, False):
                            return after_right(later, tag, False, allocates, False)
                case Container(_, _):
                    return Refl()
                case Other():
                    return Refl()


def picked_or(one: Bool, two: Bool, otherwise: Found) -> Eq[picked(one, picked(two, otherwise)), picked(one or two, otherwise)]:
    match one:
        case True:
            return Refl()
        case False:
            return Refl()


def scan_right(order: list[Owner], allocates: Bool, initializes: Bool) -> Eq[
        claimed(scan(order, allocates, initializes), picked(allocates, first_new(order)), picked(initializes, first_init(order))), True]:
    match order:
        case []:
            return Refl()
        case [owner, *later]:
            match owner:
                case Program(new, init):
                    return rewrite(picked_or(allocates, new, first_new(later)), rewrite(
                        picked_or(initializes, init, first_init(later)), scan_right(later, allocates or new, initializes or init)))
                case Container(tag, has_init):
                    return after_right(later, tag, has_init, allocates, initializes)
                case Other():
                    return Refl()


def as_looked_up(order: list[Owner]) -> Eq[claimed(scan(order, False, False), first_new(order), first_init(order)), True]:
    return scan_right(order, False, False)


def known(order: list[Owner]) -> Bool:
    """No builtin class but the container."""
    match order:
        case []:
            return True
        case [owner, *later]:
            match owner:
                case Program(_, _):
                    return known(later)
                case Container(_, _):
                    return known(later)
                case Other():
                    return False


def still_inherited(order: list[Owner], all_known: Eq[known(order), True]) -> Eq[program_initializes(order), of_program(first_init(order))]:
    match order:
        case []:
            return Refl()
        case [owner, *later]:
            match owner:
                case Program(_, init):
                    match init:
                        case True:
                            return Refl()
                        case False:
                            return still_inherited(later, all_known)
                case Container(_, has_init):
                    match has_init:
                        case True:
                            return Refl()
                        case False:
                            return still_inherited(later, all_known)
                case Other():
                    return absurd(linear(all_known))
