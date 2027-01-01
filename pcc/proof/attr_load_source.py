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
class ModuleAbsent(Kind):
    """The class of a module has no such name; the module's own ``__getattr__`` can still answer."""


@dataclass(frozen=True)
class ClassValue(Kind):
    """The class has a value that is no function and no data descriptor. ``plain``: its type is one that has no ``__get__``."""

    plain: Bool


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
    """It has no such name."""


@dataclass(frozen=True)
class NoDict(Own):
    pass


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
class Bound(Answer):
    """A new method: the function of the class and the instance, put together by ``pcc_bind_function``."""


@dataclass(frozen=True)
class ValueOfClass(Answer):
    """What the class holds, as it is."""


@dataclass(frozen=True)
class Default(Answer):
    """The third argument of the getattr."""


@dataclass(frozen=True)
class SomethingElse(Answer):
    pass


def of_field(bound: Bool, counted: Bool, own: Own, missing: Bool, default: Bool) -> Answer:
    if bound:
        return FieldValue() if counted else Undecided()
    match own:
        case NoDict():
            return Default() if missing and default else Undecided()
        case Lacks():
            return Default() if missing and default else Undecided()
        case _:
            return Undecided()


def of_own(own: Own, last: Answer) -> Answer:
    match own:
        case Has():
            return OwnValue()
        case Lacks():
            return last
        case NoDict():
            return last
        case Unsure():
            return Undecided()


def of_kind(kind: Kind, bound: Bool, counted: Bool, own: Own, called: Bool, missing: Bool, default: Bool) -> Answer:
    match kind:
        case Field():
            return of_field(bound, counted, own, missing, default)
        case Method():
            return of_own(own, (Function() if called else Bound()) if counted else Undecided())
        case Absent():
            return of_own(own, Default() if missing and default else Undecided())
        case ModuleAbsent():
            return of_own(own, Undecided())
        case ClassValue(plain):
            return of_own(own, ValueOfClass() if plain and counted else Undecided())
        case OtherKind():
            return Undecided()


def from_record(
    ready: Bool, found: Bool, asked: Bool, kind: Kind, bound: Bool, counted: Bool, own: Own, called: Bool, missing: Bool, default: Bool,
) -> Answer:
    """``_attr_load_at``. ``ready``: one thread and an instance. ``called``: ``out_self`` is there. ``counted``: the value
    could be counted, or there was memory for a new method. ``missing``: a getattr with a default gave it before.
    ``default``: this one has a default."""
    return of_kind(kind, bound, counted, own, called, missing, default) if ready and found and asked else Undecided()


def from_class_record(ready: Bool, found: Bool, absent: Bool, asked: Bool, missing: Bool, counted: Bool, default: Bool) -> Answer:
    """``_class_read_alone``, for a class object."""
    if ready and found:
        if absent:
            return Default() if missing and default else Undecided()
        return ValueOfClass() if asked and counted else Undecided()
    return Undecided()


def from_value_record(ready: Bool, missing: Bool, default: Bool) -> Answer:
    """``_attr_load_at`` for None, a bool, an int, a float or a str. ``missing``: its type has a record of the name, which says so."""
    return Default() if ready and default and missing else Undecided()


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


def class_reads_as_modelled() -> Bool:
    """A record of a class read is what the whole read of ``class_whole`` in ``attr_load.py`` found."""
    return True


def value_misses_as_modelled() -> Bool:
    """The record of the type of such a value is written where a getattr with a default gives it, and nowhere else."""
    return True
