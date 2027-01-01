"""A lookup of an attribute from the record of its class answers as the whole lookup.

``_attr_load_at`` answers ``inst.name`` from the record that an earlier
lookup left for the class and the name. ``same_answer``: when it answers, the
lookup that it stands for gives the same. That lookup asks for a builtin
member, an exception member and ``__getattribute__`` first, and then does what
the record says. ``asked`` in the record says that those three gave nothing.
Their answers depend on the class and the name only and hold until the epoch
changes, which retires the record. ``missing`` says the same of what a miss asks
last, for a getattr with a default, and of what the class has behind a field. ``same_class_answer``: a read of a class
object from its own record gives what the whole read gives.
``same_value_answer``: so does a getattr with a default of None, a bool, an int,
a float or a str. What these types have never changes.

``attr_load_source.py`` has the new lookup, translated, and what the
translator checks of the old one and of the record: ``as_modelled``.

A record is found by its name. ``finds_the_name``: the loop that compares
eight bytes at a time, and then the rest with the terminator, says yes for the
same name and for no other.
"""
from __future__ import annotations

from pcc.proof.arithmetic import band_right, nat_eq_of_eq, nat_eq_true
from pcc.proof.attr_load_source import (
    Absent, Answer, Bound, ClassValue, Default, Field, FieldValue, Function, Has, Kind, Lacks, Method, ModuleAbsent, NoDict, OtherKind, Own, OwnValue,
    SomethingElse, Undecided, Unsure, ValueOfClass, asked_is_noted_last, class_reads_as_modelled, from_class_record, from_record,
    from_value_record, full_lookup_as_modelled, new_records_are_not_asked, of_field, of_kind, of_own, old_records_are_not_found, value_misses_as_modelled,
)
from pcc.proof.collector_refinement import look
from pcc.proof.lists import append, length, same
from pcc.proof.orders import not_both
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, absurd, sym
from pcc.proof.runtime import Bool, Nat, Pi, linear


# -- the whole lookup ----------------------------------------------------------

def of_own_whole(own: Own, last: Answer) -> Answer:
    match own:
        case Has():
            return OwnValue()
        case Lacks():
            return last
        case NoDict():
            return last
        case Unsure():
            return SomethingElse()


def of_miss(special: Bool, default: Bool) -> Answer:
    return SomethingElse() if special else Default() if default else SomethingElse()


def whole_record(kind: Kind, bound: Bool, own: Own, called: Bool, behind: Bool, special: Bool, default: Bool) -> Answer:
    match kind:
        case Field():
            return FieldValue() if bound else of_own_whole(own, SomethingElse() if behind else of_miss(special, default))
        case Method():
            return of_own_whole(own, Function() if called else Bound())
        case Absent():
            return of_own_whole(own, SomethingElse() if special else Default() if default else SomethingElse())
        case ModuleAbsent():
            return of_own_whole(own, SomethingElse())
        case ClassValue(plain):
            return of_own_whole(own, ValueOfClass() if plain else SomethingElse())
        case OtherKind():
            return SomethingElse()


def whole(
    member: Bool, exception: Bool, hook: Bool, kind: Kind, bound: Bool, own: Own, called: Bool, behind: Bool, special: Bool, default: Bool,
) -> Answer:
    """py_obj_getattr, with a ``default`` py_obj_getattr_with_default, and py_instance_getattr_for_call where ``called``.
    ``behind``: the class or its ``__getattr__`` answers for an empty field. ``special``: the type of a builtin object
    has the name, which a miss asks last."""
    return SomethingElse() if member else SomethingElse() if exception else SomethingElse() if hook else whole_record(
        kind, bound, own, called, behind, special, default
    )


def class_whole(typed: Bool, unbound: Bool, absent: Bool, special: Bool, default: Bool) -> Answer:
    """The same reads of a class object. ``typed`` and ``unbound``: a C type or a builtin container answers before the class.
    ``absent``: neither the class nor its metaclass has the name."""
    return SomethingElse() if typed else SomethingElse() if unbound else (
        (SomethingElse() if special else Default() if default else SomethingElse()) if absent else ValueOfClass()
    )


def value_whole(member: Bool, special: Bool, default: Bool) -> Answer:
    """The same of a value that is no instance: ``member``: its type has the name."""
    return SomethingElse() if member else SomethingElse() if special else Default() if default else SomethingElse()


def decided(answer: Answer) -> Bool:
    match answer:
        case Undecided():
            return False
        case _:
            return True


def of_own_same(own: Own, last: Answer, end: Answer, same: Pi[Eq[decided(last), True], lambda _: Eq[last, end]], yes: Eq[
    decided(of_own(own, last)), True
]) -> Eq[of_own(own, last), of_own_whole(own, end)]:
    """The instance's own dict comes first in both."""
    match own:
        case Has():
            return Refl()
        case Lacks():
            return same(yes)
        case NoDict():
            return same(yes)
        case Unsure():
            return not_both(False, yes, Refl())


def default_same(missing: Bool, default: Bool, special: Bool, quiet: Pi[Eq[missing, True], lambda _: Eq[special, False]], yes: Eq[
    decided(Default() if missing and default else Undecided()), True
]) -> Eq[Default() if missing and default else Undecided(), SomethingElse() if special else Default() if default else SomethingElse()]:
    match missing, default:
        case (True, True):
            match quiet(Refl()):
                case Refl():
                    return Refl()
        case (False, _):
            return not_both(False, yes, Refl())
        case (True, False):
            return not_both(False, yes, Refl())


def method_same(called: Bool, counted: Bool, yes: Eq[decided((Function() if called else Bound()) if counted else Undecided()), True]) -> Eq[
    (Function() if called else Bound()) if counted else Undecided(), Function() if called else Bound()
]:
    if counted:
        return Refl()
    return not_both(False, yes, Refl())


def class_value_same(plain: Bool, counted: Bool, yes: Eq[decided(ValueOfClass() if plain and counted else Undecided()), True]) -> Eq[
    ValueOfClass() if plain and counted else Undecided(), ValueOfClass() if plain else SomethingElse()
]:
    match plain, counted:
        case (True, True):
            return Refl()
        case (False, _):
            return not_both(False, yes, Refl())
        case (True, False):
            return not_both(False, yes, Refl())


def missed_same(missing: Bool, default: Bool, behind: Bool, special: Bool, clear: Pi[Eq[missing, True], lambda _: Eq[behind, False]],
                quiet: Pi[Eq[missing, True], lambda _: Eq[special, False]], yes: Eq[decided(Default() if missing and default else Undecided()), True]) -> Eq[
    Default() if missing and default else Undecided(), SomethingElse() if behind else of_miss(special, default)
]:
    match missing, default:
        case (True, True):
            match clear(Refl()), quiet(Refl()):
                case Refl(), Refl():
                    return Refl()
        case (False, _):
            return not_both(False, yes, Refl())
        case (True, False):
            return not_both(False, yes, Refl())


def empty_same(own: Own, counted: Bool, missing: Bool, default: Bool, behind: Bool, special: Bool, clear: Pi[Eq[missing, True], lambda _: Eq[behind, False]],
               quiet: Pi[Eq[missing, True], lambda _: Eq[special, False]], yes: Eq[decided(of_field(False, counted, own, missing, default)), True]) -> Eq[
    of_field(False, counted, own, missing, default), of_own_whole(own, SomethingElse() if behind else of_miss(special, default))
]:
    """An empty field of an instance whose own dict lacks the name: the default, when a getattr with one has missed it."""
    match own:
        case NoDict():
            return missed_same(missing, default, behind, special, clear, quiet, yes)
        case Lacks():
            return missed_same(missing, default, behind, special, clear, quiet, yes)
        case Has():
            return not_both(False, yes, Refl())
        case Unsure():
            return not_both(False, yes, Refl())


def nothing_same(end: Answer, yes: Eq[False, True]) -> Eq[Undecided(), end]:
    return not_both(False, yes, Refl())


def of_kind_same(
    kind: Kind, bound: Bool, counted: Bool, own: Own, called: Bool, missing: Bool, default: Bool, behind: Bool, special: Bool,
    clear: Pi[Eq[missing, True], lambda _: Eq[behind, False]], quiet: Pi[Eq[missing, True], lambda _: Eq[special, False]],
    yes: Eq[decided(of_kind(kind, bound, counted, own, called, missing, default)), True],
) -> Eq[of_kind(kind, bound, counted, own, called, missing, default), whole_record(kind, bound, own, called, behind, special, default)]:
    match kind:
        case Field():
            match bound, counted:
                case (True, True):
                    return Refl()
                case (True, False):
                    return not_both(False, yes, Refl())
                case (False, _):
                    return empty_same(own, counted, missing, default, behind, special, clear, quiet, yes)
        case Method():
            return of_own_same(
                own, (Function() if called else Bound()) if counted else Undecided(), Function() if called else Bound(),
                lambda e: method_same(called, counted, e), yes,
            )
        case Absent():
            return of_own_same(
                own, Default() if missing and default else Undecided(), SomethingElse() if special else Default() if default else SomethingElse(),
                lambda e: default_same(missing, default, special, quiet, e), yes,
            )
        case ModuleAbsent():
            return of_own_same(own, Undecided(), SomethingElse(), lambda e: nothing_same(SomethingElse(), e), yes)
        case ClassValue(plain):
            return of_own_same(
                own, ValueOfClass() if plain and counted else Undecided(), ValueOfClass() if plain else SomethingElse(),
                lambda e: class_value_same(plain, counted, e), yes,
            )
        case OtherKind():
            return not_both(False, yes, Refl())


def same_answer(
    ready: Bool, found: Bool, asked: Bool, member: Bool, exception: Bool, hook: Bool,
    kind: Kind, bound: Bool, counted: Bool, own: Own, called: Bool, missing: Bool, default: Bool, behind: Bool, special: Bool,
    nothing: Pi[Eq[asked, True], lambda _: And[Eq[member, False], And[Eq[exception, False], Eq[hook, False]]]],
    clear: Pi[Eq[missing, True], lambda _: Eq[behind, False]], quiet: Pi[Eq[missing, True], lambda _: Eq[special, False]],
    yes: Eq[decided(from_record(ready, found, asked, kind, bound, counted, own, called, missing, default)), True],
) -> Eq[
    from_record(ready, found, asked, kind, bound, counted, own, called, missing, default),
    whole(member, exception, hook, kind, bound, own, called, behind, special, default),
]:
    """If the record's lookup answers, the whole lookup gives the same answer."""
    match ready, found, asked:
        case (True, True, True):
            match nothing(Refl()):
                case Both(Refl(), Both(Refl(), Refl())):
                    return of_kind_same(kind, bound, counted, own, called, missing, default, behind, special, clear, quiet, yes)
        case (False, _, _):
            return not_both(False, yes, Refl())
        case (_, False, _):
            return not_both(False, yes, Refl())
        case (_, _, False):
            return not_both(False, yes, Refl())


def same_class_answer(
    ready: Bool, found: Bool, absent: Bool, asked: Bool, missing: Bool, counted: Bool, default: Bool, typed: Bool, unbound: Bool, special: Bool,
    nothing: Pi[Eq[asked, True], lambda _: And[Eq[typed, False], Eq[unbound, False]]],
    quiet: Pi[Eq[missing, True], lambda _: And[And[Eq[typed, False], Eq[unbound, False]], Eq[special, False]]],
    yes: Eq[decided(from_class_record(ready, found, absent, asked, missing, counted, default)), True],
) -> Eq[from_class_record(ready, found, absent, asked, missing, counted, default), class_whole(typed, unbound, absent, special, default)]:
    """The same for a class object: its value, or the default when a getattr with one has missed the name before."""
    match ready, found, absent:
        case (True, True, False):
            match asked, counted:
                case (True, True):
                    match nothing(Refl()):
                        case Both(Refl(), Refl()):
                            return Refl()
                case (False, _):
                    return not_both(False, yes, Refl())
                case (True, False):
                    return not_both(False, yes, Refl())
        case (True, True, True):
            match missing, default:
                case (True, True):
                    match quiet(Refl()):
                        case Both(Both(Refl(), Refl()), Refl()):
                            return Refl()
                case (False, _):
                    return not_both(False, yes, Refl())
                case (True, False):
                    return not_both(False, yes, Refl())
        case (False, _, _):
            return not_both(False, yes, Refl())
        case (True, False, _):
            return not_both(False, yes, Refl())


def same_value_answer(
    ready: Bool, missing: Bool, default: Bool, member: Bool, special: Bool,
    quiet: Pi[Eq[missing, True], lambda _: And[Eq[member, False], Eq[special, False]]],
    yes: Eq[decided(from_value_record(ready, missing, default)), True],
) -> Eq[from_value_record(ready, missing, default), value_whole(member, special, default)]:
    """The default, where a getattr with one has missed the name in a value of the same type."""
    match ready, default, missing:
        case (True, True, True):
            match quiet(Refl()):
                case Both(Refl(), Refl()):
                    return Refl()
        case (False, _, _):
            return not_both(False, yes, Refl())
        case (True, False, _):
            return not_both(False, yes, Refl())
        case (True, True, False):
            return not_both(False, yes, Refl())


def as_modelled() -> And[
    And[Eq[asked_is_noted_last(), True], Eq[new_records_are_not_asked(), True]],
    And[Eq[old_records_are_not_found(), True], And[
        Eq[full_lookup_as_modelled(), True], And[Eq[class_reads_as_modelled(), True], Eq[value_misses_as_modelled(), True]],
    ]],
]:
    """The runtime does what ``whole``, ``class_whole``, ``value_whole``, ``nothing``, ``clear`` and ``quiet`` say."""
    return Both(Both(Refl(), Refl()), Both(Refl(), Both(Refl(), Both(Refl(), Refl()))))


# -- the name ------------------------------------------------------------------

def begins(text: list[Nat], memory: list[Nat]) -> Bool:
    """The memory begins with this text: what a comparison of so many bytes says."""
    match text, memory:
        case ([], _):
            return True
        case ([_, *_], []):
            return False
        case ([x, *rest], [y, *more]):
            return x == y and begins(rest, more)


def in_two_parts(a: list[Nat], b: list[Nat], x: list[Nat], y: list[Nat], alike: Eq[length(a), length(x)]) -> Eq[
    begins(append(a, b), append(x, y)), begins(a, x) and begins(b, y)
]:
    """Eight bytes and then the others are all the bytes: one round of the loop."""
    match a, x:
        case ([], []):
            return Refl()
        case ([], [_, *_]):
            return absurd(linear(alike))
        case ([_, *_], []):
            return absurd(linear(alike))
        case ([p, *rest], [q, *more]):
            if p == q:
                return in_two_parts(rest, b, more, y, linear(alike))
            return Refl()


def ended(text: list[Nat]) -> list[Nat]:
    return append(text, [0])


def no_zero(text: list[Nat]) -> Bool:
    match text:
        case []:
            return True
        case [x, *rest]:
            return (not (x == 0)) and no_zero(rest)


def stops(zero: Bool, rest: Bool, e: Eq[zero, True]) -> Eq[(not zero) and rest, False]:
    match e:
        case Refl():
            return Refl()


def zero_first(x: Nat, rest: Bool, fine: Eq[(not (x == 0)) and rest, True]) -> Eq[x == 0, False]:
    match look(x == 0):
        case Inl(e):
            return not_both((not (x == 0)) and rest, fine, stops(x == 0, rest, e))
        case Inr(e):
            return e


def tail_fine(x: Nat, rest: Bool, fine: Eq[(not (x == 0)) and rest, True]) -> Eq[rest, True]:
    return band_right(not (x == 0), rest, fine)


def first_differs(alike: Bool, rest: Bool, e: Eq[alike, False]) -> Eq[alike and rest, False]:
    match e:
        case Refl():
            return Refl()


def flipped(y: Nat, e: Eq[y == 0, False]) -> Eq[0 == y, False]:
    match look(0 == y):
        case Inl(yes):
            return not_both(y == 0, nat_eq_of_eq(y, 0, sym(nat_eq_true(0, y, yes))), e)
        case Inr(no):
            return no


def finds_the_name(record: list[Nat], name: list[Nat], beyond: list[Nat], a: Eq[no_zero(record), True], b: Eq[no_zero(name), True]) -> Eq[
    begins(ended(record), append(ended(name), beyond)), same(record, name)
]:
    """The bytes of the record's name and its terminator are at ``name`` exactly
    when the two names are the same, whatever stands behind the terminator."""
    match record, name:
        case ([], []):
            return Refl()
        case ([], [y, *more]):
            return first_differs(0 == y, True, flipped(y, zero_first(y, no_zero(more), b)))
        case ([x, *rest], []):
            return first_differs(x == 0, begins(ended(rest), beyond), zero_first(x, no_zero(rest), a))
        case ([x, *rest], [y, *more]):
            if x == y:
                return finds_the_name(rest, more, beyond, tail_fine(x, no_zero(rest), a), tail_fine(y, no_zero(more), b))
            return Refl()
