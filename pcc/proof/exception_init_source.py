"""What the ``__init__`` of a builtin exception class does with the arguments of a call, and with a tuple of them, translated from its source.

Written by ``python -m pcc.proof.extract_exception_init``. Do not edit: change
the runtime and write it again. ``initializer`` says that the method is such an
``__init__``, ``plain`` that it is BaseException's. ``tupled`` says that the call
has a tuple, ``within`` that the receiver is its first value, ``empty`` that
there is none, ``named`` that there are keywords, ``many`` that there are more
arguments than the short way takes, ``few`` that there are not two and ``none``
that there is none. ``stateless`` says that the receiver keeps no exception
state, ``itself`` that it is that state, ``kin`` that its members are those of
the class, ``fits`` that it is an instance of the class, and ``unicode`` and
``system`` that a record of such an error keeps the arguments. ``alone`` says
that no other thread runs, ``settled`` that the exception keeps this argument
already, and ``failed`` that ``py_exc_init`` raises. Each function answers whether
it has made the call, with what it did.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Event(Data):
    pass


@dataclass(frozen=True)
class Hold(Event):
    """The new value has a count."""


@dataclass(frozen=True)
class KeepNone(Event):
    """The exception keeps no argument."""


@dataclass(frozen=True)
class KeepOne(Event):
    """It keeps the one argument."""


@dataclass(frozen=True)
class KeepAll(Event):
    """It keeps the tuple of the arguments."""


@dataclass(frozen=True)
class KeepShifted(Event):
    """It keeps a tuple with the receiver in it."""


@dataclass(frozen=True)
class Single(Event):
    """Its flag says that what it keeps is no tuple of arguments."""


@dataclass(frozen=True)
class Several(Event):
    """Its flag says that it is one."""


@dataclass(frozen=True)
class LetGo(Event):
    """What it kept before loses its count."""


@dataclass(frozen=True)
class Record(Event):
    """The record that it has gets the arguments."""


@dataclass(frozen=True)
class Members(Event):
    """Its members get the values that they have from the earlier arguments."""


@dataclass(frozen=True)
class Init(Event):
    """``py_exc_init`` with the arguments."""


@dataclass(frozen=True)
class InitNamed(Event):
    """``py_exc_init`` with the arguments and the keywords."""


@dataclass(frozen=True)
class InitShifted(Event):
    """``py_exc_init`` with a tuple that has the receiver in it."""


@dataclass(frozen=True)
class Overrun(Event):
    """More arguments are written than there is place for."""


@dataclass(frozen=True)
class Raise(Event):
    """The exception goes on. Without it the answer is None."""


def quick(initializer: Bool, tupled: Bool, within: Bool, empty: Bool, named: Bool, many: Bool, stateless: Bool, plain: Bool, few: Bool, none: Bool, kin: Bool, itself: Bool, alone: Bool, unicode: Bool, system: Bool, settled: Bool, failed: Bool) -> And[Bool, list[Event]]:
    """``pcc_inherited_init_call``."""
    return (
        (
            (
                Both(False, []) if empty
                else (
                    (
                        Both(False, []) if many
                        else (
                            Both(False, []) if stateless
                            else (
                                Both(False, []) if plain
                                else (
                                    (
                                        Both(True, [InitNamed() if named else Init(), Raise()]) if failed
                                        else Both(True, [InitNamed() if named else Init()])
                                    ) if kin
                                    else Both(False, [])
                                )
                            )
                        )
                    ) if named
                    else (
                        Both(False, []) if many
                        else (
                            Both(False, []) if stateless
                            else (
                                (
                                    (
                                        Both(False, []) if itself
                                        else (
                                            (
                                                Both(False, []) if unicode or system
                                                else (
                                                    Both(True, []) if settled
                                                    else Both(True, [Hold(), KeepNone() if none else KeepOne(), Single(), LetGo()])
                                                )
                                            ) if alone
                                            else (
                                                Both(False, [] if unicode or system else [LetGo()]) if unicode or system
                                                else Both(True, append([Hold(), KeepNone() if none else KeepOne()], append([Single()], [] if unicode or system else [LetGo()])))
                                            )
                                        )
                                    ) if few
                                    else (
                                        Both(False, []) if itself
                                        else (
                                            (
                                                Both(False, []) if unicode or system
                                                else Both(True, []) if settled else Both(True, [Hold(), KeepAll(), Several(), LetGo()])
                                            ) if alone
                                            else (
                                                Both(False, [] if unicode or system else [LetGo()]) if unicode or system
                                                else Both(True, append([Hold(), KeepAll()], append([Several()], [] if unicode or system else [LetGo()])))
                                            )
                                        )
                                    )
                                ) if plain
                                else (Both(True, [Init(), Raise()]) if failed else Both(True, [Init()])) if kin else Both(False, [])
                            )
                        )
                    )
                )
            ) if within
            else (
                (
                    Both(False, []) if many
                    else (
                        Both(False, []) if stateless
                        else (
                            Both(False, []) if plain
                            else (
                                (
                                    (
                                        Both(True, [InitShifted() if within else InitNamed() if named else Init(), Raise()]) if failed
                                        else Both(True, [InitShifted() if within else InitNamed() if named else Init()])
                                    ) if tupled
                                    else (
                                        Both(True, [InitNamed() if named else Init(), Raise()]) if failed
                                        else Both(True, [InitNamed() if named else Init()])
                                    )
                                ) if kin
                                else Both(False, [])
                            )
                        )
                    )
                ) if named
                else (
                    Both(False, []) if many
                    else (
                        Both(False, []) if stateless
                        else (
                            (
                                (
                                    Both(False, []) if itself
                                    else (
                                        (
                                            Both(False, []) if unicode or system
                                            else (
                                                Both(True, []) if settled
                                                else Both(True, [Hold(), KeepNone() if none else KeepOne(), Single(), LetGo()])
                                            )
                                        ) if alone
                                        else (
                                            Both(False, [] if unicode or system else [LetGo()]) if unicode or system
                                            else Both(True, append([Hold(), KeepNone() if none else KeepOne()], append([Single()], [] if unicode or system else [LetGo()])))
                                        )
                                    )
                                ) if few
                                else (
                                    (
                                        Both(False, []) if itself
                                        else (
                                            (
                                                Both(False, []) if unicode or system
                                                else (
                                                    Both(True, []) if settled
                                                    else Both(True, [Hold(), KeepShifted() if within else KeepAll(), Several(), LetGo()])
                                                )
                                            ) if alone
                                            else (
                                                Both(False, [] if unicode or system else [LetGo()]) if unicode or system
                                                else Both(True, append([Hold(), KeepShifted() if within else KeepAll()], append([Several()], [] if unicode or system else [LetGo()])))
                                            )
                                        )
                                    ) if tupled
                                    else (
                                        Both(False, []) if itself
                                        else (
                                            (
                                                Both(False, []) if unicode or system
                                                else Both(True, []) if settled else Both(True, [Hold(), KeepAll(), Several(), LetGo()])
                                            ) if alone
                                            else (
                                                Both(False, [] if unicode or system else [LetGo()]) if unicode or system
                                                else Both(True, append([Hold(), KeepAll()], append([Several()], [] if unicode or system else [LetGo()])))
                                            )
                                        )
                                    )
                                )
                            ) if plain
                            else (
                                (
                                    (
                                        Both(True, [InitShifted() if within else Init(), Raise()]) if failed
                                        else Both(True, [InitShifted() if within else Init()])
                                    ) if tupled
                                    else Both(True, [Init(), Raise()]) if failed else Both(True, [Init()])
                                ) if kin
                                else Both(False, [])
                            )
                        )
                    )
                )
            )
        ) if initializer
        else Both(False, [])
    )


def quick_roots(many: Bool, stateless: Bool, plain: Bool, few: Bool, none: Bool, kin: Bool, itself: Bool, alone: Bool, unicode: Bool, system: Bool, settled: Bool, failed: Bool) -> And[Bool, list[Event]]:
    """``_exception_init_roots``."""
    return (
        Both(False, []) if many
        else (
            Both(False, [Overrun()] if many else []) if stateless
            else (
                (
                    (
                        Both(False, [Overrun()] if many else []) if itself
                        else (
                            (
                                Both(False, [Overrun()] if many else []) if unicode or system
                                else (
                                    Both(True, [Overrun()] if many else []) if settled
                                    else Both(True, append([Overrun()] if many else [], [Hold(), KeepNone() if none else KeepOne(), Single(), LetGo()]))
                                )
                            ) if alone
                            else (
                                Both(False, append([Overrun()] if many else [], [] if unicode or system else [LetGo()])) if unicode or system
                                else Both(True, append([Overrun()] if many else [], append([Hold(), KeepNone() if none else KeepOne()], append([Single()], [] if unicode or system else [LetGo()]))))
                            )
                        )
                    ) if few
                    else (
                        Both(False, [Overrun()] if many else []) if itself
                        else (
                            (
                                Both(False, [Overrun()] if many else []) if unicode or system
                                else (
                                    Both(True, [Overrun()] if many else []) if settled
                                    else Both(True, append([Overrun()] if many else [], [Hold(), KeepAll(), Several(), LetGo()]))
                                )
                            ) if alone
                            else (
                                Both(False, append([Overrun()] if many else [], [] if unicode or system else [LetGo()])) if unicode or system
                                else Both(True, append([Overrun()] if many else [], append([Hold(), KeepAll()], append([Several()], [] if unicode or system else [LetGo()]))))
                            )
                        )
                    )
                ) if plain
                else (
                    (
                        Both(True, append([Overrun()] if many else [], [Init(), Raise()])) if failed
                        else Both(True, append([Overrun()] if many else [], [Init()]))
                    ) if kin
                    else Both(False, [Overrun()] if many else [])
                )
            )
        )
    )


def plain_called(named: Bool, few: Bool, none: Bool, itself: Bool, unicode: Bool, system: Bool, fits: Bool) -> And[Bool, list[Event]]:
    """``BaseException.__init__`` with a tuple of its arguments."""
    return (
        (
            Both(True, [Raise()]) if named
            else (
                Both(True, append([Members()] if itself else [], [Record()])) if unicode
                else (
                    Both(True, append([Members()] if itself else [], [Record()])) if system
                    else (
                        Both(True, append([Members()] if itself else [], append([Hold(), KeepOne()], append([Single()] if few else [Several()], [LetGo()])))) if few and (not none)
                        else (
                            Both(True, append([Members()] if itself else [], append([Hold(), KeepNone()], append([Single()], [LetGo()])))) if few
                            else Both(True, append([Members()] if itself else [], append([Hold(), KeepAll()], append([Several()], [LetGo()]))))
                        )
                    )
                )
            )
        ) if fits
        else Both(True, [Raise()])
    )


def own_called(named: Bool, fits: Bool, failed: Bool) -> And[Bool, list[Event]]:
    """The ``__init__`` of a class with members of its own, with a tuple of its arguments."""
    return (
        (Both(True, [InitNamed() if named else Init(), Raise()]) if failed else Both(True, [InitNamed() if named else Init()])) if fits
        else Both(True, [Raise()])
    )
