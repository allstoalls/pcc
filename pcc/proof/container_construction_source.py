"""Which ``__new__`` and ``__init__`` a class over a builtin container runs, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_container_construction``. Do not edit:
change the runtime and write it again. A method resolution order is written
without the ``object`` that ends it.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Bool, Data, Nat


class Owner(Data):
    """A class of a method resolution order."""


@dataclass(frozen=True)
class Program(Owner):
    """One of the program, and whether it has a ``__new__`` and an ``__init__``."""

    allocates: Bool
    initializes: Bool


@dataclass(frozen=True)
class Container(Owner):
    """list, dict or set, or tuple, which has no ``__init__``."""

    tag: Nat
    initializes: Bool


@dataclass(frozen=True)
class Other(Owner):
    """Any other builtin class."""


class Answer(Data):
    pass


@dataclass(frozen=True)
class General(Answer):
    """0: the general call looks both methods up."""


@dataclass(frozen=True)
class Inherits(Answer):
    """1: neither is the program's."""

    tag: Nat


@dataclass(frozen=True)
class OwnInit(Answer):
    """2: only ``__init__`` is."""


@dataclass(frozen=True)
class OwnNew(Answer):
    """3: ``__new__`` is, and perhaps ``__init__``."""

    tag: Nat
    initializes: Bool


def finished(tag: Nat, has_init: Bool, allocates: Bool, initializes: Bool) -> Answer:
    if allocates:
        return OwnNew(tag, initializes)
    if not initializes:
        return Inherits(tag)
    return OwnInit() if has_init else General()


def after(rest: list[Owner], tag: Nat, has_init: Bool, allocates: Bool, initializes: Bool) -> Answer:
    """The rounds behind the container."""
    match rest:
        case []:
            return finished(tag, has_init, allocates, initializes)
        case [owner, *later]:
            match owner:
                case Program(_, init):
                    return after(later, tag, has_init, allocates, initializes or (not has_init and init))
                case Container(_, _):
                    return General()
                case Other():
                    return General()


def scan(order: list[Owner], allocates: Bool, initializes: Bool) -> Answer:
    """``_container_class_constructor`` until it meets the container."""
    match order:
        case []:
            return General()
        case [owner, *later]:
            match owner:
                case Program(new, init):
                    return scan(later, allocates or new, initializes or init)
                case Container(tag, has_init):
                    return after(later, tag, has_init, allocates, initializes)
                case Other():
                    return General()


def program_initializes(order: list[Owner]) -> Bool:
    """``_program_initializes`` with the container of the class."""
    match order:
        case []:
            return False
        case [owner, *later]:
            match owner:
                case Program(_, init):
                    return True if init else program_initializes(later)
                case Container(_, has_init):
                    return False if has_init else program_initializes(later)
                case Other():
                    return program_initializes(later)
