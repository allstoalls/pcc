"""What a thread's exit does to its ID and its young log, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_admission``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Cons, List, Nil
from pcc.proof.runtime import Bool, Data


class Event(Data):
    pass


@dataclass(frozen=True)
class MayLog(Event):
    """A call that can track objects, or not."""


@dataclass(frozen=True)
class DropLog(Event):
    """The thread gives its young log up."""


@dataclass(frozen=True)
class DropIdentity(Event):
    """The thread's ID becomes zero, if the branch around it is taken."""


def refused(log: Bool, identity: Bool) -> Bool:
    """The guard of ``py_gc_track`` and ``py_gc_untrack``."""
    return (not log) and (not identity)


def thread_exit() -> List[Event]:
    return Cons(MayLog(), Cons(DropLog(), Cons(DropIdentity(), Nil())))
