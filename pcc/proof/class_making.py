"""A call of a program's class from the record of the class does what the general call does.

The general call asks the metaclass for a ``__call__``, compares the class with
the builtin type objects, looks for a ``__new__`` and an ``__init__`` and for
what the bases have, each time. None of it changes until a class changes, which
moves the epoch that the record is kept with. ``plain_as_called``,
``exception_as_called`` and ``text_as_called``: where the record says how the
instance is made, the call makes it that way, runs the same ``__init__`` with the
same arguments and raises where the general call does, or it has done nothing
and leaves the call to that. An exception keeps the same ``args``, though the
values of a call that were in slots need no tuple when there is one.

``class_making_source.py`` has all these ways as the runtime has them.

``alone_as_made``: the only thread calls an exception class without an
``__init__`` with no argument or one the way the record's call does, without
roots of its own.

``fresh_cells``: while no other thread can run, ``_exc_new_alone`` fills the
cells of a new exception object, which hold nothing yet, by plain stores with a
reference each. A store into a cell of an object that others know takes the new
reference and lets go of what was there: here that is the same.
"""
from __future__ import annotations

from pcc.proof.callable_birth import Drop, Step, Take
from pcc.proof.class_making_source import (
    Event, New, allotted_plain, allotted_raised, allotted_text, called_plain, called_raised, called_text, made_plain, made_raised, made_text,
    alone_raised, recorded_plain, recorded_raised, recorded_text,
)
from pcc.proof.lists import append
from pcc.proof.prelude import And, Both, Eq, Refl, Tt, Unit
from pcc.proof.runtime import Bool, Nat, Type


def in_place(first: list[Event], done: list[Event]) -> list[Event]:
    """``done`` with what the ``__new__`` did where it says that it ran."""
    match done:
        case []:
            return []
        case [New(), *rest]:
            return append(first, rest)
        case [other, *rest]:
            return [other, *rest]


def whole(allotted: And[Bool, list[Event]], called: And[Bool, list[Event]]) -> And[Bool, list[Event]]:
    match allotted, called:
        case (Both(_, first), Both(said, done)):
            return Both(said, in_place(first, done))


def right(recorded: And[Bool, list[Event]], made: And[Bool, list[Event]], general: And[Bool, list[Event]]) -> Type:
    """With a record the short way has done what the general one does, or nothing."""
    match recorded:
        case Both(False, _):
            return Unit
        case Both(True, _):
            match made:
                case Both(True, done):
                    return Eq[general, Both(True, done)]
                case Both(False, done):
                    return Eq[done, []]


def plain_as_called(
    metaclass: Bool, calls: Bool, has_new: Bool, new_put: Bool, init_put: Bool, has_init: Bool, compiled: Bool, objects: Bool, retired: Bool,
    some: Bool, named: Bool, failed: Bool, odd: Bool,
) -> right(
    recorded_plain(metaclass, calls, has_new, new_put, init_put, has_init, compiled, objects), made_plain(has_init, retired, failed, odd),
    whole(allotted_plain(has_new, new_put), called_plain(metaclass, calls, init_put, has_init, compiled, some, named, failed, odd)),
):
    """A class whose bases are program classes and object."""
    match metaclass, calls:
        case (True, True):
            return Tt()
        case (True, False):
            match has_new, new_put, init_put, has_init, compiled, objects:
                case (True, _, _, _, _, _):
                    return Tt()
                case (False, True, _, _, _, _):
                    return Tt()
                case (False, False, True, _, _, _):
                    return Tt()
                case (False, False, False, True, False, _):
                    return Tt()
                case (False, False, False, True, True, True):
                    return Tt()
                case (False, False, False, True, True, False):
                    match retired:
                        case True:
                            return Refl()
                        case False:
                            match named, some, failed, odd:
                                case (True, _, True, _):
                                    return Refl()
                                case (True, _, False, True):
                                    return Refl()
                                case (True, _, False, False):
                                    return Refl()
                                case (False, True, True, _):
                                    return Refl()
                                case (False, True, False, True):
                                    return Refl()
                                case (False, True, False, False):
                                    return Refl()
                                case (False, False, True, _):
                                    return Refl()
                                case (False, False, False, True):
                                    return Refl()
                                case (False, False, False, False):
                                    return Refl()
                case (False, False, False, False, _, _):
                    return Tt()
        case (False, _):
            match has_new, new_put, init_put, has_init, compiled, objects:
                case (True, _, _, _, _, _):
                    return Tt()
                case (False, True, _, _, _, _):
                    return Tt()
                case (False, False, True, _, _, _):
                    return Tt()
                case (False, False, False, True, False, _):
                    return Tt()
                case (False, False, False, True, True, True):
                    return Tt()
                case (False, False, False, True, True, False):
                    match retired:
                        case True:
                            return Refl()
                        case False:
                            match named, some, failed, odd:
                                case (True, _, True, _):
                                    return Refl()
                                case (True, _, False, True):
                                    return Refl()
                                case (True, _, False, False):
                                    return Refl()
                                case (False, True, True, _):
                                    return Refl()
                                case (False, True, False, True):
                                    return Refl()
                                case (False, True, False, False):
                                    return Refl()
                                case (False, False, True, _):
                                    return Refl()
                                case (False, False, False, True):
                                    return Refl()
                                case (False, False, False, False):
                                    return Refl()
                case (False, False, False, False, _, _):
                    return Tt()


def exception_as_called(
    metaclass: Bool, calls: Bool, has_new: Bool, first: Bool, new_put: Bool, init_put: Bool, has_init: Bool, compiled: Bool, objects: Bool, retired: Bool,
    words: Bool, many: Bool, one: Bool, several: Bool, named: Bool, failed: Bool, odd: Bool,
) -> right(
    recorded_raised(metaclass, calls, has_new, new_put, init_put, has_init, compiled, objects), made_raised(has_init, retired, words, many, one, several, named, failed, odd),
    whole(allotted_raised(has_new, first, new_put, one, several), called_raised(metaclass, calls, init_put, has_init, compiled, named, failed, odd)),
):
    """A subclass of an exception without members of its own."""
    match metaclass, calls:
        case (True, True):
            return Tt()
        case (True, False):
            match has_new, new_put, init_put, has_init, compiled, objects:
                case (True, _, _, _, _, _):
                    return Tt()
                case (False, True, _, _, _, _):
                    return Tt()
                case (False, False, True, _, _, _):
                    return Tt()
                case (False, False, False, True, False, _):
                    return Tt()
                case (False, False, False, True, True, True):
                    return Tt()
                case (False, False, False, True, True, False):
                    match retired:
                        case True:
                            return Refl()
                        case False:
                            match named, several, one, words, many, failed, odd:
                                case (True, _, _, True, True, _, _):
                                    return Refl()
                                case (True, True, _, True, False, True, _):
                                    return Refl()
                                case (True, True, _, True, False, False, True):
                                    return Refl()
                                case (True, True, _, True, False, False, False):
                                    return Refl()
                                case (True, True, _, False, _, True, _):
                                    return Refl()
                                case (True, True, _, False, _, False, True):
                                    return Refl()
                                case (True, True, _, False, _, False, False):
                                    return Refl()
                                case (True, False, True, True, False, True, _):
                                    return Refl()
                                case (True, False, True, True, False, False, True):
                                    return Refl()
                                case (True, False, True, True, False, False, False):
                                    return Refl()
                                case (True, False, True, False, _, True, _):
                                    return Refl()
                                case (True, False, True, False, _, False, True):
                                    return Refl()
                                case (True, False, True, False, _, False, False):
                                    return Refl()
                                case (True, False, False, True, False, True, _):
                                    return Refl()
                                case (True, False, False, True, False, False, True):
                                    return Refl()
                                case (True, False, False, True, False, False, False):
                                    return Refl()
                                case (True, False, False, False, _, True, _):
                                    return Refl()
                                case (True, False, False, False, _, False, True):
                                    return Refl()
                                case (True, False, False, False, _, False, False):
                                    return Refl()
                                case (False, _, _, True, True, _, _):
                                    return Refl()
                                case (False, True, _, True, False, True, _):
                                    return Refl()
                                case (False, True, _, True, False, False, True):
                                    return Refl()
                                case (False, True, _, True, False, False, False):
                                    return Refl()
                                case (False, True, _, False, _, True, _):
                                    return Refl()
                                case (False, True, _, False, _, False, True):
                                    return Refl()
                                case (False, True, _, False, _, False, False):
                                    return Refl()
                                case (False, False, True, True, False, True, _):
                                    return Refl()
                                case (False, False, True, True, False, False, True):
                                    return Refl()
                                case (False, False, True, True, False, False, False):
                                    return Refl()
                                case (False, False, True, False, _, True, _):
                                    return Refl()
                                case (False, False, True, False, _, False, True):
                                    return Refl()
                                case (False, False, True, False, _, False, False):
                                    return Refl()
                                case (False, False, False, True, False, True, _):
                                    return Refl()
                                case (False, False, False, True, False, False, True):
                                    return Refl()
                                case (False, False, False, True, False, False, False):
                                    return Refl()
                                case (False, False, False, False, _, True, _):
                                    return Refl()
                                case (False, False, False, False, _, False, True):
                                    return Refl()
                                case (False, False, False, False, _, False, False):
                                    return Refl()
                case (False, False, False, False, _, _):
                    match named, several, one, words, many:
                        case (True, _, _, _, _):
                            return Refl()
                        case (False, _, _, True, True):
                            return Refl()
                        case (False, True, _, True, False):
                            return Refl()
                        case (False, True, _, False, _):
                            return Refl()
                        case (False, False, True, True, False):
                            return Refl()
                        case (False, False, True, False, _):
                            return Refl()
                        case (False, False, False, True, False):
                            return Refl()
                        case (False, False, False, False, _):
                            return Refl()
        case (False, _):
            match has_new, new_put, init_put, has_init, compiled, objects:
                case (True, _, _, _, _, _):
                    return Tt()
                case (False, True, _, _, _, _):
                    return Tt()
                case (False, False, True, _, _, _):
                    return Tt()
                case (False, False, False, True, False, _):
                    return Tt()
                case (False, False, False, True, True, True):
                    return Tt()
                case (False, False, False, True, True, False):
                    match retired:
                        case True:
                            return Refl()
                        case False:
                            match named, several, one, words, many, failed, odd:
                                case (True, _, _, True, True, _, _):
                                    return Refl()
                                case (True, True, _, True, False, True, _):
                                    return Refl()
                                case (True, True, _, True, False, False, True):
                                    return Refl()
                                case (True, True, _, True, False, False, False):
                                    return Refl()
                                case (True, True, _, False, _, True, _):
                                    return Refl()
                                case (True, True, _, False, _, False, True):
                                    return Refl()
                                case (True, True, _, False, _, False, False):
                                    return Refl()
                                case (True, False, True, True, False, True, _):
                                    return Refl()
                                case (True, False, True, True, False, False, True):
                                    return Refl()
                                case (True, False, True, True, False, False, False):
                                    return Refl()
                                case (True, False, True, False, _, True, _):
                                    return Refl()
                                case (True, False, True, False, _, False, True):
                                    return Refl()
                                case (True, False, True, False, _, False, False):
                                    return Refl()
                                case (True, False, False, True, False, True, _):
                                    return Refl()
                                case (True, False, False, True, False, False, True):
                                    return Refl()
                                case (True, False, False, True, False, False, False):
                                    return Refl()
                                case (True, False, False, False, _, True, _):
                                    return Refl()
                                case (True, False, False, False, _, False, True):
                                    return Refl()
                                case (True, False, False, False, _, False, False):
                                    return Refl()
                                case (False, _, _, True, True, _, _):
                                    return Refl()
                                case (False, True, _, True, False, True, _):
                                    return Refl()
                                case (False, True, _, True, False, False, True):
                                    return Refl()
                                case (False, True, _, True, False, False, False):
                                    return Refl()
                                case (False, True, _, False, _, True, _):
                                    return Refl()
                                case (False, True, _, False, _, False, True):
                                    return Refl()
                                case (False, True, _, False, _, False, False):
                                    return Refl()
                                case (False, False, True, True, False, True, _):
                                    return Refl()
                                case (False, False, True, True, False, False, True):
                                    return Refl()
                                case (False, False, True, True, False, False, False):
                                    return Refl()
                                case (False, False, True, False, _, True, _):
                                    return Refl()
                                case (False, False, True, False, _, False, True):
                                    return Refl()
                                case (False, False, True, False, _, False, False):
                                    return Refl()
                                case (False, False, False, True, False, True, _):
                                    return Refl()
                                case (False, False, False, True, False, False, True):
                                    return Refl()
                                case (False, False, False, True, False, False, False):
                                    return Refl()
                                case (False, False, False, False, _, True, _):
                                    return Refl()
                                case (False, False, False, False, _, False, True):
                                    return Refl()
                                case (False, False, False, False, _, False, False):
                                    return Refl()
                case (False, False, False, False, _, _):
                    match named, several, one, words, many:
                        case (True, _, _, _, _):
                            return Refl()
                        case (False, _, _, True, True):
                            return Refl()
                        case (False, True, _, True, False):
                            return Refl()
                        case (False, True, _, False, _):
                            return Refl()
                        case (False, False, True, True, False):
                            return Refl()
                        case (False, False, True, False, _):
                            return Refl()
                        case (False, False, False, True, False):
                            return Refl()
                        case (False, False, False, False, _):
                            return Refl()


def text_as_called(
    metaclass: Bool, calls: Bool, has_new: Bool, first: Bool, new_put: Bool, init_put: Bool, has_init: Bool, compiled: Bool, objects: Bool, retired: Bool,
    words: Bool, many: Bool, named: Bool, failed: Bool, odd: Bool,
) -> right(
    recorded_text(metaclass, calls, has_new, new_put, init_put, has_init, compiled, objects), made_text(has_init, retired, words, many, named, failed, odd),
    whole(allotted_text(has_new, first, new_put), called_text(metaclass, calls, init_put, has_init, compiled, failed, odd)),
):
    """A subclass of str."""
    match metaclass, calls:
        case (True, True):
            return Tt()
        case (True, False):
            match has_new, new_put, init_put, has_init, compiled, objects:
                case (True, _, _, _, _, _):
                    return Tt()
                case (False, True, _, _, _, _):
                    return Tt()
                case (False, False, True, _, _, _):
                    return Tt()
                case (False, False, False, True, False, _):
                    return Tt()
                case (False, False, False, True, True, True):
                    return Tt()
                case (False, False, False, True, True, False):
                    match retired:
                        case True:
                            return Refl()
                        case False:
                            match named, words, many, failed, odd:
                                case (True, _, _, _, _):
                                    return Refl()
                                case (False, True, True, _, _):
                                    return Refl()
                                case (False, True, False, True, _):
                                    return Refl()
                                case (False, True, False, False, True):
                                    return Refl()
                                case (False, True, False, False, False):
                                    return Refl()
                                case (False, False, _, True, _):
                                    return Refl()
                                case (False, False, _, False, True):
                                    return Refl()
                                case (False, False, _, False, False):
                                    return Refl()
                case (False, False, False, False, _, _):
                    match named, words, many:
                        case (True, _, _):
                            return Refl()
                        case (False, True, True):
                            return Refl()
                        case (False, True, False):
                            return Refl()
                        case (False, False, _):
                            return Refl()
        case (False, _):
            match has_new, new_put, init_put, has_init, compiled, objects:
                case (True, _, _, _, _, _):
                    return Tt()
                case (False, True, _, _, _, _):
                    return Tt()
                case (False, False, True, _, _, _):
                    return Tt()
                case (False, False, False, True, False, _):
                    return Tt()
                case (False, False, False, True, True, True):
                    return Tt()
                case (False, False, False, True, True, False):
                    match retired:
                        case True:
                            return Refl()
                        case False:
                            match named, words, many, failed, odd:
                                case (True, _, _, _, _):
                                    return Refl()
                                case (False, True, True, _, _):
                                    return Refl()
                                case (False, True, False, True, _):
                                    return Refl()
                                case (False, True, False, False, True):
                                    return Refl()
                                case (False, True, False, False, False):
                                    return Refl()
                                case (False, False, _, True, _):
                                    return Refl()
                                case (False, False, _, False, True):
                                    return Refl()
                                case (False, False, _, False, False):
                                    return Refl()
                case (False, False, False, False, _, _):
                    match named, words, many:
                        case (True, _, _):
                            return Refl()
                        case (False, True, True):
                            return Refl()
                        case (False, True, False):
                            return Refl()
                        case (False, False, _):
                            return Refl()


def alone_as_made(has_init: Bool, retired: Bool, one: Bool, failed: Bool, odd: Bool) -> right(
    Both(True, []), alone_raised(has_init, one), made_raised(has_init, retired, True, False, one, False, False, failed, odd),
):
    match has_init, one:
        case (True, _):
            return Refl()
        case (False, True):
            return Refl()
        case (False, False):
            return Refl()


def let_go(before: list[Nat]) -> list[Step]:
    match before:
        case []:
            return []
        case [object, *rest]:
            return [Drop(object), *let_go(rest)]


def stored(before: list[Nat], object: Nat) -> list[Step]:
    """The store of ``object`` into a cell that holds ``before``, one object or none."""
    return [Take(object), *let_go(before)]


def fresh_cells(cls: Nat, argument: Nat) -> Eq[append(stored([], cls), stored([], argument)), [Take(cls), Take(argument)]]:
    return Refl()
