"""How a process with one thread reads and appends an item of a list, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_lone_list``. Do not edit: change the
runtime and write it again. The process has one thread and GC0 with plain
settings, no switch of the collector waits, the log is off and a list is as long
as it says. A function answers whether it has the item or the append is done,
with the list of what it did. The questions:

``address``: the list is neither NULL nor an immediate; ``listed``: it is a list;
``leaving``: it is being deallocated; ``negative``: the place counts from the end;
``before`` and ``after``: it is before the first item, after the last;
``raising``: the caller wants an exception for that; ``full``: the list has no
room; ``some``: the item is not NULL; ``small``: it is an immediate; ``ordinary``:
its type is one that is counted here; ``dying``, ``lasting``, ``dead``: it is being
deallocated, is immortal, has no reference. Of a caller: ``taken``: the short way
had an item; ``sequence``: the object is a builtin sequence.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Event(Data):
    pass


@dataclass(frozen=True)
class Up(Event):
    """The count of the item is one more."""


@dataclass(frozen=True)
class Put(Event):
    """The place after the last item has it."""


@dataclass(frozen=True)
class Longer(Event):
    """The list has one item more."""


@dataclass(frozen=True)
class Grow(Event):
    """The items get another place."""


@dataclass(frozen=True)
class Raise(Event):
    """IndexError is raised."""


@dataclass(frozen=True)
class Next(Event):
    """The loop goes on with the next place."""


@dataclass(frozen=True)
class End(Event):
    """The loop is over."""


@dataclass(frozen=True)
class Other(Event):
    """Something else decides."""


def item_alone(address: Bool, listed: Bool, leaving: Bool, negative: Bool, before: Bool, after: Bool, some: Bool, small: Bool, ordinary: Bool, dying: Bool, lasting: Bool, dead: Bool) -> And[Bool, list[Event]]:
    """``pcc_list_item_alone``."""
    return (
        (
            (
                Both(False, []) if leaving
                else (
                    (
                        Both(False, []) if before
                        else (
                            Both(True, []) if small
                            else (
                                (
                                    (
                                        Both(False, []) if dying
                                        else Both(True, []) if lasting else Both(False, []) if dead else Both(True, [Up()])
                                    ) if ordinary
                                    else Both(False, [])
                                ) if some
                                else Both(False, [])
                            )
                        )
                    ) if negative
                    else (
                        Both(False, []) if after
                        else (
                            Both(True, []) if small
                            else (
                                (
                                    (
                                        Both(False, []) if dying
                                        else Both(True, []) if lasting else Both(False, []) if dead else Both(True, [Up()])
                                    ) if ordinary
                                    else Both(False, [])
                                ) if some
                                else Both(False, [])
                            )
                        )
                    )
                )
            ) if listed
            else Both(False, [])
        ) if address
        else Both(False, [])
    )


def item(leaving: Bool, negative: Bool, before: Bool, after: Bool, raising: Bool, some: Bool, small: Bool, ordinary: Bool, dying: Bool, lasting: Bool, dead: Bool) -> And[Bool, list[Event]]:
    """The read of an item under the lock of the list: ``_list_get_gc0``."""
    return (
        Both(False, []) if leaving
        else (
            (
                Both(False, [Raise()] if raising else []) if before
                else (
                    (
                        Both(True, []) if small
                        else (
                            (Both(False, []) if dying else Both(True, []) if lasting else Both(False, []) if dead else Both(True, [Up()])) if ordinary
                            else Both(False, [])
                        )
                    ) if some
                    else Both(True, [])
                )
            ) if negative
            else (
                Both(False, [Raise()] if raising else []) if after
                else (
                    (
                        Both(True, []) if small
                        else (
                            (Both(False, []) if dying else Both(True, []) if lasting else Both(False, []) if dead else Both(True, [Up()])) if ordinary
                            else Both(False, [])
                        )
                    ) if some
                    else Both(True, [])
                )
            )
        )
    )


def append_alone(address: Bool, listed: Bool, leaving: Bool, full: Bool, some: Bool, small: Bool, ordinary: Bool, dying: Bool, lasting: Bool, dead: Bool) -> And[Bool, list[Event]]:
    """``pcc_list_append_alone``."""
    return (
        (
            (
                (
                    Both(False, []) if leaving
                    else (
                        Both(False, []) if full
                        else (
                            Both(True, [Put(), Longer()]) if small
                            else (
                                (
                                    Both(False, []) if dying
                                    else (
                                        Both(True, [Put(), Longer()]) if lasting
                                        else Both(False, []) if dead else Both(True, [Up(), Put(), Longer()])
                                    )
                                ) if ordinary
                                else Both(False, [])
                            )
                        )
                    )
                ) if listed
                else Both(False, [])
            ) if address
            else Both(False, [])
        ) if some
        else Both(False, [])
    )


def append_item(leaving: Bool, full: Bool, some: Bool, small: Bool, ordinary: Bool, dying: Bool, lasting: Bool, dead: Bool) -> And[Bool, list[Event]]:
    """The append under the lock of the list: ``_append_existing_capacity_gc0``."""
    return (
        Both(False, []) if leaving
        else (
            Both(False, [Grow()]) if full
            else (
                (
                    Both(True, append([Put()], [Longer()])) if small
                    else (
                        (
                            Both(False, []) if dying
                            else (
                                Both(True, append([Put()], [Longer()])) if lasting
                                else Both(False, []) if dead else Both(True, append([Up(), Put()], [Longer()]))
                            )
                        ) if ordinary
                        else Both(False, [])
                    )
                ) if some
                else Both(True, append([Put()], [Longer()]))
            )
        )
    )


def step_alone(taken: Bool) -> And[Bool, list[Event]]:
    """``py_obj_private_for_next`` up to where the ordinary way begins."""
    return Both(True, [Next()]) if taken else Both(False, [])


def step(listed: Bool, after: Bool) -> And[Bool, list[Event]]:
    """The step of a loop from there: ``py_obj_private_for_next``."""
    return (Both(False, [End()]) if after else Both(True, [Next()])) if listed else Both(False, [Other()])


def subscript_alone(taken: Bool) -> And[Bool, list[Event]]:
    """``py_obj_subscript`` up to where the ordinary way begins."""
    return Both(True, []) if taken else Both(False, [])


def subscript(listed: Bool) -> And[Bool, list[Event]]:
    """A subscript from there: ``py_obj_subscript``."""
    return Both(True, []) if listed else Both(False, [Other(), Raise()])
