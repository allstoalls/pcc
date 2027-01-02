"""An error of the conversion to a machine number is seen by looking at the number.

Code that reads an item of a list of floats, or a field that a class says is a
float, asks the runtime for the number of an object that may be anything. To
ask after each one whether an error is pending is a second call. It asks only
after a zero.

``a_zero_is_enough``: that finds an error exactly when there is one, whether
the object's own number is zero or not. ``a_number_is_kept``: without an error
the answer is the number of the object and not a zero in its place.

``failed`` is the answer of ``py_err_occurred`` after the conversion, and no
error was pending before the call, except for the one that explains why there
is no object: the code generator asks after each call that can raise. That the
compare with zero also finds the negative one, and that a pending error stays
until it is asked for, are premises.
"""
from __future__ import annotations

from pcc.proof.checked_float_source import Convert, Converted, Event, Number, Own, Raise, Zero, checked
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool


def pending(done: list[Event], failed: Bool, before: Bool) -> Bool:
    """Whether an error is there after these events."""
    match done:
        case []:
            return before
        case [Raise(), *_]:
            return True
        case [Convert(), *rest]:
            return True if failed else pending(rest, failed, before)


def zero(number: Number, own: Bool) -> Bool:
    """Whether the number is zero, when ``own`` says it of the object's own."""
    match number:
        case Zero():
            return True
        case Own():
            return own
        case Converted():
            return own


def after(way: And[Number, list[Event]], failed: Bool, before: Bool) -> Bool:
    match way:
        case Both(_, done):
            return pending(done, failed, before)


def found(way: And[Number, list[Event]], own: Bool, failed: Bool, before: Bool) -> Bool:
    """Whether the code, which asks only after a zero, goes to its handler."""
    match way:
        case Both(number, done):
            return pending(done, failed, before) if zero(number, own) else False


def conversion(failed: Bool) -> And[Number, list[Event]]:
    return Both(Zero(), [Convert()]) if failed else Both(Converted(), [Convert()])


def seen(failed: Bool, own: Bool) -> Eq[found(conversion(failed), own, failed, False), after(conversion(failed), failed, False)]:
    if failed:
        return Refl()
    if own:
        return Refl()
    return Refl()


def own_number(own: Bool, failed: Bool) -> Eq[found(Both(Own(), []), own, failed, False), False]:
    """Nothing asks for an error that is not there: a zero of the object costs one more question."""
    if own:
        return Refl()
    return Refl()


def a_zero_is_enough(
    none: Bool, small: Bool, real: Bool, whole: Bool, truth: Bool, within: Bool, foreign: Bool, failed: Bool, own: Bool,
) -> Eq[
    found(checked(none, small, real, whole, truth, within, foreign, failed), own, failed, none),
    after(checked(none, small, real, whole, truth, within, foreign, failed), failed, none),
]:
    if none:
        return Refl()
    if small:
        return own_number(own, failed)
    if real:
        return own_number(own, failed)
    if whole:
        return seen(failed, own)
    if truth:
        return seen(failed, own)
    if within:
        return seen(failed, own)
    if foreign:
        return seen(failed, own)
    return Refl()


def kept(way: And[Number, list[Event]]) -> Bool:
    match way:
        case Both(Zero(), _):
            return False
        case Both(Own(), _):
            return True
        case Both(Converted(), _):
            return True


def sound(way: And[Number, list[Event]], failed: Bool, before: Bool) -> Bool:
    """There is an error, or the number is the object's."""
    return True if after(way, failed, before) else kept(way)


def converted(failed: Bool) -> Eq[sound(conversion(failed), failed, False), True]:
    if failed:
        return Refl()
    return Refl()


def a_number_is_kept(
    none: Bool, small: Bool, real: Bool, whole: Bool, truth: Bool, within: Bool, foreign: Bool, failed: Bool,
) -> Eq[sound(checked(none, small, real, whole, truth, within, foreign, failed), failed, none), True]:
    if none:
        return Refl()
    if small:
        return Refl()
    if real:
        return Refl()
    if whole:
        return converted(failed)
    if truth:
        return converted(failed)
    if within:
        return converted(failed)
    if foreign:
        return converted(failed)
    return Refl()
