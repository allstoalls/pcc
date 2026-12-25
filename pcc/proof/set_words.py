"""Every key that a set operation keeps has one owner, which ends in one place.

``kept`` lists the words that ``_set_keep_run`` writes while it walks a table;
``takes`` says of each key whether the operation wants it. ``listed_words``
lists those that ``_set_keep_array`` writes for a list or tuple. They are the
words 0, 1, 2 and so on, each once, also when a walk goes on in another
transaction. Each of these writes makes one owner.

``put`` lists the words whose owner ``_set_put_run`` moves into a table;
``news`` says of each word whether its key was new there. It clears exactly
these. ``dropped`` lists the words whose owner ``_set_drop_words`` releases,
those that were not cleared. ``every_owner_ends_once`` says that every word
is in one of the two lists, once: no owner is lost, and none is released that
a table has.

The terms come from the source of the functions, where a digest pins what
else they do. That ``_set_plain_find`` gives a free place for a new key, that
a table is changed only under the lock of its set, and that py_decref does
nothing for a cleared word are premises.
"""
from __future__ import annotations

from pcc.proof.arithmetic import cong_suc, le_antisym, le_false_lt, nat_eq_of_eq, nat_eq_true
from pcc.proof.prelude import Eq, Refl, cong, decided, sym, trans
from pcc.proof.runtime import Bool, Nat, impossible, linear, rewrite, suc
from pcc.proof.set_words_source import cleared, drop_from, dropped, kept, kept_next, listed_items, listed_words, put


def upto(index: Nat, words: Nat) -> list[Nat]:
    match words:
        case 0:
            return []
        case _:
            return [index, *upto(index + 1, words - 1)]


def wanted(takes: list[Bool]) -> Nat:
    match takes:
        case []:
            return 0
        case [first, *rest]:
            if first:
                return suc(wanted(rest))
            return wanted(rest)


def joined(first: list[Bool], second: list[Bool]) -> list[Bool]:
    match first:
        case []:
            return second
        case [head, *rest]:
            return [head, *joined(rest, second)]


def both(first: list[Nat], second: list[Nat]) -> list[Nat]:
    match first:
        case []:
            return second
        case [head, *rest]:
            return [head, *both(rest, second)]


def length(news: list[Bool]) -> Nat:
    match news:
        case []:
            return 0
        case [_, *rest]:
            return suc(length(rest))


def times(word: Nat, words: list[Nat]) -> Nat:
    match words:
        case []:
            return 0
        case [first, *rest]:
            if word == first:
                return suc(times(word, rest))
            return times(word, rest)


def kept_words_follow(takes: list[Bool], index: Nat) -> Eq[kept(takes, index), upto(index, wanted(takes))]:
    match takes:
        case []:
            return Refl()
        case [first, *rest]:
            return decided(first,
                lambda yes: rewrite(yes, cong(lambda words: [index, *words], kept_words_follow(rest, index + 1))),
                lambda no: rewrite(no, kept_words_follow(rest, index)))


def a_walk_goes_on(first: list[Bool], second: list[Bool], index: Nat) -> Eq[
    kept(joined(first, second), index), both(kept(first, index), kept(second, kept_next(first, index)))]:
    """Two transactions keep what one over both parts of the table does."""
    match first:
        case []:
            return Refl()
        case [head, *rest]:
            return decided(head,
                lambda yes: rewrite(yes, cong(lambda words: [index, *words], a_walk_goes_on(rest, second, index + 1))),
                lambda no: rewrite(no, a_walk_goes_on(rest, second, index)))


def listed_items_walk(index: Nat, words: Nat) -> Eq[listed_items(index, words), upto(index, words)]:
    match words:
        case 0:
            return Refl()
        case _:
            return cong(lambda rest: [index, *rest], listed_items_walk(index + 1, words - 1))


def listed_words_walk(index: Nat, words: Nat) -> Eq[listed_words(index, words), upto(index, words)]:
    match words:
        case 0:
            return Refl()
        case _:
            return cong(lambda rest: [index, *rest], listed_words_walk(index + 1, words - 1))


def each_item_has_its_word(words: Nat) -> Eq[listed_items(0, words), listed_words(0, words)]:
    return trans(listed_items_walk(0, words), rewrite(listed_words_walk(0, words), Refl()))


def a_moved_owner_leaves_its_word(news: list[Bool], index: Nat) -> Eq[put(news, index), cleared(news, index)]:
    match news:
        case []:
            return Refl()
        case [first, *rest]:
            return decided(first,
                lambda yes: rewrite(yes, cong(lambda words: [index, *words], a_moved_owner_leaves_its_word(rest, index + 1))),
                lambda no: rewrite(no, a_moved_owner_leaves_its_word(rest, index + 1)))


def ends(word: Nat, news: list[Bool], index: Nat) -> Eq[
    times(word, put(news, index)) + times(word, dropped(news, index)), times(word, upto(index, length(news)))]:
    match news:
        case []:
            return Refl()
        case [first, *rest]:
            return decided(first,
                lambda yes: decided(word == index,
                    lambda same: rewrite(yes, rewrite(same, linear(ends(word, rest, index + 1)))),
                    lambda other: rewrite(yes, rewrite(other, ends(word, rest, index + 1)))),
                lambda no: decided(word == index,
                    lambda same: rewrite(no, rewrite(same, linear(ends(word, rest, index + 1)))),
                    lambda other: rewrite(no, rewrite(other, ends(word, rest, index + 1)))))


def each_owner_has_one_end(word: Nat, news: list[Bool]) -> Eq[
    times(word, put(news, 0)) + times(word, dropped(news, drop_from())), times(word, upto(0, length(news)))]:
    return ends(word, news, 0)


def never(anything: Bool, wrong: Eq[1 <= 0, True]) -> Eq[anything, False]:
    return impossible(wrong)


def low_differs(low: Nat, high: Nat, below: Eq[low < high, True]) -> Eq[low == high, False]:
    return decided(low == high,
        lambda same: never(low == high, linear(nat_eq_true(low, high, same), below)), lambda no: no)


def later(word: Nat, index: Nat, words: Nat, before: Eq[word < index, True]) -> Eq[times(word, upto(index, words)), 0]:
    match words:
        case 0:
            return Refl()
        case _:
            return rewrite(low_differs(word, index, before), later(word, index + 1, words - 1, linear(before)))


def same(low: Nat, high: Nat, most: Eq[low <= high, True], under: Eq[low + 1 <= high, False]) -> Eq[high == low, True]:
    return nat_eq_of_eq(high, low, le_antisym(high, low, linear(le_false_lt(low + 1, high, under)), most))


def absent(low: Nat, high: Nat, wrong: Eq[True, False]) -> Eq[low + 1 <= high, True]:
    return impossible(wrong)


def above(low: Nat, high: Nat, most: Eq[low <= high, True], other: Eq[high == low, False]) -> Eq[low + 1 <= high, True]:
    return decided(low + 1 <= high, lambda yes: yes,
        lambda no: absent(low, high, trans(sym(same(low, high, most, no)), other)))


def nothing(any_number: Nat, wrong: Eq[1 <= 0, True]) -> Eq[any_number, 1]:
    return impossible(wrong)


def once(word: Nat, index: Nat, words: Nat, low: Eq[index <= word, True], high: Eq[word < index + words, True]) -> Eq[
    times(word, upto(index, words)), 1]:
    match words:
        case 0:
            return nothing(times(word, upto(index, 0)), linear(low, high))
        case _:
            return decided(word == index,
                lambda same: rewrite(same, cong_suc(later(word, index + 1, words - 1,
                                                          linear(nat_eq_true(word, index, same))))),
                lambda other: rewrite(other, once(word, index + 1, words - 1, above(index, word, low, other), linear(high))))


def every_owner_ends_once(word: Nat, news: list[Bool], within: Eq[word < length(news), True]) -> Eq[
    times(word, put(news, 0)) + times(word, dropped(news, drop_from())), 1]:
    return trans(each_owner_has_one_end(word, news), once(word, 0, length(news), linear(), linear(within)))
