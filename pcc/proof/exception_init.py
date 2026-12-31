"""The ``__init__`` of a builtin exception class does with the arguments of a call what it does with a tuple of them.

``super().__init__(message)`` in a class over an exception finds the method of
the builtin class. The ordinary call makes a tuple of the arguments, binds it to
``(self, *args, **kwargs)`` and gives it to ``py_exc_init``, which for
BaseException stores them by the name ``args``. ``pcc_inherited_init_call`` and
``_exception_init_roots`` give them to the exception. ``as_called`` and
``roots_as_called``: when they make the call they have done what the method does
for the same arguments, step by step and with the same exception, and when they do
not, they have done nothing, so the ordinary call goes on, with its errors.

There is one difference that a program cannot see: an exception that keeps the
argument already, as a new one does, keeps it. ``changes`` leaves out the steps
of the ordinary call that put the same value there again.

``exception_init_source.py`` has all the ways as the runtime has them.
"""
from __future__ import annotations

from pcc.proof.exception_init_source import Event, own_called, plain_called, quick, quick_roots
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Type


def right(said: And[Bool, list[Event]], whole: And[Bool, list[Event]]) -> Type:
    """The short way has done what the whole one does, or nothing."""
    match said:
        case Both(True, done):
            return Eq[whole, Both(True, done)]
        case Both(False, done):
            return Eq[done, []]


def changes(settled: Bool, whole: And[Bool, list[Event]]) -> And[Bool, list[Event]]:
    """What a call does to an exception that keeps this argument already, or does not: storing it again is nothing."""
    match whole:
        case Both(made, done):
            return Both(made, [] if settled else done)


def called(
    named: Bool, stateless: Bool, plain: Bool, few: Bool, none: Bool, kin: Bool, itself: Bool, unicode: Bool, system: Bool, failed: Bool,
) -> And[Bool, list[Event]]:
    """The method with a tuple of its arguments. It takes an instance of its class."""
    return plain_called(named, few, none, itself, unicode, system, not stateless) if plain else own_called(named, kin, failed)


def roots_as_called(
    many: Bool, stateless: Bool, plain: Bool, few: Bool, none: Bool, kin: Bool, itself: Bool, alone: Bool, unicode: Bool, system: Bool,
    settled: Bool, failed: Bool,
) -> right(
    quick_roots(many, stateless, plain, few, none, kin, itself, alone, unicode, system, settled, failed),
    changes(plain and alone and settled, called(False, stateless, plain, few, none, kin, itself, unicode, system, failed)),
):
    match many, stateless, plain:
        case (True, _, _):
            return Refl()
        case (False, True, _):
            return Refl()
        case (False, False, False):
            match kin, failed:
                case (False, _):
                    return Refl()
                case (True, True):
                    return Refl()
                case (True, False):
                    return Refl()
        case (False, False, True):
            match few, itself, unicode, system, alone, settled, none:
                case (True, True, _, _, _, _, _):
                    return Refl()
                case (False, True, _, _, _, _, _):
                    return Refl()
                case (True, False, True, _, True, _, _):
                    return Refl()
                case (True, False, True, _, False, _, _):
                    return Refl()
                case (False, False, True, _, True, _, _):
                    return Refl()
                case (False, False, True, _, False, _, _):
                    return Refl()
                case (True, False, False, True, True, _, _):
                    return Refl()
                case (True, False, False, True, False, _, _):
                    return Refl()
                case (False, False, False, True, True, _, _):
                    return Refl()
                case (False, False, False, True, False, _, _):
                    return Refl()
                case (True, False, False, False, True, True, True):
                    return Refl()
                case (True, False, False, False, True, True, False):
                    return Refl()
                case (True, False, False, False, True, False, True):
                    return Refl()
                case (True, False, False, False, True, False, False):
                    return Refl()
                case (True, False, False, False, False, _, True):
                    return Refl()
                case (True, False, False, False, False, _, False):
                    return Refl()
                case (False, False, False, False, True, True, _):
                    return Refl()
                case (False, False, False, False, True, False, _):
                    return Refl()
                case (False, False, False, False, False, _, _):
                    return Refl()


def with_receiver(
    tupled: Bool, named: Bool, many: Bool, stateless: Bool, plain: Bool, few: Bool, none: Bool, kin: Bool, itself: Bool, alone: Bool,
    unicode: Bool, system: Bool, settled: Bool, failed: Bool,
) -> right(
    quick(True, tupled, False, False, named, many, stateless, plain, few, none, kin, itself, alone, unicode, system, settled, failed),
    changes(plain and alone and settled, called(named, stateless, plain, few, none, kin, itself, unicode, system, failed)),
):
    match named, many, stateless, plain:
        case (True, True, _, _):
            return Refl()
        case (True, False, True, _):
            return Refl()
        case (True, False, False, True):
            return Refl()
        case (True, False, False, False):
            match kin, tupled, failed:
                case (False, _, _):
                    return Refl()
                case (True, True, True):
                    return Refl()
                case (True, True, False):
                    return Refl()
                case (True, False, True):
                    return Refl()
                case (True, False, False):
                    return Refl()
        case (False, True, _, _):
            return Refl()
        case (False, False, True, _):
            return Refl()
        case (False, False, False, False):
            match tupled:
                case True:
                    return roots_as_called(False, False, False, few, none, kin, itself, alone, unicode, system, settled, failed)
                case False:
                    return roots_as_called(False, False, False, few, none, kin, itself, alone, unicode, system, settled, failed)
        case (False, False, False, True):
            match few, tupled:
                case (True, _):
                    return roots_as_called(False, False, True, True, none, kin, itself, alone, unicode, system, settled, failed)
                case (False, True):
                    return roots_as_called(False, False, True, False, none, kin, itself, alone, unicode, system, settled, failed)
                case (False, False):
                    return roots_as_called(False, False, True, False, none, kin, itself, alone, unicode, system, settled, failed)


def as_called(
    initializer: Bool, tupled: Bool, within: Bool, empty: Bool, named: Bool, many: Bool, stateless: Bool, plain: Bool, few: Bool,
    none: Bool, kin: Bool, itself: Bool, alone: Bool, unicode: Bool, system: Bool, settled: Bool, failed: Bool,
) -> right(
    quick(initializer, tupled, within, empty, named, many, stateless, plain, few, none, kin, itself, alone, unicode, system, settled, failed),
    changes(plain and alone and settled, called(named, stateless, plain, few, none, kin, itself, unicode, system, failed)),
):
    match initializer, within, empty:
        case (False, _, _):
            return Refl()
        case (True, True, True):
            return Refl()
        case (True, True, False):
            # The arguments after the receiver are no longer the tuple of the call.
            return with_receiver(False, named, many, stateless, plain, few, none, kin, itself, alone, unicode, system, settled, failed)
        case (True, False, _):
            return with_receiver(tupled, named, many, stateless, plain, few, none, kin, itself, alone, unicode, system, settled, failed)
