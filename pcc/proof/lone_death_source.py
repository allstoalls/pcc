"""What happens when an object dies in a process with one thread, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_lone_death``. Do not edit: change the
runtime and write it again. The process has one thread and GC0 with plain
settings, the log is off, and the object is dead: its count is 0 and the flag
that says so is set. A function answers whether it did its work, with the list
of what it did. The questions:

``immortal``: the flag of an object that never dies; ``plain``: a tag of the
runtime's own types or of a class, no task and no type of an extension;
``taken``: ``pcc_dealloc_alone`` does its work. Of what a holder has in a
place: ``empty``: nothing; ``small``: an int in the word itself; ``dead``: the
flag of a dead object; ``shared``: a count above 1.
``weak``, ``tracked``: the flags of the object; ``special``: a str or an int
that the runtime keeps in a table or that has more memory of its own.
``switching``: a switch of the collector is under way.
``exact``: the address is that of a cell for objects, as one of the two caches
(``near``, ``legacy``) or the descriptor (``bound``) says; ``live``: the word
of the cell says so; ``compact``: which of the two layouts it has.
``frees``: ``pcc_gc_free_terminal_leaf`` does. ``deep``: more than 48 deaths
are open; ``defers``: this type waits for them; ``outermost``: none was open.
``references``: some weak reference was ever made. ``magazine``: the thread
has a cache of cells; ``traced``: allocations are traced; ``poisoned``: the
cell was freed before; ``large``: it has more than 128 bytes; ``full``: its
list in the cache has no room for one more.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Tag(Data):
    """The types that the short way takes."""


@dataclass(frozen=True)
class Str(Tag):
    pass


@dataclass(frozen=True)
class Int(Tag):
    pass


@dataclass(frozen=True)
class Float(Tag):
    pass


@dataclass(frozen=True)
class Bytes(Tag):
    pass


@dataclass(frozen=True)
class Complex(Tag):
    pass


@dataclass(frozen=True)
class Tuple(Tag):
    pass


@dataclass(frozen=True)
class List(Tag):
    pass


@dataclass(frozen=True)
class Exc(Tag):
    pass


@dataclass(frozen=True)
class Dict(Tag):
    pass


def is_str(tag: Tag) -> Bool:
    match tag:
        case Str():
            return True
        case _:
            return False


def is_int(tag: Tag) -> Bool:
    match tag:
        case Int():
            return True
        case _:
            return False


def is_float(tag: Tag) -> Bool:
    match tag:
        case Float():
            return True
        case _:
            return False


def is_bytes(tag: Tag) -> Bool:
    match tag:
        case Bytes():
            return True
        case _:
            return False


def is_complex(tag: Tag) -> Bool:
    match tag:
        case Complex():
            return True
        case _:
            return False


def is_tuple(tag: Tag) -> Bool:
    match tag:
        case Tuple():
            return True
        case _:
            return False


def is_list(tag: Tag) -> Bool:
    match tag:
        case List():
            return True
        case _:
            return False


def is_exc(tag: Tag) -> Bool:
    match tag:
        case Exc():
            return True
        case _:
            return False


def is_dict(tag: Tag) -> Bool:
    match tag:
        case Dict():
            return True
        case _:
            return False


class Event(Data):
    pass


@dataclass(frozen=True)
class Clear(Event):
    """The weak references to the object are cleared."""


@dataclass(frozen=True)
class Note(Event):
    """The death is noted where a list asks for it."""


@dataclass(frozen=True)
class Untrack(Event):
    """The collector forgets the object."""


@dataclass(frozen=True)
class Deeper(Event):
    """One more death is open."""


@dataclass(frozen=True)
class Back(Event):
    """One less."""


@dataclass(frozen=True)
class Items(Event):
    """The object lets go of what it holds, and its memory is freed."""


@dataclass(frozen=True)
class Drain(Event):
    """The deaths that waited follow."""


@dataclass(frozen=True)
class Leaf(Event):
    """The memory of an object without items is freed in one step."""


@dataclass(frozen=True)
class Other(Event):
    """Anything else."""


@dataclass(frozen=True)
class Retire(Event):
    """The word of the cell says that it is free."""


@dataclass(frozen=True)
class Account(Event):
    """The bytes are taken off the counts."""


@dataclass(frozen=True)
class Trace(Event):
    """The free is traced."""


@dataclass(frozen=True)
class Zero(Event):
    """The count becomes 0."""


@dataclass(frozen=True)
class Dead(Event):
    """The flag of a dead object is set."""


@dataclass(frozen=True)
class Died(Event):
    """``pcc_dealloc_alone`` has done its work."""


@dataclass(frozen=True)
class Finish(Event):
    """``_finish_dead`` does it."""


@dataclass(frozen=True)
class Whole(Event):
    """``_py_decref_checked_tail`` does it all."""


@dataclass(frozen=True)
class Less(Event):
    """The count is one less."""


@dataclass(frozen=True)
class Poison(Event):
    """The cell is marked as freed."""


@dataclass(frozen=True)
class Put(Event):
    """The cell goes back to the cache of the thread."""


def last_alone(immortal: Bool, plain: Bool, taken: Bool) -> And[Bool, list[Event]]:
    """``_py_decref_checked_tail`` for the last reference, on its short way."""
    return Both(False, []) if immortal else Both(True, append([Zero(), Dead()], [Died()] if taken else [Finish()])) if plain else Both(False, [])


def last(immortal: Bool, taken: Bool) -> And[Bool, list[Event]]:
    """``_py_decref_checked_tail`` for the last reference to an object with such a tag, as if it had no short way."""
    return Both(True, []) if immortal else Both(True, append([Zero()], append([Dead()], [Died()] if taken else [Finish()])))


def ends_alone(immortal: Bool, weak: Bool, tracked: Bool, special: Bool, switching: Bool, near: Bool, legacy: Bool, bound: Bool, live: Bool, magazine: Bool, traced: Bool, poisoned: Bool, tag: Tag) -> And[Bool, list[Event]]:
    """``_end_alone`` for the last reference to an object with such a tag, a tuple or list where ``_end_sequence_alone`` leaves it to the long way."""
    return (
        (
            Both(True, [Whole()]) if immortal or weak or tracked or special
            else (
                Both(True, [Whole()]) if switching
                else (
                    (
                        (
                            (
                                (
                                    Both(True, [Whole()]) if poisoned
                                    else Both(True, append([Retire(), Account()], append([Trace()], [Poison(), Put()])))
                                ) if live
                                else Both(True, [Whole()])
                            ) if near
                            else (
                                (
                                    (
                                        Both(True, [Whole()]) if poisoned
                                        else Both(True, append([Retire(), Account()], append([Trace()], [Poison(), Put()])))
                                    ) if live
                                    else Both(True, [Whole()])
                                ) if legacy
                                else (
                                    (
                                        (
                                            Both(True, [Whole()]) if poisoned
                                            else Both(True, append([Retire(), Account()], append([Trace()], [Poison(), Put()])))
                                        ) if live
                                        else Both(True, [Whole()])
                                    ) if bound
                                    else Both(True, [Whole()])
                                )
                            )
                        ) if traced
                        else (
                            (
                                (Both(True, [Whole()]) if poisoned else Both(True, [Retire(), Account(), Poison(), Put()])) if live
                                else Both(True, [Whole()])
                            ) if near
                            else (
                                (
                                    (Both(True, [Whole()]) if poisoned else Both(True, [Retire(), Account(), Poison(), Put()])) if live
                                    else Both(True, [Whole()])
                                ) if legacy
                                else (
                                    (
                                        (Both(True, [Whole()]) if poisoned else Both(True, [Retire(), Account(), Poison(), Put()])) if live
                                        else Both(True, [Whole()])
                                    ) if bound
                                    else Both(True, [Whole()])
                                )
                            )
                        )
                    ) if magazine
                    else Both(True, [Whole()])
                )
            )
        ) if is_str(tag)
        else (
            (
                Both(True, [Whole()]) if immortal or weak or tracked or special
                else (
                    Both(True, [Whole()]) if switching
                    else (
                        (
                            (
                                (
                                    (
                                        Both(True, [Whole()]) if poisoned
                                        else Both(True, append([Retire(), Account()], append([Trace()], [Poison(), Put()])))
                                    ) if live
                                    else Both(True, [Whole()])
                                ) if near
                                else (
                                    (
                                        (
                                            Both(True, [Whole()]) if poisoned
                                            else Both(True, append([Retire(), Account()], append([Trace()], [Poison(), Put()])))
                                        ) if live
                                        else Both(True, [Whole()])
                                    ) if legacy
                                    else (
                                        (
                                            (
                                                Both(True, [Whole()]) if poisoned
                                                else Both(True, append([Retire(), Account()], append([Trace()], [Poison(), Put()])))
                                            ) if live
                                            else Both(True, [Whole()])
                                        ) if bound
                                        else Both(True, [Whole()])
                                    )
                                )
                            ) if traced
                            else (
                                (
                                    (Both(True, [Whole()]) if poisoned else Both(True, [Retire(), Account(), Poison(), Put()])) if live
                                    else Both(True, [Whole()])
                                ) if near
                                else (
                                    (
                                        (Both(True, [Whole()]) if poisoned else Both(True, [Retire(), Account(), Poison(), Put()])) if live
                                        else Both(True, [Whole()])
                                    ) if legacy
                                    else (
                                        (
                                            (Both(True, [Whole()]) if poisoned else Both(True, [Retire(), Account(), Poison(), Put()])) if live
                                            else Both(True, [Whole()])
                                        ) if bound
                                        else Both(True, [Whole()])
                                    )
                                )
                            )
                        ) if magazine
                        else Both(True, [Whole()])
                    )
                )
            ) if is_int(tag)
            else (
                (
                    Both(True, [Whole()]) if immortal or weak or tracked or special
                    else (
                        Both(True, [Whole()]) if switching
                        else (
                            (
                                (
                                    (
                                        (
                                            Both(True, [Whole()]) if poisoned
                                            else Both(True, append([Retire(), Account()], append([Trace()], [Poison(), Put()])))
                                        ) if live
                                        else Both(True, [Whole()])
                                    ) if near
                                    else (
                                        (
                                            (
                                                Both(True, [Whole()]) if poisoned
                                                else Both(True, append([Retire(), Account()], append([Trace()], [Poison(), Put()])))
                                            ) if live
                                            else Both(True, [Whole()])
                                        ) if legacy
                                        else (
                                            (
                                                (
                                                    Both(True, [Whole()]) if poisoned
                                                    else Both(True, append([Retire(), Account()], append([Trace()], [Poison(), Put()])))
                                                ) if live
                                                else Both(True, [Whole()])
                                            ) if bound
                                            else Both(True, [Whole()])
                                        )
                                    )
                                ) if traced
                                else (
                                    (
                                        (Both(True, [Whole()]) if poisoned else Both(True, [Retire(), Account(), Poison(), Put()])) if live
                                        else Both(True, [Whole()])
                                    ) if near
                                    else (
                                        (
                                            (Both(True, [Whole()]) if poisoned else Both(True, [Retire(), Account(), Poison(), Put()])) if live
                                            else Both(True, [Whole()])
                                        ) if legacy
                                        else (
                                            (
                                                (Both(True, [Whole()]) if poisoned else Both(True, [Retire(), Account(), Poison(), Put()])) if live
                                                else Both(True, [Whole()])
                                            ) if bound
                                            else Both(True, [Whole()])
                                        )
                                    )
                                )
                            ) if magazine
                            else Both(True, [Whole()])
                        )
                    )
                ) if is_float(tag)
                else (
                    (
                        Both(True, [Whole()]) if immortal or weak or tracked or special
                        else (
                            Both(True, [Whole()]) if switching
                            else (
                                (
                                    (
                                        (
                                            (
                                                Both(True, [Whole()]) if poisoned
                                                else Both(True, append([Retire(), Account()], append([Trace()], [Poison(), Put()])))
                                            ) if live
                                            else Both(True, [Whole()])
                                        ) if near
                                        else (
                                            (
                                                (
                                                    Both(True, [Whole()]) if poisoned
                                                    else Both(True, append([Retire(), Account()], append([Trace()], [Poison(), Put()])))
                                                ) if live
                                                else Both(True, [Whole()])
                                            ) if legacy
                                            else (
                                                (
                                                    (
                                                        Both(True, [Whole()]) if poisoned
                                                        else Both(True, append([Retire(), Account()], append([Trace()], [Poison(), Put()])))
                                                    ) if live
                                                    else Both(True, [Whole()])
                                                ) if bound
                                                else Both(True, [Whole()])
                                            )
                                        )
                                    ) if traced
                                    else (
                                        (
                                            (Both(True, [Whole()]) if poisoned else Both(True, [Retire(), Account(), Poison(), Put()])) if live
                                            else Both(True, [Whole()])
                                        ) if near
                                        else (
                                            (
                                                (Both(True, [Whole()]) if poisoned else Both(True, [Retire(), Account(), Poison(), Put()])) if live
                                                else Both(True, [Whole()])
                                            ) if legacy
                                            else (
                                                (
                                                    (
                                                        Both(True, [Whole()]) if poisoned
                                                        else Both(True, [Retire(), Account(), Poison(), Put()])
                                                    ) if live
                                                    else Both(True, [Whole()])
                                                ) if bound
                                                else Both(True, [Whole()])
                                            )
                                        )
                                    )
                                ) if magazine
                                else Both(True, [Whole()])
                            )
                        )
                    ) if is_bytes(tag)
                    else (
                        (
                            Both(True, [Whole()]) if immortal or weak or tracked or special
                            else (
                                Both(True, [Whole()]) if switching
                                else (
                                    (
                                        (
                                            (
                                                (
                                                    Both(True, [Whole()]) if poisoned
                                                    else Both(True, append([Retire(), Account()], append([Trace()], [Poison(), Put()])))
                                                ) if live
                                                else Both(True, [Whole()])
                                            ) if near
                                            else (
                                                (
                                                    (
                                                        Both(True, [Whole()]) if poisoned
                                                        else Both(True, append([Retire(), Account()], append([Trace()], [Poison(), Put()])))
                                                    ) if live
                                                    else Both(True, [Whole()])
                                                ) if legacy
                                                else (
                                                    (
                                                        (
                                                            Both(True, [Whole()]) if poisoned
                                                            else Both(True, append([Retire(), Account()], append([Trace()], [Poison(), Put()])))
                                                        ) if live
                                                        else Both(True, [Whole()])
                                                    ) if bound
                                                    else Both(True, [Whole()])
                                                )
                                            )
                                        ) if traced
                                        else (
                                            (
                                                (Both(True, [Whole()]) if poisoned else Both(True, [Retire(), Account(), Poison(), Put()])) if live
                                                else Both(True, [Whole()])
                                            ) if near
                                            else (
                                                (
                                                    (
                                                        Both(True, [Whole()]) if poisoned
                                                        else Both(True, [Retire(), Account(), Poison(), Put()])
                                                    ) if live
                                                    else Both(True, [Whole()])
                                                ) if legacy
                                                else (
                                                    (
                                                        (
                                                            Both(True, [Whole()]) if poisoned
                                                            else Both(True, [Retire(), Account(), Poison(), Put()])
                                                        ) if live
                                                        else Both(True, [Whole()])
                                                    ) if bound
                                                    else Both(True, [Whole()])
                                                )
                                            )
                                        )
                                    ) if magazine
                                    else Both(True, [Whole()])
                                )
                            )
                        ) if is_complex(tag)
                        else Both(True, [Whole()])
                    )
                )
            )
        )
    )


def dies_alone(weak: Bool, tracked: Bool, special: Bool, switching: Bool, exact: Bool, live: Bool, frees: Bool, deep: Bool, outermost: Bool, tag: Tag) -> And[Bool, list[Event]]:
    """``pcc_dealloc_alone``."""
    return (
        Both(False, []) if weak
        else (
            (Both(False, []) if tracked or special else Both(True, [Leaf()]) if frees else Both(False, [])) if is_str(tag)
            else (
                (Both(False, []) if tracked or special else Both(True, [Leaf()]) if frees else Both(False, [])) if is_int(tag)
                else (
                    (Both(False, []) if tracked or special else Both(True, [Leaf()]) if frees else Both(False, [])) if is_float(tag)
                    else (
                        (Both(False, []) if tracked or special else Both(True, [Leaf()]) if frees else Both(False, [])) if is_bytes(tag)
                        else (
                            (Both(False, []) if tracked or special else Both(True, [Leaf()]) if frees else Both(False, [])) if is_complex(tag)
                            else (
                                (
                                    Both(False, []) if deep
                                    else (
                                        Both(False, []) if switching
                                        else (
                                            Both(True, append([Untrack()] if tracked else [], append([Deeper()], append([Items()], append([Drain()] if outermost else [], [Back()]))))) if exact and live
                                            else Both(False, [])
                                        )
                                    )
                                ) if is_tuple(tag)
                                else (
                                    (
                                        Both(False, []) if deep
                                        else (
                                            Both(False, []) if switching
                                            else (
                                                Both(True, append([Untrack()] if tracked else [], append([Deeper()], append([Items()], append([Drain()] if outermost else [], [Back()]))))) if exact and live
                                                else Both(False, [])
                                            )
                                        )
                                    ) if is_list(tag)
                                    else (
                                        (
                                            Both(False, []) if deep
                                            else (
                                                Both(False, []) if switching
                                                else (
                                                    Both(True, append([Untrack()] if tracked else [], append([Deeper()], append([Items()], append([Drain()] if outermost else [], [Back()]))))) if exact and live
                                                    else Both(False, [])
                                                )
                                            )
                                        ) if is_exc(tag)
                                        else (
                                            (
                                                Both(False, []) if deep
                                                else (
                                                    Both(False, []) if switching
                                                    else (
                                                        Both(True, append([Untrack()] if tracked else [], append([Deeper()], append([Items()], append([Drain()] if outermost else [], [Back()]))))) if exact and live
                                                        else Both(False, [])
                                                    )
                                                )
                                            ) if is_dict(tag)
                                            else Both(False, [])
                                        )
                                    )
                                )
                            )
                        )
                    )
                )
            )
        )
    )


def dies(weak: Bool, tracked: Bool, special: Bool, switching: Bool, exact: Bool, live: Bool, frees: Bool, deep: Bool, outermost: Bool, references: Bool, defers: Bool, tag: Tag) -> And[Bool, list[Event]]:
    """``_finish_dead``, which follows where ``pcc_dealloc_alone`` declines."""
    return (
        (
            Both(True, append(([Clear()] if weak else []) if references else [], append([Note()] if switching else [] if exact and live else [Note()], append([Untrack()] if tracked else [], ([] if defers else append([Deeper()], append([Other()], append([Drain()] if outermost else [], [Back()])))) if deep else append([Deeper()], append([Other()], append([Drain()] if outermost else [], [Back()]))))))) if tracked or special
            else (
                Both(True, append(([Clear()] if weak else []) if references else [], [Leaf()])) if frees
                else Both(True, append(([Clear()] if weak else []) if references else [], append([Note()] if switching else [] if exact and live else [Note()], append([Untrack()] if tracked else [], ([] if defers else append([Deeper()], append([Other()], append([Drain()] if outermost else [], [Back()])))) if deep else append([Deeper()], append([Other()], append([Drain()] if outermost else [], [Back()])))))))
            )
        ) if is_str(tag)
        else (
            (
                Both(True, append(([Clear()] if weak else []) if references else [], append([Note()] if switching else [] if exact and live else [Note()], append([Untrack()] if tracked else [], ([] if defers else append([Deeper()], append([Other()], append([Drain()] if outermost else [], [Back()])))) if deep else append([Deeper()], append([Other()], append([Drain()] if outermost else [], [Back()]))))))) if tracked or special
                else (
                    Both(True, append(([Clear()] if weak else []) if references else [], [Leaf()])) if frees
                    else Both(True, append(([Clear()] if weak else []) if references else [], append([Note()] if switching else [] if exact and live else [Note()], append([Untrack()] if tracked else [], ([] if defers else append([Deeper()], append([Other()], append([Drain()] if outermost else [], [Back()])))) if deep else append([Deeper()], append([Other()], append([Drain()] if outermost else [], [Back()])))))))
                )
            ) if is_float(tag)
            else (
                (
                    Both(True, append(([Clear()] if weak else []) if references else [], append([Note()] if switching else [] if exact and live else [Note()], append([Untrack()] if tracked else [], ([] if defers else append([Deeper()], append([Other()], append([Drain()] if outermost else [], [Back()])))) if deep else append([Deeper()], append([Other()], append([Drain()] if outermost else [], [Back()]))))))) if tracked or special
                    else (
                        Both(True, append(([Clear()] if weak else []) if references else [], [Leaf()])) if frees
                        else Both(True, append(([Clear()] if weak else []) if references else [], append([Note()] if switching else [] if exact and live else [Note()], append([Untrack()] if tracked else [], ([] if defers else append([Deeper()], append([Other()], append([Drain()] if outermost else [], [Back()])))) if deep else append([Deeper()], append([Other()], append([Drain()] if outermost else [], [Back()])))))))
                    )
                ) if is_int(tag)
                else (
                    (
                        Both(True, append(([Clear()] if weak else []) if references else [], append([Note()] if switching else [] if exact and live else [Note()], append([Untrack()] if tracked else [], ([] if defers else append([Deeper()], append([Items()] if is_list(tag) else [Items()] if is_tuple(tag) else [Items()] if is_dict(tag) else [Items()] if is_exc(tag) else [Other()], append([Drain()] if outermost else [], [Back()])))) if deep else append([Deeper()], append([Items()] if is_list(tag) else [Items()] if is_tuple(tag) else [Items()] if is_dict(tag) else [Items()] if is_exc(tag) else [Other()], append([Drain()] if outermost else [], [Back()]))))))) if tracked or special
                        else (
                            Both(True, append(([Clear()] if weak else []) if references else [], [Leaf()])) if frees
                            else Both(True, append(([Clear()] if weak else []) if references else [], append([Note()] if switching else [] if exact and live else [Note()], append([Untrack()] if tracked else [], ([] if defers else append([Deeper()], append([Items()] if is_list(tag) else [Items()] if is_tuple(tag) else [Items()] if is_dict(tag) else [Items()] if is_exc(tag) else [Other()], append([Drain()] if outermost else [], [Back()])))) if deep else append([Deeper()], append([Items()] if is_list(tag) else [Items()] if is_tuple(tag) else [Items()] if is_dict(tag) else [Items()] if is_exc(tag) else [Other()], append([Drain()] if outermost else [], [Back()])))))))
                        )
                    ) if is_bytes(tag)
                    else (
                        (
                            Both(True, append(([Clear()] if weak else []) if references else [], append([Note()] if switching else [] if exact and live else [Note()], append([Untrack()] if tracked else [], ([] if defers else append([Deeper()], append([Items()] if is_list(tag) else [Items()] if is_tuple(tag) else [Items()] if is_dict(tag) else [Items()] if is_exc(tag) else [Other()], append([Drain()] if outermost else [], [Back()])))) if deep else append([Deeper()], append([Items()] if is_list(tag) else [Items()] if is_tuple(tag) else [Items()] if is_dict(tag) else [Items()] if is_exc(tag) else [Other()], append([Drain()] if outermost else [], [Back()]))))))) if tracked or special
                            else (
                                Both(True, append(([Clear()] if weak else []) if references else [], [Leaf()])) if frees
                                else Both(True, append(([Clear()] if weak else []) if references else [], append([Note()] if switching else [] if exact and live else [Note()], append([Untrack()] if tracked else [], ([] if defers else append([Deeper()], append([Items()] if is_list(tag) else [Items()] if is_tuple(tag) else [Items()] if is_dict(tag) else [Items()] if is_exc(tag) else [Other()], append([Drain()] if outermost else [], [Back()])))) if deep else append([Deeper()], append([Items()] if is_list(tag) else [Items()] if is_tuple(tag) else [Items()] if is_dict(tag) else [Items()] if is_exc(tag) else [Other()], append([Drain()] if outermost else [], [Back()])))))))
                            )
                        ) if is_complex(tag)
                        else Both(True, append(([Clear()] if weak else []) if references else [], append([Note()] if switching else [] if exact and live else [Note()], append([Untrack()] if tracked else [], ([] if defers else append([Deeper()], append([Items()] if is_list(tag) else [Items()] if is_tuple(tag) else [Items()] if is_dict(tag) else [Items()] if is_exc(tag) else [Other()], append([Drain()] if outermost else [], [Back()])))) if deep else append([Deeper()], append([Items()] if is_list(tag) else [Items()] if is_tuple(tag) else [Items()] if is_dict(tag) else [Items()] if is_exc(tag) else [Other()], append([Drain()] if outermost else [], [Back()])))))))
                    )
                )
            )
        )
    )


def item_alone(empty: Bool, small: Bool, immortal: Bool, plain: Bool, dead: Bool, shared: Bool) -> And[Bool, list[Event]]:
    """One round of ``_release_nonterminal_alone``. No: this item is left to the caller."""
    return (
        Both(True, []) if empty
        else (
            Both(True, []) if small
            else (
                (Both(True, []) if immortal else Both(False, []) if dead else Both(True, [Less()]) if shared else Both(False, [])) if plain
                else Both(False, [])
            )
        )
    )


def item(empty: Bool, small: Bool, immortal: Bool, plain: Bool, dead: Bool, shared: Bool) -> And[Bool, list[Event]]:
    """One round of the loop in ``pcc_gc_release_nonterminal_tail``."""
    return (
        Both(True, []) if empty
        else (
            Both(True, []) if small
            else (
                (Both(True, []) if immortal else Both(False, []) if dead else Both(True, [Less()]) if shared else Both(False, [])) if plain
                else Both(False, [])
            )
        )
    )


def frees_alone(switching: Bool, near: Bool, legacy: Bool, bound: Bool, live: Bool, magazine: Bool, traced: Bool, poisoned: Bool) -> And[Bool, list[Event]]:
    """``_free_alone``."""
    return (
        Both(False, []) if switching
        else (
            (
                (
                    (
                        (Both(False, []) if poisoned else Both(True, append([Retire(), Account()], append([Trace()], [Poison(), Put()])))) if live
                        else Both(False, [])
                    ) if near
                    else (
                        (
                            (Both(False, []) if poisoned else Both(True, append([Retire(), Account()], append([Trace()], [Poison(), Put()])))) if live
                            else Both(False, [])
                        ) if legacy
                        else (
                            (
                                (
                                    Both(False, []) if poisoned
                                    else Both(True, append([Retire(), Account()], append([Trace()], [Poison(), Put()])))
                                ) if live
                                else Both(False, [])
                            ) if bound
                            else Both(False, [])
                        )
                    )
                ) if traced
                else (
                    ((Both(False, []) if poisoned else Both(True, [Retire(), Account(), Poison(), Put()])) if live else Both(False, [])) if near
                    else (
                        ((Both(False, []) if poisoned else Both(True, [Retire(), Account(), Poison(), Put()])) if live else Both(False, [])) if legacy
                        else (
                            (
                                (Both(False, []) if poisoned else Both(True, [Retire(), Account(), Poison(), Put()])) if live
                                else Both(False, [])
                            ) if bound
                            else Both(False, [])
                        )
                    )
                )
            ) if magazine
            else Both(False, [])
        )
    )


def frees_alone_unfound(switching: Bool, near: Bool, legacy: Bool, bound: Bool, live: Bool, magazine: Bool, traced: Bool, poisoned: Bool) -> And[Bool, list[Event]]:
    """``_free_alone`` before the word for the only thread has its cache."""
    return (
        Both(False, []) if switching
        else (
            (
                (
                    (
                        Both(False, []) if poisoned
                        else Both(True, append([Retire(), Account()], append([Trace()] if traced else [], [Poison(), Put()])))
                    ) if live
                    else Both(False, [])
                ) if near
                else (
                    (
                        (
                            Both(False, []) if poisoned
                            else Both(True, append([Retire(), Account()], append([Trace()] if traced else [], [Poison(), Put()])))
                        ) if live
                        else Both(False, [])
                    ) if legacy
                    else (
                        (
                            (
                                Both(False, []) if poisoned
                                else Both(True, append([Retire(), Account()], append([Trace()] if traced else [], [Poison(), Put()])))
                            ) if live
                            else Both(False, [])
                        ) if bound
                        else Both(False, [])
                    )
                )
            ) if magazine
            else Both(False, [])
        )
    )


def drops_alone(switching: Bool, near: Bool, legacy: Bool, bound: Bool, live: Bool, magazine: Bool, traced: Bool, poisoned: Bool) -> And[Bool, list[Event]]:
    """``pcc_gc_free_dead_instance`` for the only thread."""
    return (
        Both(False, [Other()]) if switching
        else (
            (
                (
                    (
                        (
                            Both(False, [Untrack()]) if poisoned
                            else Both(True, append([Untrack(), Retire(), Account()], append([Trace()], [Poison(), Put()])))
                        ) if live
                        else Both(False, [Untrack()])
                    ) if near
                    else (
                        (
                            (
                                Both(False, [Untrack()]) if poisoned
                                else Both(True, append([Untrack(), Retire(), Account()], append([Trace()], [Poison(), Put()])))
                            ) if live
                            else Both(False, [Untrack()])
                        ) if legacy
                        else (
                            (
                                (
                                    Both(False, [Untrack()]) if poisoned
                                    else Both(True, append([Untrack(), Retire(), Account()], append([Trace()], [Poison(), Put()])))
                                ) if live
                                else Both(False, [Untrack()])
                            ) if bound
                            else Both(False, [Untrack()])
                        )
                    )
                ) if traced
                else (
                    (
                        (Both(False, [Untrack()]) if poisoned else Both(True, [Untrack(), Retire(), Account(), Poison(), Put()])) if live
                        else Both(False, [Untrack()])
                    ) if near
                    else (
                        (
                            (Both(False, [Untrack()]) if poisoned else Both(True, [Untrack(), Retire(), Account(), Poison(), Put()])) if live
                            else Both(False, [Untrack()])
                        ) if legacy
                        else (
                            (
                                (Both(False, [Untrack()]) if poisoned else Both(True, [Untrack(), Retire(), Account(), Poison(), Put()])) if live
                                else Both(False, [Untrack()])
                            ) if bound
                            else Both(False, [Untrack()])
                        )
                    )
                )
            ) if magazine
            else Both(False, [Untrack()])
        )
    )


def notes(switching: Bool, near: Bool, legacy: Bool, bound: Bool, live: Bool) -> And[Bool, list[Event]]:
    """``pcc_gc_note_object_freeing``."""
    return Both(True, [Note()]) if switching else Both(True, []) if (near or (legacy or bound)) and live else Both(True, [Note()])


def frees_leaf(switching: Bool, near: Bool, legacy: Bool, bound: Bool, live: Bool, magazine: Bool, traced: Bool, poisoned: Bool) -> And[Bool, list[Event]]:
    """``pcc_gc_free_terminal_leaf`` after ``_free_alone`` has declined."""
    return (
        Both(False, []) if switching
        else (
            (
                (
                    Both(True, append([Retire()], (append([Account()] if magazine else [Other()], append([Trace()] if traced else [], [Poison(), Other()])) if poisoned else append([Account()] if magazine else [Other()], append([Trace()] if traced else [], [Poison(), Put()]))) if magazine else append([Account()] if magazine else [Other()], append([Trace()] if traced else [], [Other()])))) if live
                    else Both(False, [Retire()])
                ) if near
                else (
                    (
                        Both(True, append([Retire()], (append([Account()] if magazine else [Other()], append([Trace()] if traced else [], [Poison(), Other()])) if poisoned else append([Account()] if magazine else [Other()], append([Trace()] if traced else [], [Poison(), Put()]))) if magazine else append([Account()] if magazine else [Other()], append([Trace()] if traced else [], [Other()])))) if live
                        else Both(False, [Retire()])
                    ) if legacy
                    else (
                        (
                            Both(True, append([Retire()], (append([Account()] if magazine else [Other()], append([Trace()] if traced else [], [Poison(), Other()])) if poisoned else append([Account()] if magazine else [Other()], append([Trace()] if traced else [], [Poison(), Put()]))) if magazine else append([Account()] if magazine else [Other()], append([Trace()] if traced else [], [Other()])))) if live
                            else Both(False, [Retire()])
                        ) if bound
                        else Both(False, [])
                    )
                )
            ) if (near or (legacy or bound)) and live
            else Both(False, [])
        )
    )


def frees_memory(switching: Bool, near: Bool, legacy: Bool, bound: Bool, live: Bool, magazine: Bool, traced: Bool, poisoned: Bool) -> And[Bool, list[Event]]:
    """``pcc_gc_free_object_memory`` after ``_free_alone`` has declined."""
    return (
        Both(True, [Other()]) if switching
        else (
            (
                (
                    Both(True, append([Retire()], (append([Account()] if magazine else [Other()], append([Trace()] if traced else [], [Poison(), Other()])) if poisoned else append([Account()] if magazine else [Other()], append([Trace()] if traced else [], [Poison(), Put()]))) if magazine else append([Account()] if magazine else [Other()], append([Trace()] if traced else [], [Other()])))) if live
                    else Both(True, [Retire(), Other()])
                ) if near
                else (
                    (
                        Both(True, append([Retire()], (append([Account()] if magazine else [Other()], append([Trace()] if traced else [], [Poison(), Other()])) if poisoned else append([Account()] if magazine else [Other()], append([Trace()] if traced else [], [Poison(), Put()]))) if magazine else append([Account()] if magazine else [Other()], append([Trace()] if traced else [], [Other()])))) if live
                        else Both(True, [Retire(), Other()])
                    ) if legacy
                    else (
                        (
                            Both(True, append([Retire()], (append([Account()] if magazine else [Other()], append([Trace()] if traced else [], [Poison(), Other()])) if poisoned else append([Account()] if magazine else [Other()], append([Trace()] if traced else [], [Poison(), Put()]))) if magazine else append([Account()] if magazine else [Other()], append([Trace()] if traced else [], [Other()])))) if live
                            else Both(True, [Retire(), Other()])
                        ) if bound
                        else Both(True, [Other()])
                    )
                )
            ) if (near or (legacy or bound)) and live
            else Both(True, [Other()])
        )
    )


def written_over() -> Bool:
    """The free cell uses the words of the count and of the flags for itself."""
    return True
