"""The lookup of an attribute from the record of its class, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_attr_load``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Bool, Data


class Kind(Data):
    """What the record says of the name."""


@dataclass(frozen=True)
class Field(Kind):
    pass


@dataclass(frozen=True)
class Method(Kind):
    pass


@dataclass(frozen=True)
class Absent(Kind):
    pass


@dataclass(frozen=True)
class OtherKind(Kind):
    pass


class Own(Data):
    """What the instance's own dict says of the name."""


@dataclass(frozen=True)
class Has(Own):
    pass


@dataclass(frozen=True)
class Lacks(Own):
    """It has no such name, or there is no dict."""


@dataclass(frozen=True)
class Unsure(Own):
    """The keys would have to be compared by code of the program."""


class Answer(Data):
    pass


@dataclass(frozen=True)
class Undecided(Answer):
    """NULL, and nothing has happened."""


@dataclass(frozen=True)
class FieldValue(Answer):
    pass


@dataclass(frozen=True)
class OwnValue(Answer):
    pass


@dataclass(frozen=True)
class Function(Answer):
    """The function of the class, and the instance goes to ``out_self``."""


@dataclass(frozen=True)
class SomethingElse(Answer):
    pass


def of_field(bound: Bool, counted: Bool) -> Answer:
    return FieldValue() if bound and counted else Undecided()


def of_own(own: Own, last: Answer) -> Answer:
    match own:
        case Has():
            return OwnValue()
        case Lacks():
            return last
        case Unsure():
            return Undecided()


def of_kind(kind: Kind, bound: Bool, counted: Bool, own: Own, called: Bool) -> Answer:
    match kind:
        case Field():
            return of_field(bound, counted)
        case Method():
            return of_own(own, Function() if counted else Undecided()) if called else Undecided()
        case Absent():
            return of_own(own, Undecided())
        case OtherKind():
            return Undecided()


def from_record(ready: Bool, found: Bool, asked: Bool, kind: Kind, bound: Bool, counted: Bool, own: Own, called: Bool) -> Answer:
    """``_attr_load_alone``. ``ready``: one thread and an instance. ``called``: ``out_self`` is there."""
    return of_kind(kind, bound, counted, own, called) if ready and found and asked else Undecided()


def asked_is_noted_last() -> Bool:
    """A record says ``asked`` only after a lookup that asked the three questions and got nothing."""
    return True


def new_records_are_not_asked() -> Bool:
    return True


def old_records_are_not_found() -> Bool:
    """A record is found only at the epoch at which it was written."""
    return True


def full_lookup_as_modelled() -> Bool:
    """The branches of the whole lookup are those of ``full`` in ``attr_load.py``."""
    return True
