"""How a file is closed when nothing refers to it, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_file_retirement``. Do not edit: change
the runtime and write it again. A function answers its result, or True where
it has none, with the list of what it does. The questions:

``finalized``: the header says that the finalizer has run; ``other``: the
object is no file of the runtime; ``library``: another object does the work of
the file; ``detached``: the file has given its lower file away; ``closed``: its
own word says so; ``lower``: there is a file below; ``stream``: it names a C stream.

This projection is for inactive retirement; linked reservation and active
operation exclusion have separate proofs. Left out: the decoder that a
closed file frees, the count of finalizers that
ran, and that the exception's place starts empty.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Event(Data):
    pass


@dataclass(frozen=True)
class Mark(Event):
    """The header says that the finalizer has run."""


@dataclass(frozen=True)
class Swap(Event):
    """The exception on its way and the kept one change places."""


@dataclass(frozen=True)
class Close(Event):
    """``_file_close`` with a report."""


@dataclass(frozen=True)
class Report(Event):
    """An exception goes to sys.unraisablehook and is gone."""


@dataclass(frozen=True)
class CloseOther(Event):
    """The ``close`` of the object that does the work."""


@dataclass(frozen=True)
class SayDetached(Event):
    """ValueError."""


@dataclass(frozen=True)
class Shut(Event):
    """The file's word says that it is closed."""


@dataclass(frozen=True)
class DropStream(Event):
    """The file names no stream any more."""


@dataclass(frozen=True)
class CloseLower(Event):
    """``_file_close`` of the file below."""


@dataclass(frozen=True)
class Flush(Event):
    """What is written goes out."""


@dataclass(frozen=True)
class CloseStream(Event):
    """``fclose``."""


@dataclass(frozen=True)
class Alive(Event):
    """The header does not say that the object is being freed."""


@dataclass(frozen=True)
class One(Event):
    """The count goes up."""


@dataclass(frozen=True)
class Finalize(Event):
    """``py_file_finalize``."""


@dataclass(frozen=True)
class Zero(Event):
    """The count goes down, or the process stops if that is not to 0."""


@dataclass(frozen=True)
class Dying(Event):
    """The header says that the object is being freed."""


@dataclass(frozen=True)
class FreeTexts(Event):
    """The texts that open was given are freed."""


@dataclass(frozen=True)
class ReleaseLower(Event):
    """The reference to the file below is given back."""


@dataclass(frozen=True)
class ReleaseDict(Event):
    """That to the attributes is."""


@dataclass(frozen=True)
class ReleaseLinked(Event):
    """The pending linked wrapper owner is given back."""


@dataclass(frozen=True)
class Free(Event):
    """The memory of the object is freed."""


@dataclass(frozen=True)
class Dispatch(Event):
    """``py_user_del_dispatch``."""


@dataclass(frozen=True)
class Dealloc(Event):
    """``py_dealloc_file``."""


def pending(finalized: Bool, detached: Bool, closed: Bool) -> And[Bool, list[Event]]:
    """``py_file_finalize_pending``."""
    return Both(False, []) if finalized else Both(False, []) if closed else Both(False, []) if detached else Both(True, [])


def finalize(finalized: Bool, detached: Bool, closed: Bool) -> And[Bool, list[Event]]:
    """``py_file_finalize``."""
    return (
        Both(True, []) if finalized
        else Both(True, []) if closed else Both(True, []) if detached else Both(True, [Mark(), Swap(), Close(), Report(), Swap()])
    )


def close_file(other: Bool, library: Bool, detached: Bool, closed: Bool, lower: Bool, stream: Bool) -> And[Bool, list[Event]]:
    """``_file_close``, which the finalizer asks to report."""
    return (
        Both(True, [CloseOther()]) if other
        else (
            Both(True, [SayDetached()]) if detached
            else (
                Both(True, []) if closed
                else (
                    Both(True, append([Shut()], append([DropStream()] if lower else [DropStream()] if stream else [], [CloseOther()] if lower else []))) if library
                    else (
                        Both(True, append([Shut()], append([DropStream()] if lower else [DropStream()] if stream else [], [CloseLower()]))) if lower
                        else (
                            Both(True, append([Shut()], append([DropStream()] if lower else [DropStream()] if stream else [], [Flush(), CloseStream()]))) if stream
                            else Both(True, append([Shut()], [DropStream()] if lower else [DropStream()] if stream else []))
                        )
                    )
                )
            )
        )
    )


def dealloc(finalized: Bool, detached: Bool, closed: Bool) -> And[Bool, list[Event]]:
    """``py_dealloc_file``."""
    return Both(True, append([] if finalized else [] if closed else [] if detached else [Alive(), One(), Finalize(), Zero(), Dying()], [FreeTexts(), ReleaseLower(), ReleaseDict(), ReleaseLinked(), Free()]))


def collector_asks(finalized: Bool, detached: Bool, closed: Bool) -> And[Bool, list[Event]]:
    """``py_user_del_pending`` for a file."""
    return Both(False, []) if finalized else Both(False, []) if closed else Both(False, []) if detached else Both(True, [])


def dispatch() -> And[Bool, list[Event]]:
    """``py_user_del_dispatch`` for a file."""
    return Both(True, [Finalize()])


def finalize_round() -> And[Bool, list[Event]]:
    """What ``_maybe_finalize_unreachable`` does with a file of its batch."""
    return Both(True, [Dispatch()])


def dispose() -> And[Bool, list[Event]]:
    """``_dealloc_unreachable`` for a file."""
    return Both(True, [Dealloc()])


def new_lower(closed: Bool, stream: Bool) -> And[Bool, Bool]:
    """Whether the successfully promoted lower layer is closed and names the stream, from the current parent state."""
    return Both(closed, stream)
