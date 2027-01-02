"""What is read from its place without a reference is what the counted read gives.

Arithmetic on floats reads the field ``b.x`` or the item ``x[i]``, takes the
number out of the object and is done with it. It asks for the object without a
reference, and looks at it before anything else runs.

``the_same_field`` and ``the_same_item``: where a borrowed read gives an
object, the read that counts gives it too, and nothing was done but to count
it. Both hold for an object that has a count, as every float has that
something holds. ``no_field_with_others`` and ``no_item_with_others``: with a
second thread, which could drop the object in between, there is no answer.
``an_attribute_of_the_class``: only a name that the class keeps in a field is
read so; the record says it, and py_obj_getattr_at believes the same record
(attr_site.py).

``the_place_had_the_last``: a store that puts the number into the
float that is there does it only when the place has its one reference. The
ordinary store would take that and free the float, and hang a new one there
with the same number. So no pointer that could see the change would have been
good afterwards, as for a local in float_slot.py. ``no_hook_is_passed``: and
only where the class has no hook of its own for a store, and no dict shows the
fields. ``nothing_else_is_written``: every other object is left as it is.

That the code looks at the object before it does anything else is a rule for
the code generator: float_tree_lowering.py emits the test of the type and the
load of the number right behind the call.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.borrowed_reads_source import (
    Answer, Event, No, Nothing, There, Try, Write, Yes, attribute, field, item, plain, write_attribute, write_field,
    write_item, write_over,
)
from pcc.proof.lone_field_source import Event as FieldEvent
from pcc.proof.lone_field_source import Up as FieldUp
from pcc.proof.lone_field_source import field_alone
from pcc.proof.lone_list_source import Event as ItemEvent
from pcc.proof.lone_list_source import Up as ItemUp
from pcc.proof.lone_list_source import item_alone
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Nat, impossible, linear


def held(way: And[Answer, list[Event]]) -> Bool:
    """Whether a borrowed read gave an object."""
    match way:
        case Both(There(), _):
            return True
        case Both(Nothing(), _):
            return False
        case Both(No(), _):
            return False
        case Both(Yes(), _):
            return False
        case Both(Try(), _):
            return False


def field_given(way: And[Bool, list[FieldEvent]]) -> Bool:
    """Whether the counted read gave an object and did nothing but to count it."""
    match way:
        case Both(True, []):
            return True
        case Both(True, [FieldUp()]):
            return True
        case Both(_, _):
            return False


def item_given(way: And[Bool, list[ItemEvent]]) -> Bool:
    match way:
        case Both(True, []):
            return True
        case Both(True, [ItemUp()]):
            return True
        case Both(_, _):
            return False


def the_same_field(
    address: Bool, plain: Bool, below: Bool, beyond: Bool, negative: Bool, outside: Bool, unlike: Bool, some_hook: Bool,
    hooked: Bool, small: Bool,
) -> Eq[
    held(field(True, address, plain, below, beyond, negative, outside, unlike, some_hook, hooked)),
    field_given(field_alone(address, plain, below, beyond, negative, outside, unlike, some_hook, hooked, small, True, True)),
]:
    match address, negative, plain, below, beyond, outside, unlike, some_hook, hooked, small:
        case (False, _, _, _, _, _, _, _, _, _):
            return Refl()
        case (True, True, _, _, _, _, _, _, _, _):
            return Refl()
        case (True, False, False, True, _, _, _, _, _, _):
            return Refl()
        case (True, False, False, False, True, _, _, _, _, _):
            return Refl()
        case (True, False, True, _, _, True, _, _, _, _):
            return Refl()
        case (True, False, True, _, _, False, True, _, _, _):
            return Refl()
        case (True, False, True, _, _, False, False, True, True, _):
            return Refl()
        case (True, False, True, _, _, False, False, True, False, True):
            return Refl()
        case (True, False, True, _, _, False, False, True, False, False):
            return Refl()
        case (True, False, True, _, _, False, False, False, _, True):
            return Refl()
        case (True, False, True, _, _, False, False, False, _, False):
            return Refl()
        case (True, False, False, False, False, True, _, _, _, _):
            return Refl()
        case (True, False, False, False, False, False, True, _, _, _):
            return Refl()
        case (True, False, False, False, False, False, False, True, True, _):
            return Refl()
        case (True, False, False, False, False, False, False, True, False, True):
            return Refl()
        case (True, False, False, False, False, False, False, True, False, False):
            return Refl()
        case (True, False, False, False, False, False, False, False, _, True):
            return Refl()
        case (True, False, False, False, False, False, False, False, _, False):
            return Refl()


def no_field_with_others(
    address: Bool, plain: Bool, below: Bool, beyond: Bool, negative: Bool, outside: Bool, unlike: Bool, some_hook: Bool, hooked: Bool,
) -> Eq[held(field(False, address, plain, below, beyond, negative, outside, unlike, some_hook, hooked)), False]:
    return Refl()


def the_same_item(address: Bool, leaving: Bool, negative: Bool, before: Bool, after: Bool, small: Bool, lasting: Bool) -> Eq[
    held(item(True, address, True, leaving, True, False, negative, before, after)),
    item_given(item_alone(address, True, leaving, negative, before, after, True, small, True, False, lasting, False)),
]:
    match address, leaving, negative, before, after, small, lasting:
        case (False, _, _, _, _, _, _):
            return Refl()
        case (True, True, _, _, _, _, _):
            return Refl()
        case (True, False, True, True, _, _, _):
            return Refl()
        case (True, False, True, False, _, True, _):
            return Refl()
        case (True, False, True, False, _, False, True):
            return Refl()
        case (True, False, True, False, _, False, False):
            return Refl()
        case (True, False, False, _, True, _, _):
            return Refl()
        case (True, False, False, _, False, True, _):
            return Refl()
        case (True, False, False, _, False, False, True):
            return Refl()
        case (True, False, False, _, False, False, False):
            return Refl()


def no_item_with_others(
    address: Bool, number: Bool, leaving: Bool, listed: Bool, fixed: Bool, negative: Bool, before: Bool, after: Bool,
) -> Eq[held(item(False, address, number, leaving, listed, fixed, negative, before, after)), False]:
    return Refl()


def an_attribute_of_the_class(knows: Bool, learns: Bool) -> Eq[held(attribute(knows, learns, False)), False]:
    match knows, learns:
        case (True, _):
            return Refl()
        case (False, True):
            return Refl()
        case (False, False):
            return Refl()


# -- stores --------------------------------------------------------------------

def writes(way: And[Answer, list[Event]]) -> Bool:
    match way:
        case Both(_, [Write(), *_]):
            return True
        case Both(_, []):
            return False


def yes(way: And[Answer, list[Event]]) -> Bool:
    match way:
        case Both(Yes(), _):
            return True
        case Both(Nothing(), _):
            return False
        case Both(There(), _):
            return False
        case Both(No(), _):
            return False
        case Both(Try(), _):
            return False


def when_it_writes(
    there: Bool, small: Bool, real: Bool, lasting: Bool, one: Bool,
    wrote: Eq[writes(write_over(there, small, real, lasting, one)), True],
) -> And[Eq[one, True], Eq[real, True]]:
    match there, small, real, lasting, one:
        case (True, False, True, False, True):
            return Both(Refl(), Refl())
        case (True, False, True, False, False):
            return impossible(wrote)
        case (True, False, True, True, _):
            return impossible(wrote)
        case (True, False, False, _, _):
            return impossible(wrote)
        case (True, True, _, _, _):
            return impossible(wrote)
        case (False, _, _, _, _):
            return impossible(wrote)


def the_place_had_the_last(
    others: Nat, there: Bool, small: Bool, real: Bool, lasting: Bool,
    wrote: Eq[writes(write_over(there, small, real, lasting, others + 1 == 1)), True],
) -> Eq[others, 0]:
    """``others`` are the references beside the one of the place itself."""
    return linear(nat_eq_true(others + 1, 1, when_it_writes(there, small, real, lasting, others + 1 == 1, wrote).left))


def nothing_else_is_written(
    there: Bool, small: Bool, lasting: Bool, one: Bool,
) -> Eq[writes(write_over(there, small, False, lasting, one)), False]:
    match there, small:
        case (False, _):
            return Refl()
        case (True, True):
            return Refl()
        case (True, False):
            return Refl()


def it_says_what_it_did(there: Bool, small: Bool, real: Bool, lasting: Bool, one: Bool) -> Eq[
    yes(write_over(there, small, real, lasting, one)), writes(write_over(there, small, real, lasting, one))
]:
    match there, small, real, lasting, one:
        case (False, _, _, _, _):
            return Refl()
        case (True, True, _, _, _):
            return Refl()
        case (True, False, False, _, _):
            return Refl()
        case (True, False, True, True, _):
            return Refl()
        case (True, False, True, False, True):
            return Refl()
        case (True, False, True, False, False):
            return Refl()


def tries(way: And[Answer, list[Event]]) -> Bool:
    match way:
        case Both(Try(), _):
            return True
        case Both(Nothing(), _):
            return False
        case Both(There(), _):
            return False
        case Both(No(), _):
            return False
        case Both(Yes(), _):
            return False


def no_hook_is_passed(there: Bool, dict: Bool) -> And[
    Eq[tries(write_attribute(there, yes(plain(True, True, dict)))), False],
    And[
        Eq[tries(write_field(there, yes(plain(True, True, dict)))), False],
        And[
            Eq[tries(write_attribute(there, yes(plain(False, False, True)))), False],
            Eq[tries(write_field(there, yes(plain(False, False, True)))), False],
        ],
    ],
]:
    if there:
        return Both(Refl(), Both(Refl(), Both(Refl(), Refl())))
    return Both(Refl(), Both(Refl(), Both(Refl(), Refl())))


def only_an_item_of_a_list(there: Bool) -> Eq[tries(write_item(there, False)), False]:
    if there:
        return Refl()
    return Refl()
