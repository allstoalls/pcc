"""A bound method of a container does with the roots of its arguments what it does with a tuple of them.

A program that keeps ``items.append`` in a name calls a function of the runtime.
The ordinary call makes a tuple of the arguments, and the function takes them
out of it again. ``pcc_container_method_call_roots`` calls the operation with the
roots that hold the arguments. ``as_called``: when it makes the call it has done
what the function does for the same arguments, step by step, with the same
answer or exception, and when it does not, it has done nothing, so the ordinary
call goes on.

``container_method_source.py`` has all the ways as the runtime has them.
"""
from __future__ import annotations

from pcc.proof.container_method_source import Event, add_called, append_called, get_called, quick, setdefault_called
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Type


def right(said: And[Bool, list[Event]], whole: And[Bool, list[Event]]) -> Type:
    """The short way has done what the whole one does, or nothing."""
    match said:
        case Both(True, done):
            return Eq[whole, Both(True, done)]
        case Both(False, done):
            return Eq[done, []]


def called(appends: Bool, adds: Bool, gets: Bool, one: Bool, failed: Bool) -> And[Bool, list[Event]]:
    """The function of the method that is called, with a tuple of its arguments. The first two take one."""
    return append_called(failed) if appends else add_called(failed) if adds else get_called(one, failed) if gets else setdefault_called(one, failed)


def as_called(function: Bool, none: Bool, appends: Bool, bound: Bool, adds: Bool, gets: Bool, puts: Bool, one: Bool, few: Bool, failed: Bool) -> right(
    quick(function, none, appends, bound, adds, gets, puts, one, few, failed), called(appends, adds, gets, one, failed),
):
    match function, none, appends, bound:
        case (True, False, True, _):
            match one, failed:
                case (True, True):
                    return Refl()
                case (True, False):
                    return Refl()
                case (False, _):
                    return Refl()
        case (True, False, False, True):
            match adds, one, failed:
                case (True, True, True):
                    return Refl()
                case (True, True, False):
                    return Refl()
                case (True, False, _):
                    return Refl()
                case (False, _, _):
                    match gets, puts, few, one, failed:
                        case (True, _, True, True, True):
                            return Refl()
                        case (True, _, True, True, False):
                            return Refl()
                        case (True, _, True, False, True):
                            return Refl()
                        case (True, _, True, False, False):
                            return Refl()
                        case (False, True, True, True, True):
                            return Refl()
                        case (False, True, True, True, False):
                            return Refl()
                        case (False, True, True, False, True):
                            return Refl()
                        case (False, True, True, False, False):
                            return Refl()
                        case (_, _, False, _, _):
                            match gets, puts:
                                case (True, _):
                                    return Refl()
                                case (False, True):
                                    return Refl()
                                case (False, False):
                                    return Refl()
                        case (False, False, True, _, _):
                            return Refl()
        case (True, True, _, _):
            return Refl()
        case (True, False, False, False):
            return Refl()
        case (False, _, _, _):
            return Refl()
