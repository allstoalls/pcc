"""What compiled code does with an object whose slots it has given up.

``discard`` of ``collector_counted_code`` keeps the object in the pool of its
size if that has space, and gives it back to the runtime otherwise. In the model
this is ``discarded`` of ``collector_counted_heap``. ``lets_go_of`` says that the
memory still shows the heap after it.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.collector_counted_code import discard
from pcc.proof.collector_counted_free import Frees, Head, Heads, frees
from pcc.proof.collector_counted_heap import turned
from pcc.proof.collector_counted_memory import Address, Host, Number, Word, after_four, as_word, rest_of_four
from pcc.proof.collector_counted_shown import Room, flagged
from pcc.proof.collector_counted_source import pcc_rt_object_free
from pcc.proof.collector_counted_words import (
    carry, fourth, frees_word, is_number, load_at, low_and_none, minus, plus, quarter, store_at, takes_word, times_number, word_cell,
)
from pcc.proof.collector_refinement import branch, differ, missed, otherwise, step
from pcc.proof.integer import monus_add, pick
from pcc.proof.memory import At, Bits, Cell, Count, Done, Flags, Link, Memory, Out, State, World, Zero, as_flags, bind, put, same_kind
from pcc.proof.prelude import Eq, Refl, Tt, Unit, cong, monus, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, impossible, linear, nonneg, suc


# -- the place of a pool -----------------------------------------------------

def rest_on(r: Nat, n: Nat) -> Nat:
    """``rest_of_four(x + n)`` for an ``x`` with the rest ``r``."""
    match n:
        case 0:
            return r
        case _:
            return after_four(rest_on(r, n - 1))


def fourth_on(r: Nat, q: Nat, n: Nat) -> Nat:
    """``fourth(x + n)`` for an ``x`` with the rest ``r`` and the fourth part ``q``."""
    match n:
        case 0:
            return q
        case _:
            return carry(rest_on(r, n) == 0, fourth_on(r, q, n - 1))


def rest_eight(x: Nat) -> Eq[rest_of_four(x + 8), rest_on(rest_of_four(x), 8)]:
    return Refl()


def fourth_eight(x: Nat) -> Eq[fourth(x + 8), fourth_on(rest_of_four(x), fourth(x), 8)]:
    return Refl()


def eight_more_words(n: Nat) -> Eq[suc(n) * 8, n * 8 + 8]:
    return linear()


def twice_more(n: Nat, q: Nat, e: Eq[q, n * 2]) -> Eq[q + 2, suc(n) * 2]:
    return linear(e)


def no_rest(words: Nat) -> Eq[rest_of_four(words * 8), 0]:
    match words:
        case 0:
            return Refl()
        case _:
            return trans(cong(lambda x: rest_of_four(x), eight_more_words(words - 1)), trans(rest_eight((words - 1) * 8), cong(lambda r: rest_on(r, 8), no_rest(words - 1))))


def two_words(words: Nat) -> Eq[fourth(words * 8), words * 2]:
    """A pool has two words for each number of fixed words."""
    match words:
        case 0:
            return Refl()
        case _:
            return trans(cong(lambda x: fourth(x), eight_more_words(words - 1)), trans(fourth_eight((words - 1) * 8), trans(
                cong(lambda r: fourth_on(r, fourth((words - 1) * 8), 8), no_rest(words - 1)),
                twice_more(words - 1, fourth((words - 1) * 8), two_words(words - 1)),
            )))


def least(x: Nat) -> Eq[32 <= 32 + x, True]:
    return linear()


def without_header(x: Nat) -> Eq[monus(32 + x, 32), x]:
    return linear(monus_add(32 + x, 32, least(x)))


def body_size(x: Nat) -> Eq[nonneg(32 + x) - nonneg(32), nonneg(x)]:
    return trans(cong(lambda t: pick(t, 32 + x, 32), least(x)), cong(lambda n: nonneg(n), without_header(x)))


def first_place(words: Nat) -> Eq[0 + words * 2 * 8, words * 16]:
    return linear()


def second_place(words: Nat) -> Eq[0 + suc(words * 2) * 8, words * 16 + 8]:
    return linear()


# -- one word of memory ------------------------------------------------------

def reads(m: Memory, c: Cell, is_c: Cell, x: Word, was: Eq[c, is_c], says: Eq[as_word(m, is_c), Done(m, x)]) -> Eq[as_word(m, c), Done(m, x)]:
    return trans(cong(lambda c: as_word(m, c), was), says)


def reads_back(m: Memory, x: Word) -> Eq[as_word(m, word_cell(x)), Done(m, x)]:
    match x:
        case Number(_):
            return Refl()
        case Address(_):
            return Refl()


def put_other(m: Memory, a: Nat, start: Nat, p: Nat, new: Cell, b: Nat, o: Nat, apart: Eq[b == a, False]) -> Eq[
    put(m, At(a, start), p, new).heap(b)(o), m.heap(b)(o)
]:
    return missed(o == start + p, b == a, new, m.heap(b)(o), m.heap(b)(o), apart, Refl())


def put_off(m: Memory, a: Nat, start: Nat, p: Nat, new: Cell, b: Nat, o: Nat, off: Eq[o == start + p, False]) -> Eq[
    put(m, At(a, start), p, new).heap(b)(o), m.heap(b)(o)
]:
    return otherwise(off, Refl())


def put_at(m: Memory, a: Nat, start: Nat, p: Nat, new: Cell) -> Eq[put(m, At(a, start), p, new).heap(a)(start + p), new]:
    return branch(nat_eq_refl(start + p), branch(nat_eq_refl(a), Refl()))


# -- an object without its slots ---------------------------------------------

class Bodied[m: Memory, v: Nat, pools: Nat, words: Nat, stride: Nat](Data):
    """What ``discard`` reads of an object."""


@dataclass(frozen=True)
class Body[m: Memory, v: Nat, pools: Nat, words: Nat, stride: Nat](Bodied[m, v, pools, words, stride]):
    d: Nat
    elements: Nat
    counted: Nat
    typed: Eq[m.heap(v)(16), Link(At(d, 0))]
    prefix: Eq[m.heap(d)(8), Count(nonneg(32 + words * 8))]
    width: Eq[m.heap(d)(16), Count(nonneg(stride))]
    size: Eq[m.heap(v)(24), Count(nonneg(elements))]
    count: Eq[m.heap(v)(0), Count(nonneg(counted))]
    flags: Eq[flagged(m.heap(v)(12)), True]


def is_small(words: Nat, stride: Nat) -> Bool:
    return 32 + words * 8 <= 160 and stride == 0


def untyped(m: Memory, v: Nat, empty: Nat) -> Memory:
    """The object with the descriptor that shows no slots."""
    return put(m, At(v, 0), 16, Link(At(empty, 0)))


def gives_back(w: World, h: Host, m: Memory, v: Nat) -> Out[Unit]:
    return bind(frees_word(Address(At(v, 0)), lambda p: pcc_rt_object_free(w, h, m, p)), lambda m: lambda _: Done(m, Tt()))


def keeps(m: Memory, v: Nat, words: Nat, pools: Nat, space: Word) -> Out[Unit]:
    """The object becomes the first of its pool."""
    return bind(minus(m, space, Number(nonneg(1))), lambda m: lambda x24: bind(store_at(m, Address(At(pools, words * 16 + 8)), 0, x24), lambda m: lambda _: bind(
        load_at(m, Address(At(pools, words * 16)), 0), lambda m: lambda x25: bind(store_at(m, Address(At(v, 0)), 24, x25), lambda m: lambda _: bind(
            store_at(m, Address(At(pools, words * 16)), 0, Address(At(v, 0))), lambda m: lambda _: Done(m, Tt())
        ))
    )))


def looks(w: World, h: Host, m: Memory, v: Nat, words: Nat, pools: Nat) -> Out[Unit]:
    """A small object: is there space in its pool?"""
    return bind(load_at(m, Address(At(pools, words * 16 + 8)), 0), lambda m: lambda x22: bind(is_number(m, x22, 0), lambda m: lambda x23: (
        gives_back(w, h, m, v) if x23 else keeps(m, v, words, pools, x22)
    )))


def pool_words(w: World, h: Host, m: Memory, v: Nat, pools: Nat, first: Nat, second: Nat) -> Out[Unit]:
    return bind(load_at(m, Address(At(pools, second)), 0), lambda m: lambda x22: bind(is_number(m, x22, 0), lambda m: lambda x23: (
        gives_back(w, h, m, v) if x23 else bind(
            minus(m, x22, Number(nonneg(1))), lambda m: lambda x24: bind(store_at(m, Address(At(pools, second)), 0, x24), lambda m: lambda _: bind(
                load_at(m, Address(At(pools, first)), 0), lambda m: lambda x25: bind(store_at(m, Address(At(v, 0)), 24, x25), lambda m: lambda _: bind(
                    store_at(m, Address(At(pools, first)), 0, Address(At(v, 0))), lambda m: lambda _: Done(m, Tt())
                ))
            ))
        )
    )))


def pool_at(w: World, h: Host, m: Memory, v: Nat, pools: Nat, x: Nat) -> Out[Unit]:
    return pool_words(w, h, m, v, pools, 0 + x * 8, 0 + suc(x) * 8)


def pool_from(w: World, h: Host, m: Memory, v: Nat, pools: Nat, x: Int) -> Out[Unit]:
    return bind(quarter(m, Number(x)), lambda m: lambda x18: bind(
        times_number(m, x18, 8), lambda m: lambda i19: bind(plus(m, Address(At(pools, 0)), i19), lambda m: lambda x19: bind(
            plus(m, x18, Number(nonneg(1))), lambda m: lambda x20: bind(times_number(m, x20, 8), lambda m: lambda i21: bind(
                plus(m, Address(At(pools, 0)), i21), lambda m: lambda x21: bind(load_at(m, x21, 0), lambda m: lambda x22: bind(
                    is_number(m, x22, 0), lambda m: lambda x23: (gives_back(w, h, m, v) if x23 else bind(
                        minus(m, x22, Number(nonneg(1))), lambda m: lambda x24: bind(store_at(m, x21, 0, x24), lambda m: lambda _: bind(
                            load_at(m, x19, 0), lambda m: lambda x25: bind(store_at(m, Address(At(v, 0)), 24, x25), lambda m: lambda _: bind(
                                store_at(m, x19, 0, Address(At(v, 0))), lambda m: lambda _: Done(m, Tt())
                            ))
                        ))
                    ))
                ))
            ))
        ))
    ))


def finds_pool(w: World, h: Host, m: Memory, v: Nat, words: Nat, pools: Nat) -> Eq[
    bind(minus(m, Number(nonneg(32 + words * 8)), Number(nonneg(32))), lambda m: lambda x17: bind(quarter(m, x17), lambda m: lambda x18: bind(
        times_number(m, x18, 8), lambda m: lambda i19: bind(plus(m, Address(At(pools, 0)), i19), lambda m: lambda x19: bind(
            plus(m, x18, Number(nonneg(1))), lambda m: lambda x20: bind(times_number(m, x20, 8), lambda m: lambda i21: bind(
                plus(m, Address(At(pools, 0)), i21), lambda m: lambda x21: bind(load_at(m, x21, 0), lambda m: lambda x22: bind(
                    is_number(m, x22, 0), lambda m: lambda x23: (gives_back(w, h, m, v) if x23 else bind(
                        minus(m, x22, Number(nonneg(1))), lambda m: lambda x24: bind(store_at(m, x21, 0, x24), lambda m: lambda _: bind(
                            load_at(m, x19, 0), lambda m: lambda x25: bind(store_at(m, Address(At(v, 0)), 24, x25), lambda m: lambda _: bind(
                                store_at(m, x19, 0, Address(At(v, 0))), lambda m: lambda _: Done(m, Tt())
                            ))
                        ))
                    ))
                ))
            ))
        ))
    ))), looks(w, h, m, v, words, pools)
]:
    return trans(
        cong(lambda x: pool_from(w, h, m, v, pools, x), body_size(words * 8)), trans(
            cong(lambda x: pool_at(w, h, m, v, pools, x), two_words(words)), trans(
                cong(lambda o: pool_words(w, h, m, v, pools, o, 0 + suc(words * 2) * 8), first_place(words)),
                cong(lambda o: pool_words(w, h, m, v, pools, words * 16, o), second_place(words)),
            )
        )
    )


# -- the three ways through the code -----------------------------------------

def chooses(w: World, h: Host, m: Memory, v: Nat, words: Nat, stride: Nat, pools: Nat) -> Out[Unit]:
    return looks(w, h, m, v, words, pools) if is_small(words, stride) else gives_back(w, h, m, v)


def sizes(m: Memory, words: Nat, stride: Nat) -> Eq[
    low_and_none(m, Number(nonneg(32 + words * 8)), Number(nonneg(stride)), 160), Done(m, is_small(words, stride))
]:
    return Refl()


def stores_word(m: Memory, a: Nat, start: Nat, o: Nat, x: Word, c: Cell, was: Eq[m.heap(a)(start + o), c], fits: Eq[takes_word(c), True]) -> Eq[
    store_at(m, Address(At(a, start)), o, x), Done(put(m, At(a, start), o, word_cell(x)), Tt())
]:
    return branch(trans(cong(lambda c: takes_word(c), was), fits), Refl())


def starts(w: World, h: Host, m: Memory, empty: Nat, pools: Nat, v: Nat, words: Nat, stride: Nat, body: Bodied[m, v, pools, words, stride]) -> Eq[
    discard(w, h, m, empty, pools, Address(At(v, 0))), chooses(w, h, untyped(m, v, empty), v, words, stride, pools)
]:
    """The object loses its slots, and its size decides where it goes."""
    match body:
        case Body(d, _, _, typed, prefix, width, _, _, _):
            return step(reads(m, m.heap(v)(16), Link(At(d, 0)), Address(At(d, 0)), typed, Refl()), step(
                reads(m, m.heap(d)(8), Count(nonneg(32 + words * 8)), Number(nonneg(32 + words * 8)), prefix, Refl()), step(
                    reads(m, m.heap(d)(16), Count(nonneg(stride)), Number(nonneg(stride)), width, Refl()), step(
                        stores_word(m, v, 0, 16, Address(At(empty, 0)), Link(At(d, 0)), typed, Refl()), step(sizes(untyped(m, v, empty), words, stride), cong(
                            lambda out: out if is_small(words, stride) else gives_back(w, h, untyped(m, v, empty), v),
                            finds_pool(w, h, untyped(m, v, empty), v, words, pools),
                        ))
                    )
                )
            ))


def kept(m: Memory, v: Nat, words: Nat, pools: Nat, space: Nat, top: Word) -> Memory:
    return put(put(put(
        m, At(pools, words * 16 + 8), 0, Count(nonneg(space) - nonneg(1))), At(v, 0), 24, word_cell(top)), At(pools, words * 16), 0, Link(At(v, 0))
    )


def two_places(x: Nat) -> Eq[x == x + 8, False]:
    return differ(x, x + 8, lambda e: linear(e))


def takes_any(x: Word) -> Eq[takes_word(word_cell(x)), True]:
    match x:
        case Number(_):
            return Refl()
        case Address(_):
            return Refl()


def takes_one(m: Memory, space: Nat) -> Eq[minus(m, Number(nonneg(space)), Number(nonneg(1))), Done(m, Number(nonneg(space) - nonneg(1)))]:
    return Refl()


def with_space(m: Memory, words: Nat, pools: Nat, space: Nat) -> Memory:
    return put(m, At(pools, words * 16 + 8), 0, Count(nonneg(space) - nonneg(1)))


def top_there(m: Memory, words: Nat, pools: Nat, space: Nat, top: Word, first: Eq[m.heap(pools)(words * 16), word_cell(top)]) -> Eq[
    with_space(m, words, pools, space).heap(pools)(words * 16), word_cell(top)
]:
    return trans(put_off(m, pools, words * 16 + 8, 0, Count(nonneg(space) - nonneg(1)), pools, words * 16, two_places(words * 16)), first)


def keeps_it(
    m: Memory, v: Nat, words: Nat, pools: Nat, space: Nat, top: Word, elements: Nat, apart: Eq[v == pools, False],
    left: Eq[m.heap(pools)(words * 16 + 8), Count(nonneg(space))], first: Eq[m.heap(pools)(words * 16), word_cell(top)],
    size: Eq[m.heap(v)(24), Count(nonneg(elements))],
) -> Eq[keeps(m, v, words, pools, Number(nonneg(space))), Done(kept(m, v, words, pools, space, top), Tt())]:
    return step(takes_one(m, space), step(
        stores_word(m, pools, words * 16 + 8, 0, Number(nonneg(space) - nonneg(1)), Count(nonneg(space)), left, Refl()), step(
            reads(
                with_space(m, words, pools, space), with_space(m, words, pools, space).heap(pools)(words * 16), word_cell(top), top,
                top_there(m, words, pools, space, top, first), reads_back(with_space(m, words, pools, space), top),
            ), step(
                stores_word(with_space(m, words, pools, space), v, 0, 24, top, Count(nonneg(elements)), trans(
                    put_other(m, pools, words * 16 + 8, 0, Count(nonneg(space) - nonneg(1)), v, 24, apart), size
                ), Refl()), step(
                    stores_word(
                        put(with_space(m, words, pools, space), At(v, 0), 24, word_cell(top)), pools, words * 16, 0, Address(At(v, 0)), word_cell(top),
                        trans(
                            put_other(with_space(m, words, pools, space), v, 0, 24, word_cell(top), pools, words * 16, turned(v, pools, apart)),
                            top_there(m, words, pools, space, top, first),
                        ), takes_any(top),
                    ), Refl()
                )
            )
        )
    ))


class HasHead[m: Memory, v: Nat](Data):
    pass


@dataclass(frozen=True)
class TheHead[m: Memory, v: Nat](HasHead[m, v]):
    flags: Flags
    head: Head[m, v, flags]


def has_head(m: Memory, v: Nat, c: Cell, count: Int, was: Eq[m.heap(v)(12), c], counted: Eq[m.heap(v)(0), Count(count)], flags: Eq[
    flagged(c), True
]) -> HasHead[m, v]:
    match c:
        case State(f):
            return TheHead(f, Heads(count, counted, cong(lambda c: as_flags(m, c), was), cong(lambda c: same_kind(c, State(f)), was)))
        case Zero():
            return TheHead(Bits(False, False, False, False, False, False, False), Heads(
                count, counted, cong(lambda c: as_flags(m, c), was),
                cong(lambda c: same_kind(c, State(Bits(False, False, False, False, False, False, False))), was),
            ))
        case _:
            return impossible(flags)


class GivenBack[w: World, h: Host, m: Memory, v: Nat](Data):
    pass


@dataclass(frozen=True)
class GivesBack[w: World, h: Host, m: Memory, v: Nat](GivenBack[w, h, m, v]):
    after: Memory
    ended: Eq[gives_back(w, h, m, v), Done(after, Tt())]
    others: Pi[Nat, lambda c: Pi[Nat, lambda o: Fn[Eq[c == v, False], Eq[after.heap(c)(o), m.heap(c)(o)]]]]


def goes_back(w: World, h: Host, m: Memory, v: Nat, count: Int, counted: Eq[m.heap(v)(0), Count(count)], flags: Eq[flagged(m.heap(v)(12)), True]) -> GivenBack[
    w, h, m, v
]:
    """The runtime takes the object, and no other block changes."""
    match has_head(m, v, m.heap(v)(12), count, Refl(), counted, flags):
        case TheHead(f, head):
            match frees(w, h, m, v, f, head):
                case Frees(after, ended, _, others, _, _):
                    return GivesBack(after, step(ended, Refl()), others)
