"""Every owner that a whole-dict copy or merge makes or displaces ends once.

``kept`` lists the words that ``_dict_keep_run`` writes while it walks the
entries of a source; ``takes`` says of each entry whether it has a key. They
are the words 0, 1, 2 and so on, each once, and each write makes one owner of
the key and one of the value. ``kept_keys`` says the same of the keys alone,
and ``valued_from`` and ``valued_to`` that each of those goes to the entry of
its own number, with one owner of the value.

``table_keys`` and ``table_values`` list the words whose owners
``_dict_put_run`` moves into the tables of a dict, ``replaced`` those that get
the owner of a value the tables had. A ``Fate`` says which of its branches a
word went through. ``released_keys`` and ``released_values`` list the words
whose owners ``_dict_drop_run`` releases, those that are still there.

``each_key_ends_once``: the owner of a kept key is in one of the two lists,
once. ``each_value_ends_once``: a kept value and a replaced value are, each
once. So no owner is lost, and none is released that a dict has.
``runs_go_on``: releasing after each run is what one release of all does.

``resume_after_prefix`` uses the occupancy at the handoff, before a callback
can change the source. It does not assume that the table stays the same
across a callback. The runtime must acquire each later pair anew.

The terms come from the source of the functions, where a digest pins what
else they do. That ``_dict_probe_fast0`` gives a free place for a new key and
the entry of a held one, that tables are changed only under the lock of their
dict, and that py_decref does nothing for a cleared word are premises.
"""
from __future__ import annotations

from pcc.proof.dict_words_source import (
    Fate, Held, Left, New, kept, kept_keys, released_keys, released_values, remaining, replaced,
    table_keys, table_values, valued_from, valued_to,
)
from pcc.proof.lists import dropped
from pcc.proof.prelude import Eq, Refl, cong, decided, trans
from pcc.proof.runtime import Bool, Nat, linear, rewrite, suc
from pcc.proof.set_words import both, once, times, upto, wanted


def size(fates: list[Fate]) -> Nat:
    match fates:
        case []:
            return 0
        case [_, *rest]:
            return suc(size(rest))


def live_rows(takes: list[Bool], index: Nat) -> list[Nat]:
    """Positions of occupied entries, including every hole in the numbering."""
    match takes:
        case []:
            return []
        case [first, *rest]:
            if first:
                return [index, *live_rows(rest, index + 1)]
            return live_rows(rest, index + 1)


def resume_after_prefix(takes: list[Bool], index: Nat, skip: Nat) -> Eq[
    remaining(takes, index, skip), dropped(live_rows(takes, index), skip)]:
    """Resume after exactly the committed live entries, even across holes."""
    match takes:
        case []:
            match skip:
                case 0:
                    return Refl()
                case _:
                    return Refl()
        case [first, *rest]:
            match skip:
                case 0:
                    return decided(first,
                        lambda yes: rewrite(yes, cong(lambda xs: [index, *xs], resume_after_prefix(rest, index + 1, 0))),
                        lambda no: rewrite(no, resume_after_prefix(rest, index + 1, 0)))
                case _:
                    return decided(first,
                        lambda yes: rewrite(yes, resume_after_prefix(rest, index + 1, skip - 1)),
                        lambda no: rewrite(no, resume_after_prefix(rest, index + 1, skip)))


def kept_words_follow(takes: list[Bool], index: Nat) -> Eq[kept(takes, index), upto(index, wanted(takes))]:
    match takes:
        case []:
            return Refl()
        case [first, *rest]:
            return decided(first,
                lambda yes: rewrite(yes, cong(lambda words: [index, *words], kept_words_follow(rest, index + 1))),
                lambda no: rewrite(no, kept_words_follow(rest, index)))


def kept_keys_follow(takes: list[Bool], index: Nat) -> Eq[kept_keys(takes, index), upto(index, wanted(takes))]:
    match takes:
        case []:
            return Refl()
        case [first, *rest]:
            return decided(first,
                lambda yes: rewrite(yes, cong(lambda words: [index, *words], kept_keys_follow(rest, index + 1))),
                lambda no: rewrite(no, kept_keys_follow(rest, index)))


def each_key_is_read(index: Nat, words: Nat) -> Eq[valued_from(index, words), upto(index, words)]:
    match words:
        case 0:
            return Refl()
        case _:
            return cong(lambda rest: [index, *rest], each_key_is_read(index + 1, words - 1))


def each_entry_is_filled(index: Nat, words: Nat) -> Eq[valued_to(index, words), upto(index, words)]:
    match words:
        case 0:
            return Refl()
        case _:
            return cong(lambda rest: [index, *rest], each_entry_is_filled(index + 1, words - 1))


def a_key_goes_to_its_entry(words: Nat) -> Eq[valued_from(0, words), valued_to(0, words)]:
    return trans(each_key_is_read(0, words), rewrite(each_entry_is_filled(0, words), Refl()))


def keys_end(word: Nat, fates: list[Fate], index: Nat) -> Eq[
    times(word, table_keys(fates, index)) + times(word, released_keys(fates, index)), times(word, upto(index, size(fates)))]:
    match fates:
        case []:
            return Refl()
        case [first, *rest]:
            match first:
                case New():
                    return decided(word == index,
                        lambda same: rewrite(same, linear(keys_end(word, rest, index + 1))),
                        lambda other: rewrite(other, keys_end(word, rest, index + 1)))
                case Held():
                    return decided(word == index,
                        lambda same: rewrite(same, linear(keys_end(word, rest, index + 1))),
                        lambda other: rewrite(other, keys_end(word, rest, index + 1)))
                case Left():
                    return decided(word == index,
                        lambda same: rewrite(same, linear(keys_end(word, rest, index + 1))),
                        lambda other: rewrite(other, keys_end(word, rest, index + 1)))


def values_end(word: Nat, fates: list[Fate], index: Nat) -> Eq[
    times(word, table_values(fates, index)) + times(word, released_values(fates, index)),
    times(word, upto(index, size(fates))) + times(word, replaced(fates, index))]:
    match fates:
        case []:
            return Refl()
        case [first, *rest]:
            match first:
                case New():
                    return decided(word == index,
                        lambda same: rewrite(same, linear(values_end(word, rest, index + 1))),
                        lambda other: rewrite(other, values_end(word, rest, index + 1)))
                case Held():
                    return decided(word == index,
                        lambda same: rewrite(same, linear(values_end(word, rest, index + 1))),
                        lambda other: rewrite(other, values_end(word, rest, index + 1)))
                case Left():
                    return decided(word == index,
                        lambda same: rewrite(same, linear(values_end(word, rest, index + 1))),
                        lambda other: rewrite(other, values_end(word, rest, index + 1)))


def each_key_ends_once(word: Nat, fates: list[Fate], within: Eq[word < size(fates), True]) -> Eq[
    times(word, table_keys(fates, 0)) + times(word, released_keys(fates, 0)), 1]:
    return trans(keys_end(word, fates, 0), once(word, 0, size(fates), linear(), linear(within)))


def each_value_ends_once(word: Nat, fates: list[Fate], within: Eq[word < size(fates), True]) -> Eq[
    times(word, table_values(fates, 0)) + times(word, released_values(fates, 0)), 1 + times(word, replaced(fates, 0))]:
    return linear(values_end(word, fates, 0), once(word, 0, size(fates), linear(), linear(within)))


def then(first: list[Fate], second: list[Fate]) -> list[Fate]:
    match first:
        case []:
            return second
        case [head, *rest]:
            return [head, *then(rest, second)]


def after(fates: list[Fate], index: Nat) -> Nat:
    """The word that the next run begins with."""
    match fates:
        case []:
            return index
        case [_, *rest]:
            return after(rest, index + 1)


def runs_go_on(first: list[Fate], second: list[Fate], index: Nat) -> Eq[
    released_keys(then(first, second), index), both(released_keys(first, index), released_keys(second, after(first, index)))]:
    match first:
        case []:
            return Refl()
        case [head, *rest]:
            match head:
                case New():
                    return runs_go_on(rest, second, index + 1)
                case Held():
                    return cong(lambda words: [index, *words], runs_go_on(rest, second, index + 1))
                case Left():
                    return cong(lambda words: [index, *words], runs_go_on(rest, second, index + 1))


def values_go_on(first: list[Fate], second: list[Fate], index: Nat) -> Eq[
    released_values(then(first, second), index), both(released_values(first, index), released_values(second, after(first, index)))]:
    match first:
        case []:
            return Refl()
        case [head, *rest]:
            match head:
                case New():
                    return values_go_on(rest, second, index + 1)
                case Held():
                    return cong(lambda words: [index, *words], values_go_on(rest, second, index + 1))
                case Left():
                    return cong(lambda words: [index, *words], values_go_on(rest, second, index + 1))
