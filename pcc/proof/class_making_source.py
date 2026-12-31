"""How a call of a program's class makes the instance, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_class_making``. Do not edit: change
the runtime and write it again.

Of the class. ``metaclass``: it has one other than ``type``; ``calls``: that has a
``__call__``; ``has_new``, ``new_put``: a ``__new__`` stands in its body, or was
assigned; ``first``: str or an exception comes before the class with that body;
``has_init``: it finds an ``__init__``; ``init_put``: one that is no method of a
class body; ``compiled``: it is a function; ``objects``: it is ``object``'s own;
``retired``: another thread changed a class since the record was found.
Of the call. ``some``: it has arguments; ``one``, ``several``: so many positional
ones; ``many``: more than eight; ``named``: it has keywords; ``words``: the values
are in the caller's slots, not in a tuple. ``failed``, ``odd``: the ``__init__``
raised, or returned something.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Kept(Data):
    """What an exception keeps as its ``args``."""


@dataclass(frozen=True)
class Nothing(Kept):
    """No argument."""


@dataclass(frozen=True)
class First(Kept):
    """The one argument."""


@dataclass(frozen=True)
class All(Kept):
    """The tuple of them."""


class Event(Data):
    pass


@dataclass(frozen=True)
class Instance(Event):
    """object.__new__ has made the instance."""


@dataclass(frozen=True)
class Text(Event):
    """str.__new__ has."""


@dataclass(frozen=True)
class New(Event):
    """The ``__new__`` of the class has."""


@dataclass(frozen=True)
class Init(Event):
    """The ``__init__`` ran with the instance and the arguments of the call."""


@dataclass(frozen=True)
class Fails(Event):
    """The call ends with its exception."""


@dataclass(frozen=True)
class Refuses(Event):
    """The call raises TypeError."""


@dataclass(frozen=True)
class Other(Event):
    """Something else decides."""


@dataclass(frozen=True)
class Keep(Event):
    """BaseException.__new__ has made the instance, which keeps this."""

    what: Kept


def recorded_plain(metaclass: Bool, calls: Bool, has_new: Bool, new_put: Bool, init_put: Bool, has_init: Bool, compiled: Bool, objects: Bool) -> And[Bool, list[Event]]:
    """``_class_making_lookup``: whether the record of the class says how to make an instance of a plain class."""
    return (
        (
            Both(False, []) if calls
            else (
                Both(False, []) if has_new
                else (
                    Both(False, []) if new_put
                    else (
                        Both(False, []) if init_put
                        else ((Both(False, []) if objects else Both(True, [])) if compiled else Both(False, [])) if has_init else Both(False, [])
                    )
                )
            )
        ) if metaclass
        else (
            Both(False, []) if has_new
            else (
                Both(False, []) if new_put
                else (
                    Both(False, []) if init_put
                    else ((Both(False, []) if objects else Both(True, [])) if compiled else Both(False, [])) if has_init else Both(False, [])
                )
            )
        )
    )


def recorded_raised(metaclass: Bool, calls: Bool, has_new: Bool, new_put: Bool, init_put: Bool, has_init: Bool, compiled: Bool, objects: Bool) -> And[Bool, list[Event]]:
    """``_class_making_lookup``: whether the record of the class says how to make an exception."""
    return (
        (
            Both(False, []) if calls
            else (
                Both(False, []) if has_new
                else (
                    Both(False, []) if new_put
                    else (
                        Both(False, []) if init_put
                        else ((Both(False, []) if objects else Both(True, [])) if compiled else Both(False, [])) if has_init else Both(True, [])
                    )
                )
            )
        ) if metaclass
        else (
            Both(False, []) if has_new
            else (
                Both(False, []) if new_put
                else (
                    Both(False, []) if init_put
                    else ((Both(False, []) if objects else Both(True, [])) if compiled else Both(False, [])) if has_init else Both(True, [])
                )
            )
        )
    )


def recorded_text(metaclass: Bool, calls: Bool, has_new: Bool, new_put: Bool, init_put: Bool, has_init: Bool, compiled: Bool, objects: Bool) -> And[Bool, list[Event]]:
    """``_class_making_lookup``: whether the record of the class says how to make a str."""
    return (
        (
            Both(False, []) if calls
            else (
                Both(False, []) if has_new
                else (
                    Both(False, []) if new_put
                    else (
                        Both(False, []) if init_put
                        else ((Both(False, []) if objects else Both(True, [])) if compiled else Both(False, [])) if has_init else Both(True, [])
                    )
                )
            )
        ) if metaclass
        else (
            Both(False, []) if has_new
            else (
                Both(False, []) if new_put
                else (
                    Both(False, []) if init_put
                    else ((Both(False, []) if objects else Both(True, [])) if compiled else Both(False, [])) if has_init else Both(True, [])
                )
            )
        )
    )


def made_plain(has_init: Bool, retired: Bool, failed: Bool, odd: Bool) -> And[Bool, list[Event]]:
    """``_direct_class_call`` from the record, for an instance of a plain class."""
    return (
        (
            Both(False, []) if retired
            else (
                Both(True, append([Instance()], append([Init()], [Fails()]))) if failed
                else Both(True, append([Instance()], append([Init()], [Refuses()]))) if odd else Both(True, append([Instance()], [Init()]))
            )
        ) if has_init
        else (
            Both(True, append([Instance()], append([Init()], [Fails()]))) if failed
            else Both(True, append([Instance()], append([Init()], [Refuses()]))) if odd else Both(True, append([Instance()], [Init()]))
        )
    )


def made_raised(has_init: Bool, retired: Bool, words: Bool, many: Bool, one: Bool, several: Bool, named: Bool, failed: Bool, odd: Bool) -> And[Bool, list[Event]]:
    """``_direct_class_call`` from the record, for an exception."""
    return (
        (
            Both(False, []) if retired
            else (
                Both(False, []) if words and many
                else (
                    Both(True, append([Keep(All())] if several else [Keep(First())] if one and (not words) else [Keep(First())] if one and words else [Keep(Nothing())], append([Init()], [Fails()]))) if failed
                    else (
                        Both(True, append([Keep(All())] if several else [Keep(First())] if one and (not words) else [Keep(First())] if one and words else [Keep(Nothing())], append([Init()], [Refuses()]))) if odd
                        else Both(True, append([Keep(All())] if several else [Keep(First())] if one and (not words) else [Keep(First())] if one and words else [Keep(Nothing())], [Init()]))
                    )
                )
            )
        ) if has_init
        else (
            Both(False, []) if named
            else (
                Both(False, []) if words and many
                else Both(True, [Keep(All())] if several else [Keep(First())] if one and (not words) else [Keep(First())] if one and words else [Keep(Nothing())])
            )
        )
    )


def made_text(has_init: Bool, retired: Bool, words: Bool, many: Bool, named: Bool, failed: Bool, odd: Bool) -> And[Bool, list[Event]]:
    """``_direct_class_call`` from the record, for a str."""
    return (
        (
            Both(False, []) if retired
            else (
                Both(False, []) if named
                else (
                    Both(False, []) if words and many
                    else (
                        Both(True, append([Text()], append([Init()], [Fails()]))) if failed
                        else Both(True, append([Text()], append([Init()], [Refuses()]))) if odd else Both(True, append([Text()], [Init()]))
                    )
                )
            )
        ) if has_init
        else Both(False, []) if named else Both(False, []) if words and many else Both(True, [Text()])
    )


def alone_raised(has_init: Bool, one: Bool) -> And[Bool, list[Event]]:
    """``_exception_call_alone`` with that record, for an exception."""
    return Both(False, []) if has_init else Both(True, [Keep(First())] if one else [Keep(Nothing())])


def allotted_plain(has_new: Bool, new_put: Bool) -> And[Bool, list[Event]]:
    """``_class_call_new``, which makes an instance of a plain class."""
    return Both(True, [Other()]) if new_put else Both(True, [Other()]) if has_new else Both(True, [Instance()])


def allotted_raised(has_new: Bool, first: Bool, new_put: Bool, one: Bool, several: Bool) -> And[Bool, list[Event]]:
    """``_class_call_new``, which makes an exception."""
    return (
        Both(True, [Other()]) if new_put
        else (
            (Both(True, [Keep(All() if several else First() if one else Nothing())]) if first else Both(True, [Other()])) if has_new
            else Both(True, [Keep(All() if several else First() if one else Nothing())])
        )
    )


def allotted_text(has_new: Bool, first: Bool, new_put: Bool) -> And[Bool, list[Event]]:
    """``_class_call_new``, which makes a str."""
    return Both(True, [Other()]) if new_put else (Both(True, [Text()]) if first else Both(True, [Other()])) if has_new else Both(True, [Text()])


def called_plain(metaclass: Bool, calls: Bool, init_put: Bool, has_init: Bool, compiled: Bool, some: Bool, named: Bool, failed: Bool, odd: Bool) -> And[Bool, list[Event]]:
    """The general call, ``_py_obj_call_body``, of an instance of a plain class."""
    return (
        Both(True, [Other()]) if metaclass and calls
        else (
            (
                (
                    Both(True, [New(), Other()]) if init_put
                    else (
                        (
                            Both(True, [New(), Init(), Fails()]) if failed
                            else Both(True, [New(), Init(), Refuses()]) if odd else Both(True, [New(), Init()])
                        ) if compiled
                        else Both(True, [New()])
                    )
                ) if has_init
                else Both(True, [Refuses()])
            ) if named
            else (
                (
                    (
                        Both(True, [New(), Other()]) if init_put
                        else (
                            (
                                Both(True, [New(), Init(), Fails()]) if failed
                                else Both(True, [New(), Init(), Refuses()]) if odd else Both(True, [New(), Init()])
                            ) if compiled
                            else Both(True, [New()])
                        )
                    ) if has_init
                    else Both(True, [Refuses()])
                ) if some
                else (
                    Both(True, [New(), Other()]) if init_put
                    else (
                        (
                            (
                                Both(True, [New(), Init(), Fails()]) if failed
                                else Both(True, [New(), Init(), Refuses()]) if odd else Both(True, [New(), Init()])
                            ) if compiled
                            else Both(True, [New()])
                        ) if has_init
                        else Both(True, [New()])
                    )
                )
            )
        )
    )


def called_raised(metaclass: Bool, calls: Bool, init_put: Bool, has_init: Bool, compiled: Bool, named: Bool, failed: Bool, odd: Bool) -> And[Bool, list[Event]]:
    """The general call, ``_py_obj_call_body``, of an exception."""
    return (
        Both(True, [Other()]) if metaclass and calls
        else (
            (
                Both(True, [New(), Other()]) if init_put
                else (
                    (
                        (
                            Both(True, [New(), Init(), Fails()]) if failed
                            else Both(True, [New(), Init(), Refuses()]) if odd else Both(True, [New(), Init()])
                        ) if compiled
                        else Both(True, [New()])
                    ) if has_init
                    else Both(True, [New(), Refuses()])
                )
            ) if named
            else (
                Both(True, [New(), Other()]) if init_put
                else (
                    (
                        (
                            Both(True, [New(), Init(), Fails()]) if failed
                            else Both(True, [New(), Init(), Refuses()]) if odd else Both(True, [New(), Init()])
                        ) if compiled
                        else Both(True, [New()])
                    ) if has_init
                    else Both(True, [New()])
                )
            )
        )
    )


def called_text(metaclass: Bool, calls: Bool, init_put: Bool, has_init: Bool, compiled: Bool, failed: Bool, odd: Bool) -> And[Bool, list[Event]]:
    """The general call, ``_py_obj_call_body``, of a str."""
    return (
        Both(True, [Other()]) if metaclass and calls
        else (
            Both(True, [New(), Other()]) if init_put
            else (
                (
                    (
                        Both(True, [New(), Init(), Fails()]) if failed
                        else Both(True, [New(), Init(), Refuses()]) if odd else Both(True, [New(), Init()])
                    ) if compiled
                    else Both(True, [New()])
                ) if has_init
                else Both(True, [New()])
            )
        )
    )
