"""How the runtime makes a machine number of an object that need not be one, translated from its source.

Written by ``python -m pcc.proof.extract_checked_float``. Do not edit: change
the runtime and write it again. ``none``: there is no object, since what should
have made it failed; ``small``: a small int; ``real``, ``whole``, ``truth``: a
float, another int, a bool; ``within``: an instance that has one of these as
its value; ``foreign``: an object of a C type; ``failed``: an error is pending
after the conversion.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Number(Data):
    pass


@dataclass(frozen=True)
class Zero(Number):
    pass


@dataclass(frozen=True)
class Own(Number):
    """What the object itself holds."""


@dataclass(frozen=True)
class Converted(Number):
    """What the conversion gave."""


class Event(Data):
    pass


@dataclass(frozen=True)
class Raise(Event):
    """TypeError: the object is no number."""


@dataclass(frozen=True)
class Convert(Event):
    """``py_float_to_f64``: an int that is too large and a C type that refuses raise here."""


def checked(none: Bool, small: Bool, real: Bool, whole: Bool, truth: Bool, within: Bool, foreign: Bool, failed: Bool) -> And[Number, list[Event]]:
    """``py_float_to_f64_checked``."""
    return (
        Both(Zero(), []) if none
        else (
            Both(Own(), []) if small
            else (
                Both(Own(), []) if real
                else (
                    (Both(Zero(), [Convert()]) if failed else Both(Converted(), [Convert()])) if whole
                    else (
                        (Both(Zero(), [Convert()]) if failed else Both(Converted(), [Convert()])) if truth
                        else (
                            (Both(Zero(), [Convert()]) if failed else Both(Converted(), [Convert()])) if within
                            else (
                                (Both(Zero(), [Convert()]) if failed else Both(Converted(), [Convert()])) if foreign
                                else Both(Zero(), [Raise()])
                            )
                        )
                    )
                )
            )
        )
    )
