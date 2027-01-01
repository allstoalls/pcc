"""How the only thread tells the collector of an object and takes it back, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_lone_tracking``. Do not edit: change
the runtime and write it again. A function answers whether it did its work,
with the list of what it did. The questions:

``known``: the thread has a log, and the word for the only thread has it too;
``built``: the collector has nodes for the objects at the moment; ``viewed``:
or those of a full collection in parts; ``tracked``, ``immortal``, ``young``:
the flags of the object; ``room``: one more entry fits in the current chunk of
the log; ``last``: that one makes its length a multiple of 64; ``two``: the
chunk has two entries or more; ``newest``, ``second``: the last entry is the
object, or the one before it; ``full``: 64 changes of the count wait in the
word of the thread; ``rising``: they are new objects.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Event(Data):
    pass


@dataclass(frozen=True)
class Flag(Event):
    """The object has the flags of a young object that the collector knows."""


@dataclass(frozen=True)
class Clear(Event):
    """It does not have the first of them any more."""


@dataclass(frozen=True)
class Up(Event):
    """The shared count has one more."""


@dataclass(frozen=True)
class Down(Event):
    """The shared count has one less."""


@dataclass(frozen=True)
class OwnUp(Event):
    """The changes that the thread has not published have one more."""


@dataclass(frozen=True)
class OwnDown(Event):
    """They have one less."""


@dataclass(frozen=True)
class Publish(Event):
    """They are added to the shared count."""


@dataclass(frozen=True)
class Ask(Event):
    """The thread asks whether a collection is due."""


@dataclass(frozen=True)
class Write(Event):
    """The object is the last entry of the current chunk of the log."""


@dataclass(frozen=True)
class Over(Event):
    """The last entry is stored over the one before it."""


@dataclass(frozen=True)
class Shorter(Event):
    """The last entry is dropped."""


@dataclass(frozen=True)
class Forget(Event):
    """``_young_log_forget`` takes the object out of the log, if it is one of the last four entries."""


@dataclass(frozen=True)
class Chunk(Event):
    """The log goes on in another chunk, or is given up."""


@dataclass(frozen=True)
class Node(Event):
    """The node of the object is made or taken away."""


class Step(Data):
    """A store of the thread's own word, or of the one for the only thread."""


@dataclass(frozen=True)
class Begins(Step):
    """Its own word, which had nothing, has what the thread has made."""


@dataclass(frozen=True)
class Ends(Step):
    """Its own word has nothing."""


@dataclass(frozen=True)
class Learns(Step):
    """The other has what its own word has."""


@dataclass(frozen=True)
class Forgets(Step):
    """The other has nothing."""


def track_alone(known: Bool, built: Bool, tracked: Bool, immortal: Bool, room: Bool, last: Bool) -> And[Bool, list[Event]]:
    """``py_gc_track`` up to ``_track_shared``, where the long way begins."""
    return (
        (
            Both(False, []) if built
            else (
                Both(False, []) if tracked or immortal
                else (Both(False, []) if last else Both(True, [Flag(), Up(), Write()])) if room else Both(False, [])
            )
        ) if known
        else Both(False, [])
    )


def untrack_alone(known: Bool, built: Bool, viewed: Bool, tracked: Bool, young: Bool, two: Bool, newest: Bool, second: Bool) -> And[Bool, list[Event]]:
    """``py_gc_untrack`` up to ``_untrack_shared``, where the long way begins."""
    return (
        (
            Both(False, []) if built
            else (
                Both(False, []) if viewed
                else (
                    (
                        (
                            Both(True, [Shorter(), Clear(), Down()]) if two and newest
                            else (Both(True, [Over(), Shorter(), Clear(), Down()]) if second else Both(False, [])) if two else Both(False, [])
                        ) if young
                        else Both(True, [Clear(), Down()])
                    ) if tracked
                    else Both(True, [])
                )
            )
        ) if known
        else Both(False, [])
    )


def track(known: Bool, built: Bool, tracked: Bool, immortal: Bool, room: Bool, last: Bool, full: Bool, rising: Bool) -> And[Bool, list[Event]]:
    """``_track_shared``, where ``py_gc_track`` goes on."""
    return (
        Both(True, append(([Ask()] if last else []) if known else [], [Node()])) if built
        else Both(True, append(([Ask()] if last else []) if known else [], append([Flag()], [] if tracked or immortal else append(append([OwnUp(), Publish()], [Ask()] if rising else []) if full else [OwnUp()], ([Write()] if room else [Chunk()]) if known else [Chunk()]))))
    )


def untrack(built: Bool, viewed: Bool, tracked: Bool, young: Bool, full: Bool, rising: Bool) -> And[Bool, list[Event]]:
    """``_untrack_shared``, where ``py_gc_untrack`` goes on."""
    return (
        Both(True, [Node()]) if built
        else (
            Both(True, [Node()]) if viewed
            else Both(True, append([Clear()], append(append([OwnDown(), Publish()], [Ask()] if rising else []) if full else [OwnDown()], [Forget()] if young else []) if tracked else []))
        )
    )


def logs() -> list[list[Step]]:
    """The functions that store ``pcc_tls_young_log_chunk`` or ``pcc_alone_young_log``."""
    return [
        [Learns()],  # _track_shared
        [Begins()],  # _young_log_note
        [Ends(), Forgets()],  # _young_log_thread_exit
    ]


def magazines() -> list[list[Step]]:
    """The functions that store ``pcc_allocator_object_magazine`` or ``pcc_allocator_alone_magazine``."""
    return [
        [Begins()],  # _object_magazine_current
        [Ends(), Forgets()],  # pcc_allocator_thread_cache_drain
        [Learns()],  # pcc_allocator_find_alone_magazine
    ]
