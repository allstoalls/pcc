"""What a call of a bound container method does with the roots of its arguments, and with a tuple of them, translated from its source.

Written by ``python -m pcc.proof.extract_container_method``. Do not edit: change
the runtime and write it again. ``one`` says that there is one argument, ``few``
that there are one or two, and ``failed`` that the operation raises. Each function
answers whether it has made the call, with what it did.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Event(Data):
    pass


@dataclass(frozen=True)
class Append(Event):
    """The item is put at the end of the list."""


@dataclass(frozen=True)
class Add(Event):
    """The value is added to the set."""


@dataclass(frozen=True)
class Default(Event):
    """The default is None."""


@dataclass(frozen=True)
class Second(Event):
    """The default is the second argument."""


@dataclass(frozen=True)
class Get(Event):
    """The dict is asked for the key, with the default."""


@dataclass(frozen=True)
class Put(Event):
    """The dict is asked for the key, and has the default for it if it lacks it."""


@dataclass(frozen=True)
class Nothing(Event):
    """The answer is None."""


@dataclass(frozen=True)
class Raise(Event):
    """The exception of the operation goes on."""


def quick(function: Bool, none: Bool, appends: Bool, bound: Bool, adds: Bool, gets: Bool, puts: Bool, one: Bool, few: Bool, failed: Bool) -> And[Bool, list[Event]]:
    """``pcc_container_method_call_roots``."""
    return (
        (
            Both(False, []) if none
            else (
                ((Both(True, [Append(), Raise()]) if failed else Both(True, [Append(), Nothing()])) if one else Both(False, [])) if appends
                else (
                    (
                        ((Both(True, [Add(), Raise()]) if failed else Both(True, [Add(), Nothing()])) if one else Both(False, [])) if adds
                        else (
                            (
                                (
                                    Both(True, append([Default()] if one else [Second()], append([Get()], [Raise()]))) if failed
                                    else Both(True, append([Default()] if one else [Second()], [Get()]))
                                ) if few
                                else Both(False, [])
                            ) if gets
                            else (
                                (
                                    (
                                        Both(True, append([Default()] if one else [Second()], append([Put()], [Raise()]))) if failed
                                        else Both(True, append([Default()] if one else [Second()], [Put()]))
                                    ) if few
                                    else Both(False, [])
                                ) if puts
                                else Both(False, [])
                            )
                        )
                    ) if bound
                    else Both(False, [])
                )
            )
        ) if function
        else Both(False, [])
    )


def append_called(failed: Bool) -> And[Bool, list[Event]]:
    """``list.append`` with a tuple of one argument."""
    return Both(True, append([Append()], [Raise()] if failed else [Nothing()]))


def add_called(failed: Bool) -> And[Bool, list[Event]]:
    """``set.add`` with a tuple of one argument."""
    return Both(True, [Add(), Raise()]) if failed else Both(True, [Add(), Nothing()])


def get_called(one: Bool, failed: Bool) -> And[Bool, list[Event]]:
    """``dict.get`` with a tuple of one or two arguments."""
    return (
        (Both(True, append([Default()], append([Get()], [Raise()]))) if failed else Both(True, append([Default()], [Get()]))) if one
        else Both(True, append([Second()], append([Get()], [Raise()]))) if failed else Both(True, append([Second()], [Get()]))
    )


def setdefault_called(one: Bool, failed: Bool) -> And[Bool, list[Event]]:
    """``dict.setdefault`` with a tuple of one or two arguments."""
    return (
        (Both(True, append([Default()], append([Put()], [Raise()]))) if failed else Both(True, append([Default()], [Put()]))) if one
        else Both(True, append([Second()], append([Put()], [Raise()]))) if failed else Both(True, append([Second()], [Put()]))
    )
