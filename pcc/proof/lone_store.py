"""A store lets a slot own a value in a process with one thread as the ordinary store does.

``pcc_gc_store_alone`` counts without atomic operations and without the lock of
the owner. ``field_as_before`` and ``root_as_before``: when it stores, it has
done what ``pcc_gc_store_field_ptr`` and ``pcc_gc_store_root`` do, step by step,
and when it does not, it has done nothing, so those go on. ``cleared_as_before``:
``pcc_gc_clear_root`` is the store of NULL; a slot that has NULL already gets it
once more. ``dropped_as_before`` and ``counted_as_before`` say the same of
``py_decref`` and ``py_incref`` themselves.

``assigned_as_before`` and ``named_as_before``: ``py_instance_assign_field``, with
the name of the field or without it, and ``py_obj_setattr`` find the same field on
their short way. A store by name asks
the record of the class. ``marked`` and ``noted_after``: the mark in it stands
only where nothing else answers for the name, and those answers last until the
epoch of the classes changes, which ends the record.

``lone_store_source.py`` has all the ways as the runtime has them. That the
process has one thread while it runs one is ``sole_thread.py``.
"""
from __future__ import annotations

from pcc.proof.lone_store_source import (
    Event, Mark, Note, assign, assign_alone, clear_owned_root, clear_root, count, count_alone, drop, drop_alone, note, set_named, set_named_alone, store_field, store_field_alone, store_root, store_root_alone,
)
from pcc.proof.orders import not_both
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Pi, Type


def right(said: And[Bool, list[Event]], whole: And[Bool, list[Event]]) -> Type:
    """The short way has done what the whole one does, or nothing."""
    match said:
        case Both(True, done):
            return Eq[whole, Both(True, done)]
        case Both(False, done):
            return Eq[done, []]


def field_as_before(header: Bool, ordinary: Bool, lasting: Bool, dead: Bool, old_header: Bool, old_ordinary: Bool, old_lasting: Bool, others: Bool) -> right(
    store_field_alone(header, ordinary, lasting, dead, old_header, old_ordinary, old_lasting, others),
    store_field(header, ordinary, lasting, dead, old_header, old_ordinary, old_lasting, others),
):
    match header, ordinary, lasting, dead:
        case (True, False, _, _):
            return Refl()
        case (True, True, False, True):
            return Refl()
        case (True, True, False, False):
            match old_header, old_ordinary, old_lasting, others:
                case (False, _, _, _):
                    return Refl()
                case (True, False, _, _):
                    return Refl()
                case (True, True, True, _):
                    return Refl()
                case (True, True, False, True):
                    return Refl()
                case (True, True, False, False):
                    return Refl()
        case (True, True, True, _):
            match old_header, old_ordinary, old_lasting, others:
                case (False, _, _, _):
                    return Refl()
                case (True, False, _, _):
                    return Refl()
                case (True, True, True, _):
                    return Refl()
                case (True, True, False, True):
                    return Refl()
                case (True, True, False, False):
                    return Refl()
        case (False, _, _, _):
            match old_header, old_ordinary, old_lasting, others:
                case (False, _, _, _):
                    return Refl()
                case (True, False, _, _):
                    return Refl()
                case (True, True, True, _):
                    return Refl()
                case (True, True, False, True):
                    return Refl()
                case (True, True, False, False):
                    return Refl()


def root_as_before(same: Bool, header: Bool, ordinary: Bool, lasting: Bool, dead: Bool, old_header: Bool, old_ordinary: Bool, old_lasting: Bool, others: Bool) -> right(
    store_root_alone(same, header, ordinary, lasting, dead, old_header, old_ordinary, old_lasting, others),
    store_root(same, header, ordinary, lasting, dead, old_header, old_ordinary, old_lasting, others),
):
    if same:
        return Refl()
    return field_as_before(header, ordinary, lasting, dead, old_header, old_ordinary, old_lasting, others)


def cleared_as_before(ordinary: Bool, lasting: Bool, dead: Bool, old_header: Bool, old_ordinary: Bool, old_lasting: Bool, others: Bool) -> Eq[
    clear_root(old_header, old_ordinary, old_lasting, others), store_root(False, False, ordinary, lasting, dead, old_header, old_ordinary, old_lasting, others),
]:
    """``pcc_gc_clear_root`` stores NULL, which is no object."""
    match old_header, old_ordinary, old_lasting, others:
        case (False, _, _, _):
            return Refl()
        case (True, False, _, _):
            return Refl()
        case (True, True, True, _):
            return Refl()
        case (True, True, False, True):
            return Refl()
        case (True, True, False, False):
            return Refl()


def cleared_if_owned(owned: Bool, old_header: Bool, old_ordinary: Bool, old_lasting: Bool, others: Bool) -> Eq[
    clear_owned_root(owned, old_header, old_ordinary, old_lasting, others),
    clear_root(old_header, old_ordinary, old_lasting, others) if owned else Both(True, []),
]:
    """``pcc_gc_clear_owned_root`` clears the root, or does nothing to a borrowed value."""
    match owned:
        case True:
            return Refl()
        case False:
            return Refl()


def dropped_as_before(old_header: Bool, old_ordinary: Bool, old_lasting: Bool, others: Bool) -> right(
    drop_alone(old_header, old_ordinary, old_lasting, others), drop(old_header, old_ordinary, old_lasting, others),
):
    match old_header, old_ordinary, old_lasting, others:
        case (False, _, _, _):
            return Refl()
        case (True, False, _, _):
            return Refl()
        case (True, True, True, _):
            return Refl()
        case (True, True, False, True):
            return Refl()
        case (True, True, False, False):
            return Refl()


def counted_as_before(header: Bool, ordinary: Bool, lasting: Bool, dead: Bool) -> right(
    count_alone(header, ordinary, lasting, dead), count(header, ordinary, lasting, dead),
):
    match header, ordinary, lasting, dead:
        case (False, _, _, _):
            return Refl()
        case (True, False, _, _):
            return Refl()
        case (True, True, True, _):
            return Refl()
        case (True, True, False, True):
            return Refl()
        case (True, True, False, False):
            return Refl()


def assigned_as_before(
    header: Bool, plain: Bool, of_a_class: Bool, foreign: Bool, negative: Bool, declared: Bool, unlike: Bool, elsewhere: Bool,
    hooks: Bool, asked: Bool, moved: Bool,
) -> right(
    assign_alone(header, plain, of_a_class, foreign, negative, declared, unlike, hooks, asked, moved),
    assign(header, plain, of_a_class, negative, declared, unlike, elsewhere, hooks, asked, moved),
):
    match header, negative, declared, unlike, moved:
        case (True, False, True, True, _):
            match plain, of_a_class, foreign:
                case (True, _, _):
                    return Refl()
                case (False, True, True):
                    return Refl()
                case (False, True, False):
                    return Refl()
                case (False, False, _):
                    return Refl()
        case (True, False, True, False, False):
            match plain, of_a_class, foreign, hooks, asked:
                case (True, _, _, True, True):
                    return Refl()
                case (True, _, _, True, False):
                    return Refl()
                case (True, _, _, False, _):
                    return Refl()
                case (False, True, True, _, _):
                    return Refl()
                case (False, True, False, True, True):
                    return Refl()
                case (False, True, False, True, False):
                    return Refl()
                case (False, True, False, False, _):
                    return Refl()
                case (False, False, _, _, _):
                    return Refl()
        case (True, False, True, False, True):
            match plain, of_a_class, foreign, hooks, asked:
                case (True, _, _, True, True):
                    return Refl()
                case (True, _, _, True, False):
                    return Refl()
                case (True, _, _, False, _):
                    return Refl()
                case (False, True, True, _, _):
                    return Refl()
                case (False, True, False, True, True):
                    return Refl()
                case (False, True, False, True, False):
                    return Refl()
                case (False, True, False, False, _):
                    return Refl()
                case (False, False, _, _, _):
                    return Refl()
        case (True, False, False, _, _):
            match plain, of_a_class, foreign:
                case (True, _, _):
                    return Refl()
                case (False, True, True):
                    return Refl()
                case (False, True, False):
                    return Refl()
                case (False, False, _):
                    return Refl()
        case (True, True, _, _, _):
            return Refl()
        case (False, _, _, _, _):
            return Refl()


# -- by name -------------------------------------------------------------------

def right_and_noted(said: And[Bool, list[Event]], whole: And[Bool, list[Event]]) -> Type:
    """As ``right``, but the ordinary way also looks at the record. It has the mark already."""
    match said:
        case Both(True, done):
            return Eq[whole, Both(True, [Note(), *done])]
        case Both(False, done):
            return Eq[done, []]


def named_as_before(
    header: Bool, plain: Bool, of_a_class: Bool, foreign: Bool, found: Bool, noted: Bool, field: Bool, described: Bool, hook: Bool, hooked: Bool,
    stream: Bool, builtin: Bool, exception: Bool, moved: Bool, one_kind: Pi[Eq[field, True], lambda _: Eq[described, False]],
    one_type: Pi[Eq[plain, True], lambda _: Eq[foreign, False]],
    means: Pi[Eq[noted, True], lambda _: And[
        Eq[hook, False], And[Eq[stream, False], And[Eq[builtin, False], Eq[exception, False]]],
    ]],
) -> right_and_noted(
    set_named_alone(header, plain, of_a_class, foreign, found, noted, field, moved),
    set_named(header, plain, of_a_class, foreign, found, field, described, hook, hooked, stream, builtin, exception, moved),
):
    match header, found, noted, field, moved:
        case (True, True, True, True, False):
            match means(Refl()), one_kind(Refl()):
                case (Both(Refl(), Both(Refl(), Both(Refl(), Refl()))), Refl()):
                    if plain:
                        match one_type(Refl()):
                            case Refl():
                                return Refl()
                    if of_a_class:
                        if foreign:
                            return Refl()
                        return Refl()
                    return Refl()
        case (True, True, True, True, True):
            match plain, of_a_class, foreign:
                case (True, _, _):
                    return Refl()
                case (False, True, True):
                    return Refl()
                case (False, True, False):
                    return Refl()
                case (False, False, _):
                    return Refl()
        case (True, True, True, False, _):
            match plain, of_a_class, foreign:
                case (True, _, _):
                    return Refl()
                case (False, True, True):
                    return Refl()
                case (False, True, False):
                    return Refl()
                case (False, False, _):
                    return Refl()
        case (True, True, False, _, _):
            match plain, of_a_class, foreign:
                case (True, _, _):
                    return Refl()
                case (False, True, True):
                    return Refl()
                case (False, True, False):
                    return Refl()
                case (False, False, _):
                    return Refl()
        case (True, False, _, _, _):
            match plain, of_a_class, foreign:
                case (True, _, _):
                    return Refl()
                case (False, True, True):
                    return Refl()
                case (False, True, False):
                    return Refl()
                case (False, False, _):
                    return Refl()
        case (False, _, _, _, _):
            return Refl()


def marked(
    found: Bool, field: Bool, described: Bool, hook: Bool, exception: Bool, yes: Eq[note(found, field, described, hook, exception), Both(True, [Mark()])],
) -> And[Eq[field or described, True], And[Eq[hook, False], Eq[exception, False]]]:
    """A record gets the mark only for a field or a data descriptor that no hook and no member of an exception hides."""
    match found, field, described, hook, exception:
        case (True, True, _, False, False):
            return Both(Refl(), Both(Refl(), Refl()))
        case (True, False, True, False, False):
            return Both(Refl(), Both(Refl(), Refl()))


def looks(way: And[Bool, list[Event]]) -> Bool:
    match way:
        case Both(_, [Note(), *_]):
            return True
        case _:
            return False


def noted_after(
    header: Bool, plain: Bool, of_a_class: Bool, foreign: Bool, found: Bool, field: Bool, described: Bool, hook: Bool, hooked: Bool,
    stream: Bool, builtin: Bool, exception: Bool, moved: Bool, other: Eq[stream or builtin, True],
) -> Eq[looks(set_named(header, plain, of_a_class, foreign, found, field, described, hook, hooked, stream, builtin, exception, moved)), False]:
    """Where a stream or a builtin object answers for the name, nobody looks whether to mark it."""
    match header, foreign, stream, builtin:
        case (False, _, _, _):
            return Refl()
        case (True, True, _, _):
            return Refl()
        case (True, False, True, _):
            match plain, of_a_class, hook, hooked:
                case (True, _, True, True):
                    return Refl()
                case (True, _, True, False):
                    return Refl()
                case (True, _, False, _):
                    return Refl()
                case (False, True, True, True):
                    return Refl()
                case (False, True, True, False):
                    return Refl()
                case (False, True, False, _):
                    return Refl()
                case (False, False, _, _):
                    return Refl()
        case (True, False, False, True):
            match plain, of_a_class, hook, hooked:
                case (True, _, True, True):
                    return Refl()
                case (True, _, True, False):
                    return Refl()
                case (True, _, False, _):
                    return Refl()
                case (False, True, True, True):
                    return Refl()
                case (False, True, True, False):
                    return Refl()
                case (False, True, False, _):
                    return Refl()
                case (False, False, _, _):
                    return Refl()
        case (True, False, False, False):
            return not_both(False, other, Refl())
