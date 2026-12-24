"""The words of memory after compiled code has kept a dead object.

The object becomes the first of the pool of its size. Its descriptor shows no
slots, the word of its size links the object that was first, and the pool has
space for one object less. Every other word is what it was.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_of_eq, nat_eq_true
from pcc.proof.collection import clash, look
from pcc.proof.collector_counted_discard import kept, put_at, put_off, put_other, two_places, untyped, with_space
from pcc.proof.collector_counted_heap import turned
from pcc.proof.collector_counted_memory import Word
from pcc.proof.collector_counted_words import word_cell
from pcc.proof.collector_refinement import differ, otherwise
from pcc.proof.memory import At, Count, Link, Memory, put
from pcc.proof.prelude import Empty, Eq, Inl, Inr, Refl, absurd, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, linear, nonneg


# -- two different things ----------------------------------------------------

def by_value(f: Fn[Nat, Bool], x: Nat, y: Nat, yes: Eq[f(x), True], no: Eq[f(y), False]) -> Eq[x == y, False]:
    """What a property tells apart are two things."""
    match look(x == y):
        case Inr(other):
            return other
        case Inl(same):
            match nat_eq_true(x, y, same):
                case Refl():
                    return absurd(clash(f(x), yes, no))


def no_pool_17(i: Nat, small: Eq[i <= 16, True], e: Eq[i, 17]) -> Empty:
    return linear(small, e)


def by_place(home: Fn[Nat, Nat], p: Nat, v: Nat, i: Nat, here: Eq[home(p), i], small: Eq[i <= 16, True], out: Eq[home(v), 17]) -> Eq[p == v, False]:
    match look(p == v):
        case Inr(other):
            return other
        case Inl(same):
            match nat_eq_true(p, v, same):
                case Refl():
                    return absurd(no_pool_17(i, small, trans(sym(here), out)))


def same_top(i: Nat, k: Nat, e: Eq[i * 16, k * 16]) -> Eq[i, k]:
    return linear(e)


def other_top(i: Nat, k: Nat, no: Eq[i == k, False]) -> Eq[i * 16 == k * 16, False]:
    return differ(i * 16, k * 16, lambda e: clash(i == k, nat_eq_of_eq(i, k, same_top(i, k, e)), no))


def same_space(i: Nat, k: Nat, e: Eq[i * 16 + 8, k * 16 + 8]) -> Eq[i, k]:
    return linear(e)


def other_space(i: Nat, k: Nat, no: Eq[i == k, False]) -> Eq[i * 16 + 8 == k * 16 + 8, False]:
    return differ(i * 16 + 8, k * 16 + 8, lambda e: clash(i == k, nat_eq_of_eq(i, k, same_space(i, k, e)), no))


def between(i: Nat, k: Nat, low: Bool, known: Eq[i <= k, low], e: Eq[i * 16, k * 16 + 8]) -> Empty:
    match low:
        case True:
            return linear(known, e)
        case False:
            return linear(known, e)


def top_is_no_space(i: Nat, k: Nat) -> Eq[i * 16 == k * 16 + 8, False]:
    return differ(i * 16, k * 16 + 8, lambda e: between(i, k, i <= k, Refl(), e))


def space_is_no_top(i: Nat, k: Nat) -> Eq[i * 16 + 8 == k * 16, False]:
    return turned(k * 16, i * 16 + 8, top_is_no_space(k, i))


# -- the memory after the object is kept -------------------------------------

def kept_block(m: Memory, v: Nat, empty: Nat, words: Nat, pools: Nat, space: Nat, top: Word, b: Nat, o: Nat, a: Eq[b == v, False], c: Eq[
    b == pools, False
]) -> Eq[kept(untyped(m, v, empty), v, words, pools, space, top).heap(b)(o), m.heap(b)(o)]:
    return trans(
        put_other(put(with_space(untyped(m, v, empty), words, pools, space), At(v, 0), 24, word_cell(top)), pools, words * 16, 0, Link(At(v, 0)), b, o, c),
        trans(put_other(with_space(untyped(m, v, empty), words, pools, space), v, 0, 24, word_cell(top), b, o, a), trans(
            put_other(untyped(m, v, empty), pools, words * 16 + 8, 0, Count(nonneg(space) - nonneg(1)), b, o, c),
            put_other(m, v, 0, 16, Link(At(empty, 0)), b, o, a),
        ))
    )


def kept_own(
    m: Memory, v: Nat, empty: Nat, words: Nat, pools: Nat, space: Nat, top: Word, b: Nat, o: Nat, c: Eq[b == pools, False], size: Eq[o == 24, False],
    kind: Eq[o == 16, False],
) -> Eq[kept(untyped(m, v, empty), v, words, pools, space, top).heap(b)(o), m.heap(b)(o)]:
    """Of the object itself only the words of its descriptor and of its size change."""
    return trans(
        put_other(put(with_space(untyped(m, v, empty), words, pools, space), At(v, 0), 24, word_cell(top)), pools, words * 16, 0, Link(At(v, 0)), b, o, c),
        trans(otherwise(size, Refl()), trans(
            put_other(untyped(m, v, empty), pools, words * 16 + 8, 0, Count(nonneg(space) - nonneg(1)), b, o, c), otherwise(kind, Refl()),
        ))
    )


def kept_link(m: Memory, v: Nat, empty: Nat, words: Nat, pools: Nat, space: Nat, top: Word, c: Eq[v == pools, False]) -> Eq[
    kept(untyped(m, v, empty), v, words, pools, space, top).heap(v)(24), word_cell(top)
]:
    return trans(
        put_other(put(with_space(untyped(m, v, empty), words, pools, space), At(v, 0), 24, word_cell(top)), pools, words * 16, 0, Link(At(v, 0)), v, 24, c),
        put_at(with_space(untyped(m, v, empty), words, pools, space), v, 0, 24, word_cell(top)),
    )


def kept_type(m: Memory, v: Nat, empty: Nat, words: Nat, pools: Nat, space: Nat, top: Word, c: Eq[v == pools, False]) -> Eq[
    kept(untyped(m, v, empty), v, words, pools, space, top).heap(v)(16), Link(At(empty, 0))
]:
    return trans(
        put_other(put(with_space(untyped(m, v, empty), words, pools, space), At(v, 0), 24, word_cell(top)), pools, words * 16, 0, Link(At(v, 0)), v, 16, c),
        trans(
            put_other(untyped(m, v, empty), pools, words * 16 + 8, 0, Count(nonneg(space) - nonneg(1)), v, 16, c),
            put_at(m, v, 0, 16, Link(At(empty, 0))),
        ),
    )


def table_word(
    m: Memory, v: Nat, empty: Nat, words: Nat, pools: Nat, space: Nat, top: Word, o: Nat, c: Eq[pools == v, False], a: Eq[o == words * 16, False],
    e: Eq[o == words * 16 + 8, False],
) -> Eq[kept(untyped(m, v, empty), v, words, pools, space, top).heap(pools)(o), m.heap(pools)(o)]:
    """The words of the other pools."""
    return trans(
        put_off(put(with_space(untyped(m, v, empty), words, pools, space), At(v, 0), 24, word_cell(top)), pools, words * 16, 0, Link(At(v, 0)), pools, o, a),
        trans(put_other(with_space(untyped(m, v, empty), words, pools, space), v, 0, 24, word_cell(top), pools, o, c), trans(
            put_off(untyped(m, v, empty), pools, words * 16 + 8, 0, Count(nonneg(space) - nonneg(1)), pools, o, e),
            put_other(m, v, 0, 16, Link(At(empty, 0)), pools, o, c),
        ))
    )


def table_top(m: Memory, v: Nat, empty: Nat, words: Nat, pools: Nat, space: Nat, top: Word) -> Eq[
    kept(untyped(m, v, empty), v, words, pools, space, top).heap(pools)(words * 16), Link(At(v, 0))
]:
    return put_at(put(with_space(untyped(m, v, empty), words, pools, space), At(v, 0), 24, word_cell(top)), pools, words * 16, 0, Link(At(v, 0)))


def table_space(m: Memory, v: Nat, empty: Nat, words: Nat, pools: Nat, space: Nat, top: Word, c: Eq[pools == v, False]) -> Eq[
    kept(untyped(m, v, empty), v, words, pools, space, top).heap(pools)(words * 16 + 8), Count(nonneg(space) - nonneg(1))
]:
    return trans(
        put_off(
            put(with_space(untyped(m, v, empty), words, pools, space), At(v, 0), 24, word_cell(top)), pools, words * 16, 0, Link(At(v, 0)), pools,
            words * 16 + 8, turned(words * 16, words * 16 + 8, two_places(words * 16)),
        ),
        trans(
            put_other(with_space(untyped(m, v, empty), words, pools, space), v, 0, 24, word_cell(top), pools, words * 16 + 8, c),
            put_at(untyped(m, v, empty), pools, words * 16 + 8, 0, Count(nonneg(space) - nonneg(1))),
        ),
    )
