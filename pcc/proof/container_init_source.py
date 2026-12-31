"""What the ``__init__`` of list, dict and set does with the slot of its argument, and with a tuple of its arguments, translated from its source.

Written by ``python -m pcc.proof.extract_container_init``. Do not edit: change
the runtime and write it again. ``initializer`` says that the method is such an
``__init__``, ``listed`` that it is list's and ``paired`` dict's, ``within`` that
the receiver is the first value of the tuple, ``empty`` that there is none,
``few`` that one argument or none is left, ``one`` that there is one, and
``itself`` that it is the receiver.
``named`` says that there are keywords, ``taken`` that list leaves them to a
``__new__`` of the program, ``own`` that the receiver is or keeps such a
container, ``frozen`` that it is a frozenset, ``holds`` that it has items, and
``failed`` that the items of the argument raise. Each function answers whether it
has made the call, with what it did.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Event(Data):
    pass


@dataclass(frozen=True)
class Clear(Event):
    """The items of the list or set are taken out."""


@dataclass(frozen=True)
class Fill(Event):
    """The items of the argument go into the container."""


@dataclass(frozen=True)
class Twice(Event):
    """The items of the list go into it once more, without its __iter__."""


@dataclass(frozen=True)
class Names(Event):
    """The keywords go into the dict."""


@dataclass(frozen=True)
class Raise(Event):
    """The exception goes on. Without it the answer is None."""


def quick(initializer: Bool, within: Bool, empty: Bool, few: Bool, named: Bool, listed: Bool, paired: Bool, own: Bool, frozen: Bool, holds: Bool, one: Bool, itself: Bool, failed: Bool) -> And[Bool, list[Event]]:
    """``pcc_inherited_init_call``."""
    return (
        (
            (
                Both(False, []) if empty
                else (
                    (
                        (
                            Both(False, []) if listed
                            else (
                                (
                                    (
                                        Both(True, append([Fill()] if one else [], [Raise()])) if failed
                                        else Both(True, append([Fill()] if one else [], [Names()]))
                                    ) if own
                                    else Both(False, [])
                                ) if paired
                                else Both(False, [])
                            )
                        ) if named
                        else (
                            (
                                (
                                    (
                                        (
                                            Both(True, append([Clear()] if holds else [], [Twice(), Raise()])) if failed
                                            else Both(True, append([Clear()] if holds else [], [Twice()]))
                                        ) if itself
                                        else (
                                            Both(True, append([Clear()] if holds else [], append([Fill()], [Raise()]))) if failed
                                            else Both(True, append([Clear()] if holds else [], [Fill()]))
                                        )
                                    ) if one
                                    else (
                                        Both(True, append([Clear()] if holds else [], [Raise()])) if failed
                                        else Both(True, [Clear()] if holds else [])
                                    )
                                ) if own
                                else Both(False, [])
                            ) if listed
                            else (
                                (
                                    (
                                        Both(True, append([Fill()] if one else [], [Raise()])) if failed
                                        else Both(True, [Fill()] if one else [])
                                    ) if own
                                    else Both(False, [])
                                ) if paired
                                else (
                                    (
                                        Both(False, []) if frozen
                                        else (
                                            Both(True, append([Clear()] if holds else [], append([Fill()] if one else [], [Raise()]))) if failed
                                            else Both(True, append([Clear()] if holds else [], [Fill()] if one else []))
                                        )
                                    ) if own
                                    else Both(False, [])
                                )
                            )
                        )
                    ) if few
                    else Both(False, [])
                )
            ) if within
            else (
                (
                    (
                        Both(False, []) if listed
                        else (
                            (
                                (
                                    Both(True, append([Fill()] if one else [], [Raise()])) if failed
                                    else Both(True, append([Fill()] if one else [], [Names()]))
                                ) if own
                                else Both(False, [])
                            ) if paired
                            else Both(False, [])
                        )
                    ) if named
                    else (
                        (
                            (
                                (
                                    (
                                        Both(True, append([Clear()] if holds else [], [Twice(), Raise()])) if failed
                                        else Both(True, append([Clear()] if holds else [], [Twice()]))
                                    ) if itself
                                    else (
                                        Both(True, append([Clear()] if holds else [], append([Fill()], [Raise()]))) if failed
                                        else Both(True, append([Clear()] if holds else [], [Fill()]))
                                    )
                                ) if one
                                else (
                                    Both(True, append([Clear()] if holds else [], [Raise()])) if failed
                                    else Both(True, [Clear()] if holds else [])
                                )
                            ) if own
                            else Both(False, [])
                        ) if listed
                        else (
                            (
                                (Both(True, append([Fill()] if one else [], [Raise()])) if failed else Both(True, [Fill()] if one else [])) if own
                                else Both(False, [])
                            ) if paired
                            else (
                                (
                                    Both(False, []) if frozen
                                    else (
                                        Both(True, append([Clear()] if holds else [], append([Fill()] if one else [], [Raise()]))) if failed
                                        else Both(True, append([Clear()] if holds else [], [Fill()] if one else []))
                                    )
                                ) if own
                                else Both(False, [])
                            )
                        )
                    )
                ) if few
                else Both(False, [])
            )
        ) if initializer
        else Both(False, [])
    )


def container_called(few: Bool, named: Bool, taken: Bool, listed: Bool, one: Bool, itself: Bool, failed: Bool) -> And[Bool, list[Event]]:
    """``list.__init__`` or ``set.__init__`` with a tuple of its arguments."""
    return (
        (
            (
                (
                    (
                        (
                            Both(True, append([Clear()], append([Twice()] if itself else [Fill()], [Raise()]))) if failed
                            else Both(True, append([Clear()], [Twice()] if itself else [Fill()]))
                        ) if listed
                        else Both(True, append([Clear()], [Fill(), Raise()])) if failed else Both(True, append([Clear()], [Fill()]))
                    ) if one
                    else Both(True, [Clear()])
                ) if few
                else Both(True, [Raise()])
            ) if taken
            else Both(True, [Raise()])
        ) if named
        else (
            (
                (
                    (
                        Both(True, append([Clear()], append([Twice()] if itself else [Fill()], [Raise()]))) if failed
                        else Both(True, append([Clear()], [Twice()] if itself else [Fill()]))
                    ) if listed
                    else Both(True, append([Clear()], [Fill(), Raise()])) if failed else Both(True, append([Clear()], [Fill()]))
                ) if one
                else Both(True, [Clear()])
            ) if few
            else Both(True, [Raise()])
        )
    )


def dict_called(few: Bool, named: Bool, one: Bool, failed: Bool) -> And[Bool, list[Event]]:
    """``dict.__init__`` with a tuple of its arguments."""
    return (
        (
            Both(True, append([Fill()] if one else [], append([] if failed else [Names()] if named else [], [Raise()]))) if failed
            else Both(True, append([Fill()] if one else [], [] if failed else [Names()] if named else []))
        ) if few
        else Both(True, [Raise()])
    )
