"""A keyword call can expose its operands without a temporary tuple and dict.

Entries denote *occurrences*, not identities. A value can appear twice, and
a name and a value can denote the same object. The runtime reads positional
slots, named slots and exact string names in that order. The low eight bits
of counts give the positional count, the remaining bits the keyword count.

The caller has already resolved the callable and receiver. It evaluates the
same operands once, in order, holds the slots across the non-consuming call
and preserves the exception while releasing its owners. The observation can
include the result, mutations or an exceptional exit. It depends on the three
sequences, not on the private packing containers. See also keyword_words for
the binder's separate release proof.
"""

from __future__ import annotations

from pcc.proof.arithmetic import band_left, band_right, nat_eq_true
from pcc.proof.lists import append, dropped, length, same, same_true, taken
from pcc.proof.numbers import division_unique
from pcc.proof.prelude import Eq, Refl, cong, sym
from pcc.proof.runtime import Bool, Fn, Nat, linear, rewrite


def prefix(xs: list[Nat], ys: list[Nat]) -> Eq[taken(append(xs, ys), length(xs)), xs]:
    match xs:
        case []:
            return Refl()
        case [x, *rest]:
            return cong(lambda more: [x, *more], prefix(rest, ys))


def suffix(xs: list[Nat], ys: list[Nat]) -> Eq[dropped(append(xs, ys), length(xs)), ys]:
    match xs:
        case []:
            return Refl()
        case [_, *rest]:
            return suffix(rest, ys)


def fits(pos: list[Nat], named: list[Nat], names: list[Nat]) -> Bool:
    return length(pos) + length(named) <= 8 and (0 < length(named) and length(named) == length(names))


def layout(pos: list[Nat], named: list[Nat], names: list[Nat], words: list[Nat], counts: Nat) -> Bool:
    return same(append(pos, append(named, names)), words) and counts == length(pos) + 256 * length(named)


def accepts(pos: list[Nat], named: list[Nat], names: list[Nat], words: list[Nat], counts: Nat) -> Bool:
    return fits(pos, named, names) and layout(pos, named, names, words, counts)


def slots(call: Fn[list[Nat], list[Nat], list[Nat], Nat], words: list[Nat], counts: Nat) -> Nat:
    n = counts % 256
    k = counts // 256
    tail = dropped(words, n)
    return call(taken(words, n))(taken(tail, k))(dropped(tail, k))


def same_call(call: Fn[list[Nat], list[Nat], list[Nat], Nat],
              pos: list[Nat], named: list[Nat], names: list[Nat], words: list[Nat], counts: Nat,
              yes: Eq[accepts(pos, named, names, words, counts), True]) -> Eq[
    slots(call, words, counts), call(pos)(named)(names)
]:
    good = fits(pos, named, names)
    arranged = layout(pos, named, names, words, counts)
    capacity = band_left(length(pos) + length(named) <= 8,
                         0 < length(named) and length(named) == length(names), band_left(good, arranged, yes))
    values = append(named, names)
    all_words = append(pos, values)
    code = length(pos) + 256 * length(named)
    ok = band_right(good, arranged, yes)
    items = same_true(all_words, words, band_left(same(all_words, words), counts == code, ok))
    size = nat_eq_true(counts, code, band_right(same(all_words, words), counts == code, ok))
    parts = division_unique(counts, 256, length(named), length(pos), linear(size), linear(capacity), Refl())
    return rewrite(sym(items), rewrite(parts.right, rewrite(parts.left,
        rewrite(prefix(pos, values), rewrite(suffix(pos, values),
        rewrite(prefix(named, names), rewrite(suffix(named, names), Refl())))))))
