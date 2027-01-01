"""How a method is loaded and called with the operands of the call in roots, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_method_roots``. Do not edit: change the
runtime and write it again. A function answers with the list of what it did. The
questions of the load: ``method``: the class has a function there and the instance
nothing of that name; ``counted``: it has one more reference; ``wrapped``: the class
has a classmethod or a staticmethod there, and the instance nothing; ``of_class``: it
is a classmethod; ``bound``: the load found a function to call with the receiver.
Those of the call: ``same``: the first operand stands in the root of the result;
``named``: the call has keywords; ``pending``: an exception is set; ``handled``: the vector call ran the function;
``raised``: it has no result.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Event(Data):
    pass


@dataclass(frozen=True)
class HoldMethod(Event):
    """The call has a reference to the function of the class."""


@dataclass(frozen=True)
class HoldFunction(Event):
    """It has one to the function in the wrapper."""


@dataclass(frozen=True)
class Load(Event):
    """``py_obj_load_method_at``: a callable, and in ``first_out`` the receiver or NULL."""


@dataclass(frozen=True)
class FirstIsReceiver(Event):
    """The root of the receiver has the first operand."""


@dataclass(frozen=True)
class FirstIsResult(Event):
    """The root of the result has it."""


@dataclass(frozen=True)
class TakeClass(Event):
    """That root, empty until now, has one more reference to the class."""


@dataclass(frozen=True)
class Refuse(Event):
    """An error, before anything else."""


@dataclass(frozen=True)
class Try(Event):
    """The vector call of the function with the class and the arguments."""


@dataclass(frozen=True)
class TryNamed(Event):
    """That of the function with the class, the arguments and the keywords."""


@dataclass(frozen=True)
class PutResult(Event):
    """The result stands over the class in the root of the result."""


@dataclass(frozen=True)
class DropClass(Event):
    """The reference that stood there is let go of."""


@dataclass(frozen=True)
class ClearResult(Event):
    """The root of the result lets go of what it has and the exception stays."""


@dataclass(frozen=True)
class OpenHeld(Event):
    """An empty root of this function is registered."""


@dataclass(frozen=True)
class PutHeld(Event):
    """The word of the class stands there too."""


@dataclass(frozen=True)
class EmptyResult(Event):
    """NULL stands in the root of the result; nothing is let go of."""


@dataclass(frozen=True)
class CallHeld(Event):
    """The ordinary call, with the class in the other root and that of the result empty."""


@dataclass(frozen=True)
class CallHeldNamed(Event):
    """The ordinary call with keywords, with the same two roots."""


@dataclass(frozen=True)
class ClearHeld(Event):
    """The other root lets go of what it has and the exception stays."""


@dataclass(frozen=True)
class CloseHeld(Event):
    """It is no root any more."""


def load(method: Bool, counted: Bool, wrapped: Bool, of_class: Bool, bound: Bool) -> And[Bool, list[Event]]:
    """``py_load_method_roots``."""
    return (
        (
            Both(True, [HoldMethod(), FirstIsReceiver()]) if counted
            else (
                Both(True, append([TakeClass(), FirstIsResult()] if of_class else [], [HoldFunction()])) if wrapped
                else Both(True, append([Load()], [FirstIsReceiver()] if bound else []))
            )
        ) if method
        else (
            Both(True, append([TakeClass(), FirstIsResult()] if of_class else [], [HoldFunction()])) if wrapped
            else Both(True, append([Load()], [FirstIsReceiver()] if bound else []))
        )
    )


def call(same: Bool, named: Bool, pending: Bool, handled: Bool, raised: Bool) -> And[Bool, list[Event]]:
    """``_call_with_class_of_root``. Yes: its status is that of a call."""
    return (
        (
            Both(True, append([OpenHeld(), PutHeld(), EmptyResult()], append([CallHeldNamed()] if named else [CallHeld()], [ClearHeld(), CloseHeld()]))) if pending
            else (
                (
                    Both(True, append([TryNamed()] if named else [Try()], [ClearResult()])) if raised
                    else Both(True, append([TryNamed()] if named else [Try()], [PutResult(), DropClass()]))
                ) if handled
                else Both(True, append([TryNamed()] if named else [Try()], append([OpenHeld(), PutHeld(), EmptyResult()], append([CallHeldNamed()] if named else [CallHeld()], [ClearHeld(), CloseHeld()]))))
            )
        ) if same
        else Both(False, [Refuse()])
    )
