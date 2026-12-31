"""The ``__init__`` of list, dict or set does with the slot of its argument what it does with a tuple of its arguments.

``super().__init__(items)`` in a class over list, dict or set finds the method
of the container. The ordinary call makes a tuple of the arguments and binds it
to ``(self, *args, **kwargs)``, and the method takes them out again.
``pcc_inherited_init_call`` gives the slot of the argument to the operation.
``as_called``: when it makes the call it has done what the method does for the
same arguments, step by step, with the same answer or exception, and when it
does not, it has done nothing, so the ordinary call goes on, with its errors.

There is one difference that a program cannot see: the short way does not take
the items out of a list or set that has none, as that of a new instance.
``changes`` leaves this step out of the ordinary call. Only the items of an
argument can raise, hence ``one and failed``.

``container_init_source.py`` has all the ways as the runtime has them.
"""
from __future__ import annotations

from pcc.proof.container_init_source import Clear, Event, Fill, Names, Raise, Twice, container_called, dict_called, quick
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Type


def right(said: And[Bool, list[Event]], whole: And[Bool, list[Event]]) -> Type:
    """The short way has done what the whole one does, or nothing."""
    match said:
        case Both(True, done):
            return Eq[whole, Both(True, done)]
        case Both(False, done):
            return Eq[done, []]


def without_clear(done: list[Event]) -> list[Event]:
    match done:
        case []:
            return []
        case [first, *rest]:
            match first:
                case Clear():
                    return rest
                case Fill():
                    return done
                case Twice():
                    return done
                case Names():
                    return done
                case Raise():
                    return done


def changes(holds: Bool, whole: And[Bool, list[Event]]) -> And[Bool, list[Event]]:
    """What a call does to a container that has items or none: taking them out of an empty one is nothing."""
    match whole:
        case Both(made, done):
            return Both(made, done if holds else without_clear(done))


def called(paired: Bool, few: Bool, named: Bool, taken: Bool, listed: Bool, one: Bool, itself: Bool, failed: Bool) -> And[Bool, list[Event]]:
    """The method with a tuple of its arguments."""
    return dict_called(few, named, one, failed) if paired else container_called(few, named, taken, listed, one, itself, failed)


def with_receiver(
    few: Bool, named: Bool, taken: Bool, listed: Bool, paired: Bool, own: Bool, frozen: Bool, holds: Bool, one: Bool, itself: Bool,
    failed: Bool,
) -> right(
    quick(True, False, False, few, named, listed, paired, own, frozen, holds, one, itself, one and failed),
    changes(holds, called(not listed and paired, few, named, taken, listed, one, itself, one and failed)),
):
    match few, named, listed, paired:
        case (False, _, _, _):
            return Refl()
        case (True, True, True, _):
            return Refl()
        case (True, True, False, False):
            return Refl()
        case (True, True, False, True):
            match own:
                case False:
                    return Refl()
                case True:
                    match holds, one, itself, failed:
                        case (True, True, _, True):
                            return Refl()
                        case (True, True, _, False):
                            return Refl()
                        case (True, False, _, _):
                            return Refl()
                        case (False, True, _, True):
                            return Refl()
                        case (False, True, _, False):
                            return Refl()
                        case (False, False, _, _):
                            return Refl()
        case (True, False, True, _):
            match own:
                case False:
                    return Refl()
                case True:
                    match holds, one, itself, failed:
                        case (True, True, True, True):
                            return Refl()
                        case (True, True, True, False):
                            return Refl()
                        case (True, True, False, True):
                            return Refl()
                        case (True, True, False, False):
                            return Refl()
                        case (True, False, _, _):
                            return Refl()
                        case (False, True, True, True):
                            return Refl()
                        case (False, True, True, False):
                            return Refl()
                        case (False, True, False, True):
                            return Refl()
                        case (False, True, False, False):
                            return Refl()
                        case (False, False, _, _):
                            return Refl()
        case (True, False, False, True):
            match own:
                case False:
                    return Refl()
                case True:
                    match holds, one, itself, failed:
                        case (True, True, _, True):
                            return Refl()
                        case (True, True, _, False):
                            return Refl()
                        case (True, False, _, _):
                            return Refl()
                        case (False, True, _, True):
                            return Refl()
                        case (False, True, _, False):
                            return Refl()
                        case (False, False, _, _):
                            return Refl()
        case (True, False, False, False):
            match own, frozen:
                case (False, _):
                    return Refl()
                case (True, True):
                    return Refl()
                case (True, False):
                    match holds, one, itself, failed:
                        case (True, True, _, True):
                            return Refl()
                        case (True, True, _, False):
                            return Refl()
                        case (True, False, _, _):
                            return Refl()
                        case (False, True, _, True):
                            return Refl()
                        case (False, True, _, False):
                            return Refl()
                        case (False, False, _, _):
                            return Refl()


def as_called(
    initializer: Bool, within: Bool, empty: Bool, few: Bool, named: Bool, taken: Bool, listed: Bool, paired: Bool, own: Bool,
    frozen: Bool, holds: Bool, one: Bool, itself: Bool, failed: Bool,
) -> right(
    quick(initializer, within, empty, few, named, listed, paired, own, frozen, holds, one, itself, one and failed),
    changes(holds, called(not listed and paired, few, named, taken, listed, one, itself, one and failed)),
):
    match initializer, within, empty:
        case (False, _, _):
            return Refl()
        case (True, True, True):
            return Refl()
        case (True, True, False):
            return with_receiver(few, named, taken, listed, paired, own, frozen, holds, one, itself, failed)
        case (True, False, _):
            return with_receiver(few, named, taken, listed, paired, own, frozen, holds, one, itself, failed)
