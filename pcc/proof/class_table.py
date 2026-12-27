"""What a lookup finds in the method table of a class is an attribute that the class keeps.

A class keeps its attributes in its namespace. Its method table has some of
them once more, and takes no reference for it, and the record that a thread
keeps of a lookup takes none either. A thread that writes the class releases
what it displaced, so neither may give that attribute to a thread that then
takes a reference.

``table_follows``: after any writes and lookups of any threads, an entry of
the table is what the namespace has. ``a_record_that_holds``: a record whose
epoch is still the class's epoch names what the namespace has now, so what
``_attr_res_hold`` counts is alive. Both hold at the end of each transaction
under the graph lock, and ``class_table_source.py`` says that the runtime
writes the table, and advances the epoch, in the transaction that writes the
namespace, or enters an attribute only while the namespace has it.

Attributes are numbers here, and 0 is no attribute.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.class_table_source import (
    checked_and_counted_together, enters_under_the_lock, epoch_before_the_lookup, keeps_an_entry, nobody_else_enters, written_together,
)
from pcc.proof.orders import not_both
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Data, Nat


class Class(Data):
    """One name of a class: the namespace has ``space``, and the table has
    ``table`` if it has an entry. ``begun``: the epoch is still the one that
    the reader read. ``seen`` is the attribute of its record, and ``fresh``
    says that the record's epoch is the class's epoch."""


@dataclass(frozen=True)
class Name(Class):
    space: Nat
    entry: Bool
    table: Nat
    begun: Bool
    seen: Nat
    fresh: Bool


class Move(Data):
    pass


@dataclass(frozen=True)
class Write(Move):
    """A thread binds the name to ``value``, or deletes it: ``_class_attr_exchange``."""

    value: Nat
    function: Bool


@dataclass(frozen=True)
class Enter(Move):
    """The thread that bound ``value`` gives the table an entry: ``_class_method_alias_sync``."""

    value: Nat
    function: Bool


@dataclass(frozen=True)
class Begin(Move):
    """The reader reads the epoch."""


@dataclass(frozen=True)
class Look(Move):
    """It makes its record from the table, if that has an entry, or from the namespace."""

    from_table: Bool


def entered(s: Class, value: Nat, there: Bool) -> Class:
    match s:
        case Name(space, entry, table, begun, seen, fresh):
            return Name(space, True, value, False, seen, False) if there else Name(space, entry, table, begun, seen, fresh)


def after(s: Class, m: Move) -> Class:
    match s:
        case Name(space, entry, table, begun, seen, fresh):
            match m:
                case Write(value, function):
                    return Name(value, keeps_an_entry(entry, function), value, False, seen, False)
                case Enter(value, function):
                    return entered(Name(space, entry, table, begun, seen, fresh), value, value == space and function)
                case Begin():
                    return Name(space, entry, table, True, seen, fresh)
                case Look(from_table):
                    return Name(space, entry, table, begun, table if entry and from_table else space, begun)


def run(s: Class, moves: list[Move]) -> Class:
    match moves:
        case []:
            return s
        case [m, *rest]:
            return run(after(s, m), rest)


def follows(s: Class) -> Bool:
    return s.table == s.space if s.entry else True


def holds(s: Class) -> Bool:
    return s.seen == s.space if s.fresh else True


def new_class(space: Nat) -> Class:
    """A class before its first write and lookup, with an attribute from its body."""
    return Name(space, True, space, False, 0, False)


def written(entry: Bool, function: Bool, value: Nat) -> Eq[value == value if keeps_an_entry(entry, function) else True, True]:
    match keeps_an_entry(entry, function):
        case True:
            return nat_eq_refl(value)
        case False:
            return Refl()


def there_first(there: Bool, function: Bool, both: Eq[there and function, True]) -> Eq[there, True]:
    match there:
        case True:
            return Refl()
        case False:
            return not_both(False, both, Refl())


def entered_what_is_there(s: Class, value: Nat, there: Bool, same: Eq[value == s.space if there else True, True], yes: And[
    Eq[follows(s), True], Eq[holds(s), True]
]) -> And[Eq[follows(entered(s, value, there)), True], Eq[holds(entered(s, value, there)), True]]:
    match s:
        case Name(_, _, _, _, _, _):
            match there:
                case True:
                    return Both(same, Refl())
                case False:
                    return yes


def is_there(value: Nat, space: Nat, function: Bool) -> Eq[value == space if value == space and function else True, True]:
    match value == space, function:
        case (True, True):
            return Refl()
        case (True, False):
            return Refl()
        case (False, _):
            return Refl()


def looked(space: Nat, entry: Bool, table: Nat, from_table: Bool, begun: Bool, yes: Eq[table == space if entry else True, True]) -> Eq[
    (table if entry and from_table else space) == space if begun else True, True
]:
    match begun, entry, from_table:
        case (False, _, _):
            return Refl()
        case (True, True, True):
            return yes
        case (True, True, False):
            return nat_eq_refl(space)
        case (True, False, _):
            return nat_eq_refl(space)


def one_move(s: Class, m: Move, yes: And[Eq[follows(s), True], Eq[holds(s), True]]) -> And[Eq[follows(after(s, m)), True], Eq[holds(after(s, m)), True]]:
    match s:
        case Name(space, entry, table, begun, seen, fresh):
            match m:
                case Write(value, function):
                    return Both(written(entry, function, value), Refl())
                case Enter(value, function):
                    return entered_what_is_there(
                        Name(space, entry, table, begun, seen, fresh), value, value == space and function, is_there(value, space, function), yes)
                case Begin():
                    return yes
                case Look(from_table):
                    match yes:
                        case Both(same, _):
                            return Both(same, looked(space, entry, table, from_table, begun, same))


def always(s: Class, moves: list[Move], yes: And[Eq[follows(s), True], Eq[holds(s), True]]) -> And[
    Eq[follows(run(s, moves)), True], Eq[holds(run(s, moves)), True]
]:
    match moves:
        case []:
            return yes
        case [m, *rest]:
            return always(after(s, m), rest, one_move(s, m, yes))


def table_follows(space: Nat, moves: list[Move]) -> Eq[follows(run(new_class(space), moves)), True]:
    """An entry of the table is what the namespace has."""
    match always(new_class(space), moves, Both(nat_eq_refl(space), Refl())):
        case Both(same, _):
            return same


def a_record_that_holds(space: Nat, moves: list[Move]) -> Eq[holds(run(new_class(space), moves)), True]:
    """A record whose epoch is the class's epoch names what the namespace has."""
    match always(new_class(space), moves, Both(nat_eq_refl(space), Refl())):
        case Both(_, now):
            return now


def as_written() -> And[And[Eq[written_together(), True], Eq[enters_under_the_lock(), True]], And[
    And[Eq[epoch_before_the_lookup(), True], Eq[checked_and_counted_together(), True]], Eq[nobody_else_enters(), True]
]]:
    """The runtime makes these moves and no other."""
    return Both(Both(Refl(), Refl()), Both(Both(Refl(), Refl()), Refl()))
