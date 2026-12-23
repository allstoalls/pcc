"""Python's lists in checked functions.

A checked function never changes a list, so ``list[A]`` is a value: ``[]`` or
``[x, *rest]``. The checker reads ``len(xs)`` as :func:`length`, ``xs + ys`` as
:func:`append`, ``xs[i]`` as :func:`item`, ``xs[i:j]`` as :func:`dropped` and
:func:`taken`, ``sum(xs)`` as :func:`total`, a comprehension as :func:`kept` and
:func:`mapped`, and ``for x in xs`` as :func:`each`. Python itself runs the source.
"""

from __future__ import annotations

from pcc.proof.arithmetic import band_left, band_right, both, nat_eq_refl, nat_eq_true
from pcc.proof.prelude import And, Both, Eq, Refl, absurd, cong, cong2, monus
from pcc.proof.runtime import Bool, Fn, Level, Nat, Type, impossible, linear

__all__ = [
    "append",
    "append_assoc",
    "append_nil",
    "between",
    "dropped",
    "each",
    "each_append",
    "item",
    "item_mapped",
    "item_same",
    "kept",
    "kept_append",
    "length",
    "length_append",
    "length_between",
    "length_dropped",
    "length_kept",
    "length_mapped",
    "length_reversed",
    "length_taken",
    "mapped",
    "mapped_append",
    "numbered",
    "reversed_onto",
    "same",
    "same_refl",
    "same_true",
    "taken",
    "taken_all",
    "taken_dropped",
    "total",
    "total_append",
    "zipped",
]


def length[u: Level, A: Type[u]](xs: list[A]) -> Nat:
    match xs:
        case []:
            return 0
        case [_, *rest]:
            return length(rest) + 1


def append[u: Level, A: Type[u]](xs: list[A], ys: list[A]) -> list[A]:
    match xs:
        case []:
            return ys
        case [x, *rest]:
            return [x, *append(rest, ys)]


def item[u: Level, A: Type[u]](xs: list[A], i: Nat, inside: Eq[i < length(xs), True]) -> A:
    match xs, i:
        case ([], _):
            return absurd(linear(inside))
        case ([x, *_], 0):
            return x
        case ([_, *rest], _):
            return item(rest, i - 1, linear(inside))


def taken[u: Level, A: Type[u]](xs: list[A], n: Nat) -> list[A]:
    """The first ``n`` items, or all if there are fewer."""
    match n, xs:
        case (0, _):
            return []
        case (_, []):
            return []
        case (_, [x, *rest]):
            return [x, *taken(rest, n - 1)]


def dropped[u: Level, A: Type[u]](xs: list[A], n: Nat) -> list[A]:
    """What comes after the first ``n`` items."""
    match n, xs:
        case (0, _):
            return xs
        case (_, []):
            return []
        case (_, [_, *rest]):
            return dropped(rest, n - 1)


def mapped[u: Level, v: Level, A: Type[u], B: Type[v]](xs: list[A], f: Fn[A, B]) -> list[B]:
    match xs:
        case []:
            return []
        case [x, *rest]:
            return [f(x), *mapped(rest, f)]


def kept[u: Level, A: Type[u]](xs: list[A], test: Fn[A, Bool]) -> list[A]:
    match xs:
        case []:
            return []
        case [x, *rest]:
            if test(x):
                return [x, *kept(rest, test)]
            return kept(rest, test)


def between(start: Nat, count: Nat) -> list[Nat]:
    """``count`` numbers from ``start`` on."""
    match count:
        case 0:
            return []
        case _:
            return [start, *between(start + 1, count - 1)]


def total(xs: list[Nat]) -> Nat:
    match xs:
        case []:
            return 0
        case [x, *rest]:
            return x + total(rest)


def each[u: Level, v: Level, A: Type[u], S: Type[v]](step: Fn[A, S, S], xs: list[A], start: S) -> S:
    """``start`` after one round for each item."""
    match xs:
        case []:
            return start
        case [x, *rest]:
            return each(step, rest, step(x)(start))


def numbered[u: Level, A: Type[u]](xs: list[A], start: Nat = 0) -> list[tuple[Nat, A]]:
    """What ``enumerate`` goes over."""
    match xs:
        case []:
            return []
        case [x, *rest]:
            return [(start, x), *numbered(rest, start + 1)]


def zipped[u: Level, v: Level, A: Type[u], B: Type[v]](xs: list[A], ys: list[B]) -> list[tuple[A, B]]:
    """What ``zip`` goes over: it stops with the shorter list."""
    match xs, ys:
        case ([], _):
            return []
        case (_, []):
            return []
        case ([x, *rest], [y, *more]):
            return [(x, y), *zipped(rest, more)]


def same(xs: list[Nat], ys: list[Nat]) -> Bool:
    """``xs == ys``"""
    match xs, ys:
        case ([], []):
            return True
        case ([x, *rest], [y, *more]):
            return x == y and same(rest, more)
        case (_, _):
            return False


def reversed_onto[u: Level, A: Type[u]](xs: list[A], ys: list[A]) -> list[A]:
    """The items of ``xs`` from the last to the first, then ``ys``."""
    match xs:
        case []:
            return ys
        case [x, *rest]:
            return reversed_onto(rest, [x, *ys])


# -- what is true of them -------------------------------------------------------

def length_append[u: Level, A: Type[u]](xs: list[A], ys: list[A]) -> Eq[length(append(xs, ys)), length(xs) + length(ys)]:
    match xs:
        case []:
            return linear()
        case [_, *rest]:
            return linear(length_append(rest, ys))


def append_nil[u: Level, A: Type[u]](xs: list[A]) -> Eq[append(xs, []), xs]:
    match xs:
        case []:
            return Refl()
        case [x, *rest]:
            return cong(lambda tail: [x, *tail], append_nil(rest))


def append_assoc[u: Level, A: Type[u]](
    xs: list[A], ys: list[A], zs: list[A]
) -> Eq[append(append(xs, ys), zs), append(xs, append(ys, zs))]:
    match xs:
        case []:
            return Refl()
        case [x, *rest]:
            return cong(lambda tail: [x, *tail], append_assoc(rest, ys, zs))


def taken_dropped[u: Level, A: Type[u]](xs: list[A], n: Nat) -> Eq[append(taken(xs, n), dropped(xs, n)), xs]:
    match n, xs:
        case (0, _):
            return Refl()
        case (_, []):
            return Refl()
        case (_, [x, *rest]):
            return cong(lambda tail: [x, *tail], taken_dropped(rest, n - 1))


def length_mapped[u: Level, v: Level, A: Type[u], B: Type[v]](
    xs: list[A], f: Fn[A, B]
) -> Eq[length(mapped(xs, f)), length(xs)]:
    match xs:
        case []:
            return Refl()
        case [_, *rest]:
            return linear(length_mapped(rest, f))


def mapped_append[u: Level, v: Level, A: Type[u], B: Type[v]](
    xs: list[A], ys: list[A], f: Fn[A, B]
) -> Eq[mapped(append(xs, ys), f), append(mapped(xs, f), mapped(ys, f))]:
    match xs:
        case []:
            return Refl()
        case [x, *rest]:
            return cong(lambda tail: [f(x), *tail], mapped_append(rest, ys, f))


def item_mapped[u: Level, v: Level, A: Type[u], B: Type[v]](
    xs: list[A], f: Fn[A, B], i: Nat, here: Eq[i < length(xs), True], there: Eq[i < length(mapped(xs, f)), True]
) -> Eq[item(mapped(xs, f), i, there), f(item(xs, i, here))]:
    match xs, i:
        case ([], _):
            return absurd(linear(here))
        case ([_, *_], 0):
            return Refl()
        case ([_, *rest], _):
            return item_mapped(rest, f, i - 1, linear(here), linear(there))


def kept_append[u: Level, A: Type[u]](
    xs: list[A], ys: list[A], test: Fn[A, Bool]
) -> Eq[kept(append(xs, ys), test), append(kept(xs, test), kept(ys, test))]:
    match xs:
        case []:
            return Refl()
        case [x, *rest]:
            if test(x):
                return cong(lambda tail: [x, *tail], kept_append(rest, ys, test))
            return kept_append(rest, ys, test)


def length_between(start: Nat, count: Nat) -> Eq[length(between(start, count)), count]:
    match count:
        case 0:
            return Refl()
        case _:
            return linear(length_between(start + 1, count - 1))


def total_append(xs: list[Nat], ys: list[Nat]) -> Eq[total(append(xs, ys)), total(xs) + total(ys)]:
    match xs:
        case []:
            return linear()
        case [_, *rest]:
            return linear(total_append(rest, ys))


def each_append[u: Level, v: Level, A: Type[u], S: Type[v]](
    step: Fn[A, S, S], xs: list[A], ys: list[A], start: S
) -> Eq[each(step, append(xs, ys), start), each(step, ys, each(step, xs, start))]:
    match xs:
        case []:
            return Refl()
        case [x, *rest]:
            return each_append(step, rest, ys, step(x)(start))


def same_refl(xs: list[Nat]) -> Eq[same(xs, xs), True]:
    match xs:
        case []:
            return Refl()
        case [x, *rest]:
            return both(nat_eq_refl(x), same_refl(rest))


def same_true(xs: list[Nat], ys: list[Nat], p: Eq[same(xs, ys), True]) -> Eq[xs, ys]:
    match xs, ys:
        case ([], []):
            return Refl()
        case ([x, *rest], [y, *more]):
            return cong2(
                lambda head: lambda tail: [head, *tail],
                nat_eq_true(x, y, band_left(x == y, same(rest, more), p)),
                same_true(rest, more, band_right(x == y, same(rest, more), p)),
            )
        case ([], [_, *_]):
            return impossible(p)
        case ([_, *_], []):
            return impossible(p)


def length_kept[u: Level, A: Type[u]](xs: list[A], test: Fn[A, Bool]) -> Eq[length(kept(xs, test)) <= length(xs), True]:
    match xs:
        case []:
            return Refl()
        case [x, *rest]:
            if test(x):
                return linear(length_kept(rest, test))
            return linear(length_kept(rest, test))


def length_taken[u: Level, A: Type[u]](xs: list[A], n: Nat) -> And[Eq[length(taken(xs, n)) <= n, True], Eq[length(taken(xs, n)) <= length(xs), True]]:
    match n, xs:
        case (0, _):
            return Both(Refl(), linear())
        case (_, []):
            return Both(Refl(), Refl())
        case (_, [_, *rest]):
            less = length_taken(rest, n - 1)
            return Both(linear(less), linear(less))


def taken_all[u: Level, A: Type[u]](xs: list[A], n: Nat) -> Eq[length(taken(xs, n)) + monus(length(xs), n), length(xs)]:
    match n, xs:
        case (0, _):
            return linear()
        case (_, []):
            return Refl()
        case (_, [_, *rest]):
            return linear(taken_all(rest, n - 1))


def length_dropped[u: Level, A: Type[u]](xs: list[A], n: Nat) -> Eq[length(dropped(xs, n)), monus(length(xs), n)]:
    match n, xs:
        case (0, _):
            return Refl()
        case (_, []):
            return Refl()
        case (_, [_, *rest]):
            return length_dropped(rest, n - 1)


def length_reversed[u: Level, A: Type[u]](xs: list[A], ys: list[A]) -> Eq[length(reversed_onto(xs, ys)), length(xs) + length(ys)]:
    match xs:
        case []:
            return linear()
        case [x, *rest]:
            return linear(length_reversed(rest, [x, *ys]))


def item_same[u: Level, A: Type[u]](xs: list[A], i: Nat, p: Eq[i < length(xs), True], q: Eq[i < length(xs), True]) -> Eq[item(xs, i, p), item(xs, i, q)]:
    """Which proof shows that the index is in range makes no difference."""
    match xs, i:
        case ([], _):
            return absurd(linear(p))
        case ([_, *_], 0):
            return Refl()
        case ([_, *rest], _):
            return item_same(rest, i - 1, linear(p), linear(q))
