"""A process with one thread takes a field and asks for a method's code as the ordinary way does.

``_field_alone`` leaves out the test that its object is one of the collector's,
the lock and the atomic counts. ``field_as_before``: when it has the field, it
has done what ``py_instance_get_field`` does, and when it has none, it has done
nothing, so that goes on. ``entry_as_before``: an answer of
``pcc_class_has_native_entry_alone`` is the one of ``py_obj_method_has_native_entry``,
with the same counts, unless it leaves the question to that.

``made_once``: a builtin type that has been made is given without the lock of
its makers. They put it in its place once, when it is whole.

``lone_field_source.py`` has all the ways as the runtime has them. That the
process has one thread while it runs one is ``sole_thread.py``.
"""
from __future__ import annotations

from pcc.proof.lone_field_source import Ask, Event, Up, entry, entry_alone, field, field_alone, types_are_made
from pcc.proof.prelude import And, Both, Eq, Refl, Tt, Unit
from pcc.proof.runtime import Bool, Type


def right(said: And[Bool, list[Event]], whole: And[Bool, list[Event]]) -> Type:
    """The short way has done what the whole one does, or nothing."""
    match said:
        case Both(True, done):
            return Eq[whole, Both(True, done)]
        case Both(False, done):
            return Eq[done, []]


def field_as_before(
    address: Bool, plain: Bool, below: Bool, beyond: Bool, negative: Bool, outside: Bool, some_hook: Bool, hooked: Bool, small: Bool, some: Bool,
    counted: Bool,
) -> right(
    field_alone(address, plain, below, beyond, negative, outside, some_hook, hooked, small, some, counted),
    field(address, plain, below, negative, outside, some_hook, hooked, small, some, counted),
):
    match address, negative, plain, below, beyond, outside:
        case (True, False, True, _, _, False):
            match some_hook, hooked, small, some, counted:
                case (True, True, _, _, _):
                    return Refl()
                case (True, False, True, _, _):
                    return Refl()
                case (True, False, False, True, True):
                    return Refl()
                case (True, False, False, True, False):
                    return Refl()
                case (True, False, False, False, _):
                    return Refl()
                case (False, _, True, _, _):
                    return Refl()
                case (False, _, False, True, True):
                    return Refl()
                case (False, _, False, True, False):
                    return Refl()
                case (False, _, False, False, _):
                    return Refl()
        case (True, False, False, False, False, False):
            match some_hook, hooked, small, some, counted:
                case (True, True, _, _, _):
                    return Refl()
                case (True, False, True, _, _):
                    return Refl()
                case (True, False, False, True, True):
                    return Refl()
                case (True, False, False, True, False):
                    return Refl()
                case (True, False, False, False, _):
                    return Refl()
                case (False, _, True, _, _):
                    return Refl()
                case (False, _, False, True, True):
                    return Refl()
                case (False, _, False, True, False):
                    return Refl()
                case (False, _, False, False, _):
                    return Refl()
        case (False, _, _, _, _, _):
            return Refl()
        case (True, True, _, _, _, _):
            return Refl()
        case (True, False, True, _, _, True):
            return Refl()
        case (True, False, False, True, _, _):
            return Refl()
        case (True, False, False, False, True, _):
            return Refl()
        case (True, False, False, False, False, True):
            return Refl()


def the_same(said: And[Bool, list[Event]], whole: And[Bool, list[Event]]) -> Type:
    """The short way leaves the question, or it has the answer and has done the same."""
    match said:
        case Both(_, [Ask(), *_]):
            return Unit
        case _:
            return Eq[said, whole]


def entry_as_before(
    address: Bool, plain: Bool, below: Bool, beyond: Bool, recorded: Bool, same_code: Bool, free: Bool, dict: Bool, has: Bool, lacks: Bool,
) -> the_same(entry_alone(address, plain, below, beyond, recorded, same_code, free, dict, has, lacks), entry(True, recorded, same_code, free, dict, has, lacks)):
    match address, plain, below, beyond:
        case (False, _, _, _):
            return Tt()
        case (True, False, True, _):
            return Tt()
        case (True, False, False, True):
            return Tt()
        case (True, True, _, _):
            match recorded, same_code, free, dict, has, lacks:
                case (True, True, True, True, True, True):
                    return Refl()
                case (True, True, True, True, True, False):
                    return Refl()
                case (True, True, True, True, False, True):
                    return Refl()
                case (True, True, True, True, False, False):
                    return Refl()
                case (True, True, True, False, _, _):
                    return Refl()
                case (True, True, False, _, _, _):
                    return Refl()
                case (True, False, _, _, _, _):
                    return Refl()
                case (False, _, _, _, _, _):
                    return Refl()
        case (True, False, False, False):
            match recorded, same_code, free, dict, has, lacks:
                case (True, True, True, True, True, True):
                    return Refl()
                case (True, True, True, True, True, False):
                    return Refl()
                case (True, True, True, True, False, True):
                    return Refl()
                case (True, True, True, True, False, False):
                    return Refl()
                case (True, True, True, False, _, _):
                    return Refl()
                case (True, True, False, _, _, _):
                    return Refl()
                case (True, False, _, _, _, _):
                    return Refl()
                case (False, _, _, _, _, _):
                    return Refl()


def made_once() -> Eq[types_are_made(), True]:
    return Refl()
