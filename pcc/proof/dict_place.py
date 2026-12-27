"""A dict's value read from a noted entry is the one that a lookup finds.

A read of a module's name notes the entry that has the key and looks there
first (``py_module_attr_get_site_indexed``). The table can be rebuilt between two
reads, so the note proves nothing by itself: the entry has to have the very
object that is looked for. ``noted_as_found``: if it does, its value is what a
search by the text of the key finds, in every dict whose keys have different
texts. When it does not, ``pcc_dict_value_at_place`` gives nothing, and the
read goes on with that search.

``dict_place_source.py`` has the runtime's code. That the process has one
thread while it reads is ``sole_thread.py``.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_of_eq, nat_eq_true
from pcc.proof.collector_refinement import look
from pcc.proof.dict_place_source import Entry, at_place
from pcc.proof.orders import not_both
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, Unit, cong, subst, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, Type


def looked_up(entries: list[Entry], text: Fn[Nat, Nat], wanted: Nat) -> Nat:
    """What a lookup finds: the value of the entry whose key has this text."""
    match entries:
        case []:
            return 0
        case [entry, *rest]:
            return entry.value if text(entry.key) == wanted else looked_up(rest, text, wanted)


def Absent(entries: list[Entry], text: Fn[Nat, Nat], one: Nat) -> Type:
    match entries:
        case []:
            return Unit
        case [entry, *rest]:
            return And[Eq[text(entry.key) == one, False], Absent(rest, text, one)]


def Different(entries: list[Entry], text: Fn[Nat, Nat]) -> Type:
    """No two keys of a dict have the same text."""
    match entries:
        case []:
            return Unit
        case [entry, *rest]:
            return And[Absent(rest, text, text(entry.key)), Different(rest, text)]


def told[A: Type](b: Bool, x: A, y: A, yes: Eq[b, True]) -> Eq[x if b else y, x]:
    match yes:
        case Refl():
            return Refl()


def otherwise[A: Type](b: Bool, x: A, y: A, no: Eq[b, False]) -> Eq[x if b else y, y]:
    match no:
        case Refl():
            return Refl()


def the_key(entry: Entry, key: Nat, got: Eq[(entry.value if entry.key == key else 0) == 0, False]) -> Eq[entry.key == key, True]:
    match look(entry.key == key):
        case Inl(e):
            return e
        case Inr(e):
            return not_both(0 == 0, Refl(), subst(lambda v: Eq[v == 0, False], otherwise(entry.key == key, entry.value, 0, e), got))


def other_text(entries: list[Entry], text: Fn[Nat, Nat], one: Nat, key: Nat, place: Nat, none: Absent(entries, text, one), got: Eq[
    at_place(entries, key, place) == 0, False
]) -> Eq[text(key) == one, False]:
    """A key at some place differs from a text that is at none."""
    match entries:
        case []:
            return not_both(0 == 0, Refl(), got)
        case [entry, *rest]:
            match none:
                case Both(here, there):
                    match place:
                        case 0:
                            return subst(lambda k: Eq[text(k) == one, False], nat_eq_true(entry.key, key, the_key(entry, key, got)), here)
                        case _:
                            return other_text(rest, text, one, key, place - 1, there, got)


def turned(a: Nat, b: Nat, no: Eq[a == b, False]) -> Eq[b == a, False]:
    match look(b == a):
        case Inl(e):
            return not_both(a == b, nat_eq_of_eq(a, b, sym(nat_eq_true(b, a, e))), no)
        case Inr(e):
            return e


def noted_as_found(entries: list[Entry], text: Fn[Nat, Nat], key: Nat, place: Nat, good: Different(entries, text), got: Eq[
    at_place(entries, key, place) == 0, False
]) -> Eq[at_place(entries, key, place), looked_up(entries, text, text(key))]:
    match entries:
        case []:
            return Refl()
        case [entry, *rest]:
            match good:
                case Both(alone, others):
                    match place:
                        case 0:
                            return trans(
                                told(entry.key == key, entry.value, 0, the_key(entry, key, got)),
                                sym(told(
                                    text(entry.key) == text(key), entry.value, looked_up(rest, text, text(key)),
                                    nat_eq_of_eq(text(entry.key), text(key), cong(text, nat_eq_true(entry.key, key, the_key(entry, key, got)))),
                                )),
                            )
                        case _:
                            return trans(
                                noted_as_found(rest, text, key, place - 1, others, got),
                                sym(otherwise(
                                    text(entry.key) == text(key), entry.value, looked_up(rest, text, text(key)),
                                    turned(text(key), text(entry.key), other_text(rest, text, text(entry.key), key, place - 1, alone, got)),
                                )),
                            )
