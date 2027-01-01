"""A vector call releases each keyword value it owns once, and nothing else.

A frame word of ``_vector_call_bound`` either borrows its value (a positional
argument, a default, a keyword whose value stands in a slot of the caller) or
owns it (the value of a keyword from a mapping, the new tuple of ``*args``, the
new dictionary of ``**kwargs``). Only a mask tells which. ``named`` says which
formals get a value of the second kind. ``bound`` lists
the words that ``_vector_bind_rest`` sets in the mask as it fills the formals
from ``given`` on, whatever the keywords and defaults are. ``refused`` lists
the words released when the call goes to the binder, ``finished`` those
released after the function has returned.

Both lists equal ``bound``: the same words, in order, each once. So the counts
of the values are what they were, and a borrowed word is never released.
A formal whose default is a dataclass factory first borrows it as a plain one.
When the call is complete, ``made`` adds the words that own what the factories
made to the mask, and then the released words are those of ``bound`` for the
formals that get either kind of owned value. When a factory raises, ``factory``
says which ones were called before it.
A call without keywords whose other formals have plain defaults goes by
``written`` instead, which lists the words that ``_vector_plain_defaults``
writes: all formals from ``given`` on, the last one first. Its mask is empty, as ``bound`` would
have it for such a call, and so nothing is released.
The terms come from the source of these functions. That a set bit is an
element of the list, that the frame stays registered meanwhile, and that the
lookup and the two makers return an owned reference are premises.
"""
from __future__ import annotations

from pcc.proof.arithmetic import monus_back, nat_eq_refl, nat_eq_true, zero_add
from pcc.proof.keyword_words_source import (
    bound, finished, finished_from, finished_words, holds, made, made_from, refused, refused_from, written,
)
from pcc.proof.prelude import Eq, Refl, band, bor, cong, decided, monus, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, Pi, Type, impossible, linear, rewrite


def never(anything: Bool, wrong: Eq[1 <= 0, True]) -> Eq[anything, False]:
    return impossible(wrong)


def below_differs(low: Nat, high: Nat, below: Eq[low < high, True]) -> Eq[low == high, False]:
    return decided(low == high,
        lambda same: never(low == high, linear(nat_eq_true(low, high, same), below)), lambda no: no)


def above_differs(low: Nat, high: Nat, below: Eq[low < high, True]) -> Eq[high == low, False]:
    return decided(high == low,
        lambda same: never(high == low, linear(nat_eq_true(high, low, same), below)), lambda no: no)


def absent(
    named: Fn[Nat, Bool], plain: Fn[Nat, Bool], low: Nat, index: Nat, words: Nat, below: Eq[low < index, True],
) -> Eq[holds(bound(named, plain, index, words), low), False]:
    """The mask says nothing about the words before the first one filled."""
    match words:
        case 0:
            return Refl()
        case _:
            return decided(named(index),
                lambda yes: rewrite(yes, rewrite(below_differs(low, index, below),
                    absent(named, plain, low, index + 1, words - 1, linear(below)))),
                lambda no: rewrite(no, decided(plain(index),
                    lambda yes: rewrite(yes, absent(named, plain, low, index + 1, words - 1, linear(below))),
                    lambda neither: rewrite(neither, Refl()))))


def nothing_owned(index: Nat, words: Nat) -> Eq[refused([], index, words), []]:
    match words:
        case 0:
            return Refl()
        case _:
            return nothing_owned(index + 1, words - 1)


def passed(
    first: Nat, rest: list[Nat], index: Nat, words: Nat, below: Eq[first < index, True],
) -> Eq[refused([first, *rest], index, words), refused(rest, index, words)]:
    """A walk that is past an owned word does not come back to it."""
    match words:
        case 0:
            return Refl()
        case _:
            return rewrite(above_differs(first, index, below), decided(holds(rest, index),
                lambda yes: rewrite(yes, cong(lambda tail: [index, *tail],
                    passed(first, rest, index + 1, words - 1, linear(below)))),
                lambda no: rewrite(no, passed(first, rest, index + 1, words - 1, linear(below)))))


def walked(
    named: Fn[Nat, Bool], plain: Fn[Nat, Bool], index: Nat, words: Nat, more: Nat,
) -> Eq[refused(bound(named, plain, index, words), index, more + words), bound(named, plain, index, words)]:
    """A walk from the first word filled, and as far or farther, releases what is owned."""
    match words:
        case 0:
            return nothing_owned(index, more)
        case _:
            return decided(named(index),
                lambda yes: rewrite(yes, rewrite(nat_eq_refl(index), cong(lambda tail: [index, *tail], trans(
                    passed(index, bound(named, plain, index + 1, words - 1), index + 1, more + (words - 1), linear()),
                    walked(named, plain, index + 1, words - 1, more))))),
                lambda no: rewrite(no, decided(plain(index),
                    lambda yes: rewrite(yes, rewrite(absent(named, plain, index, index + 1, words - 1, linear()),
                        walked(named, plain, index + 1, words - 1, more))),
                    lambda neither: rewrite(neither, nothing_owned(index + 1, more + (words - 1))))))


def walked_from(
    named: Fn[Nat, Bool], plain: Fn[Nat, Bool], index: Nat, start: Nat, before: Nat, words: Nat, more: Nat,
    reaches: Eq[index + before, start],
) -> Eq[refused(bound(named, plain, start, words), index, (more + words) + before), bound(named, plain, start, words)]:
    """The words before the first one filled are borrowed: the walk skips them."""
    match before:
        case 0:
            return rewrite(reaches, walked(named, plain, start, words, more))
        case _:
            return rewrite(absent(named, plain, index, start, words, linear(reaches)),
                walked_from(named, plain, index + 1, start, before - 1, words, more, linear(reaches)))


def same_walk(owned: list[Nat], index: Nat, words: Nat) -> Eq[finished(owned, index, words), refused(owned, index, words)]:
    match words:
        case 0:
            return Refl()
        case _:
            return decided(holds(owned, index),
                lambda yes: rewrite(yes, cong(lambda tail: [index, *tail], same_walk(owned, index + 1, words - 1))),
                lambda no: rewrite(no, same_walk(owned, index + 1, words - 1)))


def refused_call_releases_what_it_owns(
    named: Fn[Nat, Bool], plain: Fn[Nat, Bool], given: Nat, words: Nat,
) -> Eq[refused(bound(named, plain, given, words), refused_from(given), words), bound(named, plain, given, words)]:
    """``words`` is the number of formals after the ``given`` positional ones."""
    owned = bound(named, plain, given, words)
    return trans(cong(lambda n: refused(owned, given, n), sym(zero_add(words))), walked(named, plain, given, words, 0))


def finished_call_releases_what_it_owns(
    named: Fn[Nat, Bool], plain: Fn[Nat, Bool], given: Nat, words: Nat, fits: Eq[given + words <= 8, True],
) -> Eq[
    finished(bound(named, plain, given, words), finished_from(given), finished_words()), bound(named, plain, given, words)
]:
    """The call has at most eight formals, which its caller checks."""
    owned = bound(named, plain, given, words)
    more = monus(8, given + words)
    whole: Eq[(more + words) + given, 8] = linear(monus_back(8, given + words, fits))
    return trans(same_walk(owned, 0, 8), trans(
        cong(lambda n: refused(owned, 0, n), sym(whole)),
        walked_from(named, plain, 0, given, given, words, more, linear())))


def formals(index: Nat, words: Nat) -> list[Nat]:
    match words:
        case 0:
            return []
        case _:
            return [index, *formals(index + 1, words - 1)]


def then(words: list[Nat], last: Nat) -> list[Nat]:
    match words:
        case []:
            return [last]
        case [first, *rest]:
            return [first, *then(rest, last)]


def backwards(words: list[Nat]) -> list[Nat]:
    match words:
        case []:
            return []
        case [first, *rest]:
            return then(backwards(rest), first)


def last_formal(index: Nat, words: Nat) -> Eq[then(formals(index, words), index + words), formals(index, words + 1)]:
    match words:
        case 0:
            only: Eq[index + 0, index] = linear()
            return rewrite(only, Refl())
        case _:
            last: Eq[index + words, (index + 1) + (words - 1)] = linear()
            return rewrite(last, cong(lambda tail: [index, *tail], last_formal(index + 1, words - 1)))


def plain_call_fills_every_formal(given: Nat, words: Nat) -> Eq[backwards(written(given, words)), formals(given, words)]:
    """No formal after the positional ones is left without its default, and each gets it once."""
    match words:
        case 0:
            return Refl()
        case _:
            return trans(cong(lambda rest: then(rest, given + (words - 1)), plain_call_fills_every_formal(given, words - 1)), last_formal(given, words - 1))


def plain_call_owns_nothing(index: Nat, words: Nat) -> Eq[bound(lambda k: False, lambda k: True, index, words), []]:
    """The mask 0 of a plain call is the one that _vector_bind_rest makes."""
    match words:
        case 0:
            return Refl()
        case _:
            return plain_call_owns_nothing(index + 1, words - 1)


def plain_call_releases_nothing(given: Nat) -> Eq[finished([], finished_from(given), finished_words()), []]:
    return trans(same_walk([], 0, 8), nothing_owned(0, 8))


def positional_words_stay_borrowed(
    named: Fn[Nat, Bool], plain: Fn[Nat, Bool], given: Nat, words: Nat, fits: Eq[given + words <= 8, True],
    low: Nat, positional: Eq[low < given, True],
) -> Eq[holds(finished(bound(named, plain, given, words), finished_from(given), finished_words()), low), False]:
    """No word of a positional argument is released: the caller owns its value."""
    return rewrite(finished_call_releases_what_it_owns(named, plain, given, words, fits),
                   absent(named, plain, low, given, words, positional))


def asked(factory: Fn[Nat, Bool], index: Nat, words: Nat, k: Nat) -> Bool:
    """Whether the loop over the factories sets the bit ``k``."""
    match words:
        case 0:
            return False
        case _:
            return bor(band(k == index, factory(index)), asked(factory, index + 1, words - 1, k))


def nothing_more(held: Bool) -> Eq[held, bor(held, False)]:
    match held:
        case True:
            return Refl()
        case False:
            return Refl()


def set_first(here: Bool, held: Bool, later: Bool) -> Eq[bor(bor(here, held), later), bor(held, bor(band(here, True), later))]:
    match here, held:
        case (True, True):
            return Refl()
        case (True, False):
            return Refl()
        case (False, _):
            return Refl()


def not_set(here: Bool, held: Bool, later: Bool) -> Eq[bor(held, later), bor(held, bor(band(here, False), later))]:
    match here:
        case True:
            return Refl()
        case False:
            return Refl()


def owned_already(here: Bool, held: Bool, factory: Bool, later: Bool) -> Eq[
    bor(bor(here, held), bor(band(here, factory), later)), bor(here, bor(held, later))
]:
    match here:
        case True:
            return Refl()
        case False:
            return Refl()


def made_too(here: Bool, held: Bool, later: Bool) -> Eq[bor(held, bor(band(here, True), later)), bor(here, bor(held, later))]:
    match here, held:
        case (True, True):
            return Refl()
        case (True, False):
            return Refl()
        case (False, _):
            return Refl()


def made_adds(
    factory: Fn[Nat, Bool], owned: list[Nat], index: Nat, words: Nat, k: Nat,
) -> Eq[holds(made(factory, owned, index, words), k), bor(holds(owned, k), asked(factory, index, words, k))]:
    """The factories add their own bits to the mask and take none away."""
    match words:
        case 0:
            return nothing_more(holds(owned, k))
        case _:
            later = asked(factory, index + 1, words - 1, k)
            return decided(factory(index),
                lambda yes: rewrite(yes, trans(made_adds(factory, [index, *owned], index + 1, words - 1, k),
                    set_first(k == index, holds(owned, k), later))),
                lambda no: rewrite(no, trans(made_adds(factory, owned, index + 1, words - 1, k),
                    not_set(k == index, holds(owned, k), later))))


def borrowed[A: Type](plain: Bool, known: Eq[bor(False, plain), True], then: Fn[Eq[plain, True], A]) -> A:
    return then(known)


def either_is_owned(
    named: Fn[Nat, Bool], factory: Fn[Nat, Bool], plain: Fn[Nat, Bool], index: Nat, words: Nat, k: Nat,
    total: Pi[Nat, lambda i: Eq[bor(named(i), plain(i)), True]],
) -> Eq[
    bor(holds(bound(named, plain, index, words), k), asked(factory, index, words, k)),
    holds(bound(lambda i: bor(named(i), factory(i)), plain, index, words), k),
]:
    """``total``: the call is complete, so each formal has an owned value or a borrowed default."""
    match words:
        case 0:
            return Refl()
        case _:
            here = k == index
            held = holds(bound(named, plain, index + 1, words - 1), k)
            later = asked(factory, index + 1, words - 1, k)
            rest = either_is_owned(named, factory, plain, index + 1, words - 1, k, total)
            return decided(named(index),
                lambda yes: rewrite(yes, trans(owned_already(here, held, factory(index), later), cong(lambda x: bor(here, x), rest))),
                lambda no: rewrite(no, borrowed(plain(index), trans(cong(lambda x: bor(x, plain(index)), sym(no)), total(index)),
                    lambda filled: rewrite(filled, decided(factory(index),
                        lambda yes: rewrite(yes, trans(made_too(here, held, later), cong(lambda x: bor(here, x), rest))),
                        lambda neither: rewrite(neither, rewrite(filled, trans(sym(not_set(here, held, later)), rest))))))))


def same_bits_same_walk(
    one: list[Nat], other: list[Nat], index: Nat, words: Nat, same: Pi[Nat, lambda k: Eq[holds(one, k), holds(other, k)]],
) -> Eq[refused(one, index, words), refused(other, index, words)]:
    """What a walk releases depends on the bits of the mask alone."""
    match words:
        case 0:
            return Refl()
        case _:
            rest = same_bits_same_walk(one, other, index + 1, words - 1, same)
            return rewrite(same(index), decided(holds(other, index),
                lambda yes: rewrite(yes, cong(lambda tail: [index, *tail], rest)), lambda no: rewrite(no, rest)))


def refused_factories_release_what_they_made(
    named: Fn[Nat, Bool], factory: Fn[Nat, Bool], plain: Fn[Nat, Bool], given: Nat, words: Nat,
    total: Pi[Nat, lambda i: Eq[bor(named(i), plain(i)), True]],
) -> Eq[
    refused(made(factory, bound(named, plain, given, words), made_from(given), words), refused_from(given), words),
    bound(lambda i: bor(named(i), factory(i)), plain, given, words),
]:
    owned = bound(named, plain, given, words)
    both = bound(lambda i: bor(named(i), factory(i)), plain, given, words)
    return trans(
        same_bits_same_walk(made(factory, owned, given, words), both, given, words, lambda k: trans(
            made_adds(factory, owned, given, words, k), either_is_owned(named, factory, plain, given, words, k, total))),
        refused_call_releases_what_it_owns(lambda i: bor(named(i), factory(i)), plain, given, words))


def finished_factories_release_what_they_made(
    named: Fn[Nat, Bool], factory: Fn[Nat, Bool], plain: Fn[Nat, Bool], given: Nat, words: Nat, fits: Eq[given + words <= 8, True],
    total: Pi[Nat, lambda i: Eq[bor(named(i), plain(i)), True]],
) -> Eq[
    finished(made(factory, bound(named, plain, given, words), made_from(given), words), finished_from(given), finished_words()),
    bound(lambda i: bor(named(i), factory(i)), plain, given, words),
]:
    """Each word that owns the value of a keyword or of a factory is released once."""
    owned = bound(named, plain, given, words)
    mask = made(factory, owned, given, words)
    both = bound(lambda i: bor(named(i), factory(i)), plain, given, words)
    return trans(same_walk(mask, 0, 8), trans(
        same_bits_same_walk(mask, both, 0, 8, lambda k: trans(
            made_adds(factory, owned, given, words, k), either_is_owned(named, factory, plain, given, words, k, total))),
        trans(sym(same_walk(both, 0, 8)), finished_call_releases_what_it_owns(lambda i: bor(named(i), factory(i)), plain, given, words, fits))))
