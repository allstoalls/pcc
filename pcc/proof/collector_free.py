"""The loop of ``_collect`` that ends the storage of the dead objects, on a batch of any length."""
from __future__ import annotations

from pcc.proof.collector_disposal_kind import deferred_kind

from dataclasses import dataclass

from pcc.proof.arithmetic import both, nat_eq_of_eq, nat_eq_refl, nat_eq_true
from pcc.proof.collector_batch import inside_array, length, next_size, past_array
from pcc.proof.collector_clear import Pays, drop, drop_append, joined, pays_first, pays_rest
from pcc.proof.collector_disposal_source import collect_free_loop1
from pcc.proof.collector_ground import first_or, last_or
from pcc.proof.collector_refinement import (
    and_left_false, both_false, branch, differ, look, missed, otherwise, reads_count, reads_flags, reads_ptr, step, stores_count,
    true_is_false,
)
from pcc.proof.collector_select import unmarked
from pcc.proof.collector_worklist import beside, usable, usable_present, usable_same, usable_takes
from pcc.proof.collector_yard import (
    Aside, Ending, Fence, NoClass, Objects, Slots, Slotted, Stand, Standing, Yard, ends_block, ends_slots, every, joins, kept_block, loose,
    poked, silences,
)
from pcc.proof.memory import (
    At, Bits, Cell, Count, Done, Fault, Flags, Link, Mem, Memory, Null, Out, Ptr, State, World, bind, cleared, dispose, flags_and, flags_zero,
    free, is_gone, is_null, item, load_i32, load_number, load_ptr, put, store,
)
from pcc.proof.prelude import And, Both, Cons, Empty, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Refl, Tt, Unit, absurd, cong, subst, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, linear, nonneg, suc


# -- the question of the source ----------------------------------------------

def ask_class(m: Memory, node: Ptr, f: Flags) -> Out[Bool]:
    return bind(load_ptr(m, node, 0), lambda m: lambda q: bind(load_number(m, q, 8), lambda m: lambda t: Done(m, not (deferred_kind(t))))) if flags_zero(
        flags_and(f, Bits(True, False, False, False, False, False, False))
    ) else Done(m, False)


def ask_mark(m: Memory, node: Ptr, q: Ptr) -> Out[Bool]:
    return bind(load_i32(m, node, 16), lambda m: lambda f: bind(ask_class(m, node, f), lambda m: lambda t: Done(m, t))) if not is_null(q) else Done(m, False)


def ask_free(m: Memory, node: Ptr) -> Out[Bool]:
    """Whether the source frees the object of the node."""
    return bind(load_ptr(m, node, 0), lambda m: lambda q: bind(ask_mark(m, node, q), lambda m: lambda t: Done(m, t))) if not is_null(node) else Done(
        m, False
    )


def ask_left(m: Memory, node: Ptr) -> Out[Bool]:
    """Whether the node still has an object."""
    return bind(load_ptr(m, node, 0), lambda m: lambda q: Done(m, not is_null(q))) if not is_null(node) else Done(m, False)


def class_read(m: Memory, n: Nat, u: Nat, k: Int, owner: Eq[load_ptr(m, At(n, 0), 0), Done(m, At(u, 0))], tag: Eq[m.heap(u)(8), Count(k)]) -> Eq[
    bind(load_ptr(m, At(n, 0), 0), lambda m: lambda q: bind(load_number(m, q, 8), lambda m: lambda t: Done(m, not (deferred_kind(t))))),
    Done(m, not (deferred_kind(k))),
]:
    return step(owner, step(reads_count(m, At(u, 0), 8, k, tag), Refl()))


def class_asked(m: Memory, n: Nat, u: Nat, f: Flags, k: Int, owner: Eq[load_ptr(m, At(n, 0), 0), Done(m, At(u, 0))], tag: Eq[
    m.heap(u)(8), Count(k)
]) -> Eq[ask_class(m, At(n, 0), f), Done(m, unmarked(f) and not (deferred_kind(k)))]:
    match look(unmarked(f)):
        case Inl(yes):
            return trans(branch(yes, class_read(m, n, u, k, owner, tag)), cong(lambda b: Done(m, b and not (deferred_kind(k))), sym(yes)))
        case Inr(no):
            return trans(otherwise(no, Refl()), cong(lambda b: Done(m, b and not (deferred_kind(k))), sym(no)))


def mark_asked(
    m: Memory, n: Nat, u: Nat, f: Flags, k: Int, owner: Eq[load_ptr(m, At(n, 0), 0), Done(m, At(u, 0))], state: Eq[m.heap(n)(16), State(f)],
    tag: Eq[m.heap(u)(8), Count(k)],
) -> Eq[ask_mark(m, At(n, 0), At(u, 0)), Done(m, unmarked(f) and not (deferred_kind(k)))]:
    return step(reads_flags(m, At(n, 0), 16, f, state), step(class_asked(m, n, u, f, k, owner, tag), Refl()))


def free_asked(
    m: Memory, n: Nat, u: Nat, f: Flags, k: Int, owner: Eq[load_ptr(m, At(n, 0), 0), Done(m, At(u, 0))], state: Eq[m.heap(n)(16), State(f)],
    tag: Eq[m.heap(u)(8), Count(k)],
) -> Eq[ask_free(m, At(n, 0)), Done(m, unmarked(f) and not (deferred_kind(k)))]:
    return step(owner, step(mark_asked(m, n, u, f, k, owner, state, tag), Refl()))


def free_empty(m: Memory, n: Nat, owner: Eq[load_ptr(m, At(n, 0), 0), Done(m, Null())]) -> Eq[ask_free(m, At(n, 0)), Done(m, False)]:
    return step(owner, Refl())


def left_asked(m: Memory, n: Nat, q: Ptr, owner: Eq[load_ptr(m, At(n, 0), 0), Done(m, q)]) -> Eq[ask_left(m, At(n, 0)), Done(m, not is_null(q))]:
    return step(owner, Refl())


# -- what the loop does with one node ----------------------------------------

def again(fuel: Nat, w: World, i: Int, count: Int, desk: Ptr, bag: Ptr, m: Memory, c: Int, n: Int) -> Out[And[Int, Int]]:
    return collect_free_loop1(fuel, w, m, i + nonneg(1), count, desk, c, bag, n)


def frees(fuel: Nat, w: World, m: Memory, node: Ptr, i: Int, count: Int, desk: Ptr, c: Int, bag: Ptr, n: Int) -> Out[And[Int, Int]]:
    return bind(load_ptr(m, node, 0), lambda m: lambda obj: bind(store(m, obj, 0, Count(nonneg(0))), lambda m: lambda _: bind(
        store(m, item(desk, c * nonneg(8)), 0, Link(node)), lambda m: lambda _: bind(
            dispose(w, m, obj), lambda m: lambda _: again(fuel, w, i, count, desk, bag, m, c + nonneg(1), n)
        )
    )))


def leaves(m: Memory, node: Ptr, bag: Ptr, n: Int) -> Out[Int]:
    return bind(load_ptr(m, node, 0), lambda m: lambda q: bind(
        store(m, item(bag, n * nonneg(8)), 0, Link(q)), lambda m: lambda _: Done(m, n + nonneg(1))
    ))


def turn(fuel: Nat, w: World, m: Memory, node: Ptr, i: Int, count: Int, desk: Ptr, c: Int, bag: Ptr, n: Int) -> Out[And[Int, Int]]:
    return bind(ask_free(m, node), lambda m: lambda t: frees(fuel, w, m, node, i, count, desk, c, bag, n) if t else bind(
        ask_left(m, node), lambda m: lambda t: bind(leaves(m, node, bag, n) if t else Done(m, n), lambda m: lambda n: again(
            fuel, w, i, count, desk, bag, m, c, n
        ))
    ))


def turns(
    fuel: Nat, w: World, m: Memory, node: Ptr, i: Nat, count: Nat, desk: Ptr, c: Int, bag: Ptr, n: Int, more: Eq[i < count, True],
    word: Eq[load_ptr(m, item(desk, nonneg(i) * nonneg(8)), 0), Done(m, node)], end: Out[And[Int, Int]],
    runs: Eq[turn(fuel, w, m, node, nonneg(i), nonneg(count), desk, c, bag, n), end],
) -> Eq[collect_free_loop1(suc(fuel), w, m, nonneg(i), nonneg(count), desk, c, bag, n), end]:
    return branch(more, step(word, runs))


# -- words that the loop leaves alone ----------------------------------------

def object_only(y: Yard, off: Fn[Nat, Bool], b: Nat, objects: Objects(y, off), no: Eq[y.s.thing(b), False]) -> Eq[off(b), False]:
    match look(off(b)):
        case Inr(stays):
            return stays
        case Inl(yes):
            return absurd(true_is_false(y.s.thing(b), objects(b)(yes), no))


def firm(
    y: Yard, off: Fn[Nat, Bool], quiet: Fn[Nat, Bool], counts: Fn[Nat, Nat], m: Memory, b: Nat, o: Nat, new: Cell,
    standing: Standing[y, off, quiet, counts, m], alive: Eq[off(b), False],
    apart: Eq[(y.s.thing(b) and o == 0) or (b == y.desk or b == y.bag), False], word: Eq[y.s.base.heap(b)(o), new],
) -> Eq[m.heap(b)(o), new]:
    match standing:
        case Stand(_, same, _, _, _):
            return trans(same(b)(o)(both_false(off(b), (y.s.thing(b) and o == 0) or (b == y.desk or b == y.bag), alive, apart)), word)


def same_index(start: Nat, i: Nat, j: Nat, e: Eq[start + i * 8, start + j * 8]) -> Eq[i, j]:
    return linear(e)


def spot_apart(start: Nat, i: Nat, j: Nat, no: Eq[i == j, False]) -> Eq[start + i * 8 == start + j * 8, False]:
    return differ(start + i * 8, start + j * 8, lambda e: true_is_false(i == j, nat_eq_of_eq(i, j, same_index(start, i, j, e)), no))


def below_itself(i: Nat, j: Nat, e: Eq[i < j, True], same: Eq[i, j]) -> Empty:
    return linear(e, same)


def below_not(i: Nat, j: Nat, e: Eq[i < j, True]) -> Eq[i == j, False]:
    return differ(i, j, lambda same: below_itself(i, j, e, same))


def above_itself(i: Nat, j: Nat, e: Eq[suc(i) <= j, True], same: Eq[j, i]) -> Empty:
    return linear(e, same)


def above_not(i: Nat, j: Nat, e: Eq[suc(i) <= j, True]) -> Eq[j == i, False]:
    return differ(j, i, lambda same: above_itself(i, j, e, same))


def weaker(i: Nat, j: Nat, e: Eq[suc(i) <= j, True]) -> Eq[i <= j, True]:
    return linear(e)


def rises(i: Nat, j: Nat, e: Eq[i < j, True]) -> Eq[i < suc(j), True]:
    return linear(e)


def Upper(b: Nat, start: Nat, c: Nat, base: Memory, m: Memory) -> Type:
    """The array has its words from index ``c`` on."""
    return Pi[Nat, lambda j: Fn[Eq[c <= j, True], Eq[m.heap(b)(start + j * 8), base.heap(b)(start + j * 8)]]]


def Under(b: Nat, start: Nat, c: Nat, m: Memory, after: Memory) -> Type:
    """The array keeps its words before index ``c``."""
    return Pi[Nat, lambda j: Fn[Eq[j < c, True], Eq[after.heap(b)(start + j * 8), m.heap(b)(start + j * 8)]]]


def Room(b: Nat, start: Nat, total: Nat, m: Memory) -> Type:
    """The array has a place for a pointer at each index."""
    return Pi[Nat, lambda j: Fn[Eq[j < total, True], Eq[usable(m.heap(b)(start + j * 8)), True]]]


class Named[m: Memory, b: Nat, start: Nat, c: Nat, blocks: List[Nat]](Data):
    """The array names the ``blocks`` in order, from index ``c`` on."""


@dataclass(frozen=True)
class NamedEnd[m: Memory, b: Nat, start: Nat, c: Nat](Named[m, b, start, c, Nil()]):
    pass


@dataclass(frozen=True)
class NamedNext[m: Memory, b: Nat, start: Nat, c: Nat, x: Nat, rest: List[Nat]](Named[m, b, start, c, Cons(x, rest)]):
    word: Eq[m.heap(b)(start + c * 8), Link(At(x, 0))]
    more: Named[m, b, start, suc(c), rest]


# -- one object is freed -----------------------------------------------------

def Elsewhere(y: Yard, start: Nat, c: Nat, m: Memory, after: Memory) -> Type:
    """Outside the objects only one word of the node array changes."""
    return Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[
        Eq[y.s.thing(b), False], Eq[o == start + c * 8 and b == y.desk, False], Eq[after.heap(b)(o), m.heap(b)(o)],
    ]]]


class Ended[y: Yard, off: Fn[Nat, Bool], counts: Fn[Nat, Nat], start: Nat, c: Nat, n: Nat, m: Memory, last: Memory, out: Out[Unit]](Data):
    """``last`` is the memory in which the object ends, ``m`` the memory before its turn."""


@dataclass(frozen=True)
class Ends[y: Yard, off: Fn[Nat, Bool], counts: Fn[Nat, Nat], start: Nat, c: Nat, n: Nat, m: Memory, last: Memory, out: Out[Unit]](
    Ended[y, off, counts, start, c, n, m, last, out]
):
    after: Memory
    ended: Eq[out, Done(after, Tt())]
    standing: Standing[y, off, off, counts, after]
    written: Eq[after.heap(y.desk)(start + c * 8), Link(At(n, 0))]
    aside: Elsewhere(y, start, c, m, after)


def not_block(y: Yard, b: Nat, u: Nat, thing: Eq[y.s.thing(u), True], no: Eq[y.s.thing(b), False]) -> Eq[b == u, False]:
    return differ(b, u, lambda same: true_is_false(y.s.thing(u), thing, trans(sym(cong(lambda x: y.s.thing(x), same)), no)))


def put_same(m: Memory, b: Nat, o: Nat, new: Cell) -> Eq[put(m, At(b, o), 0, new).heap(b)(o), new]:
    return branch(nat_eq_refl(o), branch(nat_eq_refl(b), Refl()))


def other_word(ours: Bool, here: Bool, new: Cell, old: Cell, no: Eq[ours and here, False]) -> Eq[(new if here else old) if ours else old, old]:
    match ours, here:
        case (True, True):
            return absurd(true_is_false(True, Refl(), no))
        case (True, False):
            return Refl()
        case (False, _):
            return Refl()


def put_other(m: Memory, b0: Nat, o0: Nat, new: Cell, b: Nat, o: Nat, no: Eq[o == o0 and b == b0, False]) -> Eq[
    put(m, At(b0, o0), 0, new).heap(b)(o), m.heap(b)(o)
]:
    return other_word(o == o0, b == b0, new, m.heap(b)(o), no)


def and_no(a: Bool, b: Bool, no: Eq[b, False]) -> Eq[a and b, False]:
    match a:
        case True:
            return no
        case False:
            return Refl()


def frees_block(m: Memory, u: Nat, zero: Eq[m.heap(u)(0), Count(nonneg(0))]) -> Eq[
    free(m, At(u, 0)), Done(Mem(cleared(m.heap, u), m.globals, m.next), Tt())
]:
    return otherwise(cong(lambda c: is_gone(c), zero), Refl())


def desk_loose(y: Yard, off: Fn[Nat, Bool], o: Nat) -> Eq[loose(y, off, y.desk, o), True]:
    return last_or(off(y.desk), (y.s.thing(y.desk) and o == 0) or (y.desk == y.desk or y.desk == y.bag), last_or(
        y.s.thing(y.desk) and o == 0, y.desk == y.desk or y.desk == y.bag, first_or(y.desk == y.desk, y.desk == y.bag, nat_eq_refl(y.desk))
    ))


def bag_loose(y: Yard, off: Fn[Nat, Bool], o: Nat) -> Eq[loose(y, off, y.bag, o), True]:
    return last_or(off(y.bag), (y.s.thing(y.bag) and o == 0) or (y.bag == y.desk or y.bag == y.bag), last_or(
        y.s.thing(y.bag) and o == 0, y.bag == y.desk or y.bag == y.bag, last_or(y.bag == y.desk, y.bag == y.bag, nat_eq_refl(y.bag))
    ))


def writes_array(
    y: Yard, off: Fn[Nat, Bool], quiet: Fn[Nat, Bool], counts: Fn[Nat, Nat], m: Memory, b: Nat, o: Nat, x: Nat,
    hit: Eq[loose(y, off, b, o), True], no: Eq[y.s.thing(b), False], objects: Objects(y, off),
    standing: Standing[y, off, quiet, counts, m],
) -> Standing[y, off, quiet, counts, put(m, At(b, o), 0, Link(At(x, 0)))]:
    match standing:
        case Stand(counted, same, ended, names, next):
            return poked(
                y, off, quiet, quiet, counts, counts, m, b, o, Link(At(x, 0)), hit, object_only(y, off, b, objects, no),
                Stand(counted, same, ended, names, next),
                lambda v: lambda t: lambda q: trans(put_other(
                    m, b, o, Link(At(x, 0)), v, 0, and_no(0 == o, v == b, differ(v, b, lambda e: true_is_false(
                        y.s.thing(v), t, trans(cong(lambda z: y.s.thing(z), e), no)
                    )))
                ), counted(v)(t)(q)),
            )


def frees_one(
    y: Yard, off: Fn[Nat, Bool], counts: Fn[Nat, Nat], m: Memory, start: Nat, c: Nat, n: Nat, u: Nat, kids: List[Nat],
    standing: Standing[y, off, off, counts, m], objects: Objects(y, off), classes: NoClass(y, off), alive: Eq[off(u), False],
    thing: Eq[y.s.thing(u), True], plain: Eq[deferred_kind(y.kind(u)), False], no_desk: Eq[y.s.thing(y.desk), False],
    ending: Ending[y, u, y.s.w.slots_of(At(u, 0)), kids], pays: Pays(lambda v: every(v), counts, kids),
) -> Ended[
    y, joins(off, u), drop(lambda v: every(v), counts, kids), start, c, n, m,
    put(put(m, At(u, 0), 0, Count(nonneg(0))), At(y.desk, start + c * 8), 0, Link(At(n, 0))),
    dispose(y.s.w, put(put(m, At(u, 0), 0, Count(nonneg(0))), At(y.desk, start + c * 8), 0, Link(At(n, 0))), At(u, 0)),
]:
    match ends_slots(
        y, off, u, counts, put(put(m, At(u, 0), 0, Count(nonneg(0))), At(y.desk, start + c * 8), 0, Link(At(n, 0))),
        y.s.w.slots_of(At(u, 0)), kids, objects, classes, alive, plain,
        writes_array(
            y, off, joins(off, u), counts, put(m, At(u, 0), 0, Count(nonneg(0))), y.desk, start + c * 8, n, desk_loose(y, off, start + c * 8),
            no_desk, objects, silences(y, off, counts, m, u, thing, alive, standing),
        ),
        trans(
            put_other(
                put(m, At(u, 0), 0, Count(nonneg(0))), y.desk, start + c * 8, Link(At(n, 0)), u, 0,
                and_no(0 == start + c * 8, u == y.desk, differ(u, y.desk, lambda e: true_is_false(
                    y.s.thing(u), thing, trans(cong(lambda z: y.s.thing(z), e), no_desk)
                ))),
            ),
            put_same(m, u, 0, Count(nonneg(0))),
        ),
        ending, pays,
    ):
        case Slots(after, ended, last, zero, aside):
            return Ends(
                Mem(cleared(after.heap, u), after.globals, after.next), step(ended, frees_block(after, u, zero)),
                ends_block(y, off, drop(lambda v: every(v), counts, kids), after, u, last),
                trans(kept_block(y.desk == u, after.heap(y.desk)(start + c * 8), not_block(y, y.desk, u, thing, no_desk)), trans(
                    aside(y.desk)(start + c * 8)(no_desk),
                    put_same(put(m, At(u, 0), 0, Count(nonneg(0))), y.desk, start + c * 8, Link(At(n, 0))),
                )),
                lambda b: lambda o: lambda e: lambda far: trans(kept_block(b == u, after.heap(b)(o), not_block(y, b, u, thing, e)), trans(
                    aside(b)(o)(e), trans(
                        put_other(put(m, At(u, 0), 0, Count(nonneg(0))), y.desk, start + c * 8, Link(At(n, 0)), b, o, far),
                        put_other(m, u, 0, Count(nonneg(0)), b, o, and_no(o == 0, b == u, not_block(y, b, u, thing, e))),
                    ),
                )),
            )


# -- the whole batch ---------------------------------------------------------

class Entered[y: Yard, start: Nat, g: Fn[Nat, Flags], i: Nat, u: Nat](Data):
    """The entry at index ``i``: a node with its object."""


@dataclass(frozen=True)
class Entry[y: Yard, start: Nat, g: Fn[Nat, Flags], i: Nat, u: Nat](Entered[y, start, g, i, u]):
    word: Eq[y.s.base.heap(y.desk)(start + i * 8), Link(At(y.s.k.node(u), 0))]
    owner: Eq[y.s.base.heap(y.s.k.node(u))(0), Link(At(u, 0))]
    state: Eq[y.s.base.heap(y.s.k.node(u))(16), State(g(u))]
    tag: Eq[y.s.base.heap(u)(8), Count(y.kind(u))]
    node: Eq[y.s.thing(y.s.k.node(u)), False]
    away: Eq[y.s.k.node(u) == y.desk or y.s.k.node(u) == y.bag, False]
    thing: Eq[y.s.thing(u), True]
    out: Eq[u == y.desk or u == y.bag, False]


class Trip[
    y: Yard, start: Nat, g: Fn[Nat, Flags], off: Fn[Nat, Bool], i: Nat, items: List[Maybe[Nat]], nodes: List[Nat], left: List[Nat],
    kids: List[Nat], end: Fn[Nat, Bool],
](Data):
    """The batch from index ``i`` on.

    ``nodes`` belong to the objects that the loop frees, ``left`` are the
    objects that it keeps, and ``kids`` the classes that lose a count.
    """


@dataclass(frozen=True)
class TripEnd[y: Yard, start: Nat, g: Fn[Nat, Flags], off: Fn[Nat, Bool], i: Nat](
    Trip[y, start, g, off, i, Nil(), Nil(), Nil(), Nil(), off]
):
    pass


@dataclass(frozen=True)
class TripBlank[
    y: Yard, start: Nat, g: Fn[Nat, Flags], off: Fn[Nat, Bool], i: Nat, rest: List[Maybe[Nat]], nodes: List[Nat], left: List[Nat],
    kids: List[Nat], end: Fn[Nat, Bool],
](Trip[y, start, g, off, i, Cons(Nothing(), rest), nodes, left, kids, end]):
    word: Eq[y.s.base.heap(y.desk)(start + i * 8), Link(Null())]
    more: Trip[y, start, g, off, suc(i), rest, nodes, left, kids, end]


@dataclass(frozen=True)
class TripGone[
    y: Yard, start: Nat, g: Fn[Nat, Flags], off: Fn[Nat, Bool], i: Nat, rest: List[Maybe[Nat]], nodes: List[Nat], left: List[Nat],
    kids: List[Nat], end: Fn[Nat, Bool],
](Trip[y, start, g, off, i, Cons(Nothing(), rest), nodes, left, kids, end]):
    """A node whose object is gone."""
    n: Nat
    word: Eq[y.s.base.heap(y.desk)(start + i * 8), Link(At(n, 0))]
    empty: Eq[y.s.base.heap(n)(0), Link(Null())]
    node: Eq[y.s.thing(n), False]
    away: Eq[n == y.desk or n == y.bag, False]
    more: Trip[y, start, g, off, suc(i), rest, nodes, left, kids, end]


@dataclass(frozen=True)
class TripLeft[
    y: Yard, start: Nat, g: Fn[Nat, Flags], off: Fn[Nat, Bool], i: Nat, u: Nat, rest: List[Maybe[Nat]], nodes: List[Nat], left: List[Nat],
    kids: List[Nat], end: Fn[Nat, Bool],
](Trip[y, start, g, off, i, Cons(Just(u), rest), nodes, Cons(u, left), kids, end]):
    """A marked object, or a class."""
    entry: Entered[y, start, g, i, u]
    stays: Eq[unmarked(g(u)) and not (deferred_kind(y.kind(u))), False]
    fresh: Eq[off(u), False]
    more: Trip[y, start, g, off, suc(i), rest, nodes, left, kids, end]


@dataclass(frozen=True)
class TripFreed[
    y: Yard, start: Nat, g: Fn[Nat, Flags], off: Fn[Nat, Bool], i: Nat, u: Nat, rest: List[Maybe[Nat]], nodes: List[Nat], left: List[Nat],
    kids: List[Nat], end: Fn[Nat, Bool],
](Trip[y, start, g, off, i, Cons(Just(u), rest), Cons(y.s.k.node(u), nodes), left, kids, end]):
    own: List[Nat]
    others: List[Nat]
    split: Eq[kids, joined(own, others)]
    entry: Entered[y, start, g, i, u]
    goes: Eq[unmarked(g(u)) and not (deferred_kind(y.kind(u))), True]
    plain: Eq[deferred_kind(y.kind(u)), False]
    fresh: Eq[off(u), False]
    ending: Ending[y, u, y.s.w.slots_of(At(u, 0)), own]
    more: Trip[y, start, g, joins(off, u), suc(i), rest, nodes, left, others, end]


def ahead(c: Nat, xs: List[Nat]) -> Nat:
    """The index after ``xs`` were written from ``c`` on."""
    match xs:
        case Nil():
            return c
        case Cons(_, rest):
            return ahead(suc(c), rest)


class Swept[
    y: Yard, off: Fn[Nat, Bool], counts: Fn[Nat, Nat], start: Nat, top: Nat, c: Nat, n: Nat, nodes: List[Nat], left: List[Nat], m: Memory,
    out: Out[And[Int, Int]],
](Data):
    pass


@dataclass(frozen=True)
class Sweeps[
    y: Yard, off: Fn[Nat, Bool], counts: Fn[Nat, Nat], start: Nat, top: Nat, c: Nat, n: Nat, nodes: List[Nat], left: List[Nat], m: Memory,
    out: Out[And[Int, Int]],
](Swept[y, off, counts, start, top, c, n, nodes, left, m, out]):
    after: Memory
    ended: Eq[out, Done(after, Both(nonneg(ahead(c, nodes)), nonneg(ahead(n, left))))]
    standing: Standing[y, off, off, counts, after]
    under_desk: Under(y.desk, start, c, m, after)
    under_bag: Under(y.bag, top, n, m, after)
    freed: Named[after, y.desk, start, c, nodes]
    held: Named[after, y.bag, top, n, left]


def sweeps_first(
    y: Yard, off: Fn[Nat, Bool], counts: Fn[Nat, Nat], start: Nat, top: Nat, c: Nat, n: Nat, nodes: List[Nat], left: List[Nat], m: Memory,
    out: Out[And[Int, Int]], rest: Out[And[Int, Int]], runs: Eq[out, rest], more: Swept[y, off, counts, start, top, c, n, nodes, left, m, rest],
) -> Swept[y, off, counts, start, top, c, n, nodes, left, m, out]:
    """An entry without an object."""
    match runs:
        case Refl():
            return more


def sweeps_left(
    y: Yard, off: Fn[Nat, Bool], counts: Fn[Nat, Nat], start: Nat, top: Nat, c: Nat, n: Nat, u: Nat, nodes: List[Nat], left: List[Nat],
    m: Memory, out: Out[And[Int, Int]], rest: Out[And[Int, Int]], runs: Eq[out, rest], apart: Eq[y.desk == y.bag, False],
    more: Swept[y, off, counts, start, top, c, suc(n), nodes, left, put(m, At(y.bag, top + n * 8), 0, Link(At(u, 0))), rest],
) -> Swept[y, off, counts, start, top, c, n, nodes, Cons(u, left), m, out]:
    match runs, more:
        case (Refl(), Sweeps(after, ended, standing, under_desk, under_bag, freed, held)):
            return Sweeps(
                after, ended, standing,
                lambda j: lambda e: trans(under_desk(j)(e), put_other(
                    m, y.bag, top + n * 8, Link(At(u, 0)), y.desk, start + j * 8, and_no(start + j * 8 == top + n * 8, y.desk == y.bag, apart)
                )),
                lambda j: lambda e: trans(under_bag(j)(rises(j, n, e)), put_other(
                    m, y.bag, top + n * 8, Link(At(u, 0)), y.bag, top + j * 8,
                    and_left_false(top + j * 8 == top + n * 8, y.bag == y.bag, spot_apart(top, j, n, below_not(j, n, e))),
                )),
                freed, NamedNext(trans(under_bag(n)(linear()), put_same(m, y.bag, top + n * 8, Link(At(u, 0)))), held),
            )


def sweeps_freed(
    y: Yard, off: Fn[Nat, Bool], counts: Fn[Nat, Nat], start: Nat, top: Nat, c: Nat, n: Nat, x: Nat, nodes: List[Nat], left: List[Nat],
    m: Memory, middle: Memory, out: Out[And[Int, Int]], rest: Out[And[Int, Int]], runs: Eq[out, rest], no_desk: Eq[y.s.thing(y.desk), False],
    no_bag: Eq[y.s.thing(y.bag), False], apart: Eq[y.bag == y.desk, False], written: Eq[middle.heap(y.desk)(start + c * 8), Link(At(x, 0))],
    aside: Elsewhere(y, start, c, m, middle), more: Swept[y, off, counts, start, top, suc(c), n, nodes, left, middle, rest],
) -> Swept[y, off, counts, start, top, c, n, Cons(x, nodes), left, m, out]:
    match runs, more:
        case (Refl(), Sweeps(after, ended, standing, under_desk, under_bag, freed, held)):
            return Sweeps(
                after, ended, standing,
                lambda j: lambda e: trans(under_desk(j)(rises(j, c, e)), aside(y.desk)(start + j * 8)(no_desk)(
                    and_left_false(start + j * 8 == start + c * 8, y.desk == y.desk, spot_apart(start, j, c, below_not(j, c, e)))
                )),
                lambda j: lambda e: trans(under_bag(j)(e), aside(y.bag)(top + j * 8)(no_bag)(
                    and_no(top + j * 8 == start + c * 8, y.bag == y.desk, apart)
                )),
                NamedNext(trans(under_desk(c)(linear()), written), freed), held,
            )


def stores_link(m: Memory, b: Nat, o: Nat, x: Nat, room: Eq[usable(m.heap(b)(o)), True]) -> Eq[
    store(m, At(b, o), 0, Link(At(x, 0))), Done(put(m, At(b, o), 0, Link(At(x, 0))), Tt())
]:
    return branch(usable_takes(m.heap(b)(o), x, room), Refl())


def counts_out(
    y: Yard, off: Fn[Nat, Bool], counts: Fn[Nat, Nat], m: Memory, u: Nat, standing: Standing[y, off, off, counts, m],
    thing: Eq[y.s.thing(u), True], alive: Eq[off(u), False],
) -> Eq[store(m, At(u, 0), 0, Count(nonneg(0))), Done(put(m, At(u, 0), 0, Count(nonneg(0))), Tt())]:
    match standing:
        case Stand(counted, _, _, _, _):
            return stores_count(m, At(u, 0), 0, nonneg(counts(u)), nonneg(0), counted(u)(thing)(alive))


def frees_run(
    fuel: Nat, w: World, m: Memory, x: Nat, u: Nat, i: Nat, count: Nat, desk: Nat, start: Nat, c: Nat, bag: Ptr, n: Nat, after: Memory,
    owner: Eq[load_ptr(m, At(x, 0), 0), Done(m, At(u, 0))],
    zero: Eq[store(m, At(u, 0), 0, Count(nonneg(0))), Done(put(m, At(u, 0), 0, Count(nonneg(0))), Tt())],
    room: Eq[usable(put(m, At(u, 0), 0, Count(nonneg(0))).heap(desk)(start + c * 8)), True],
    ends: Eq[
        dispose(w, put(put(m, At(u, 0), 0, Count(nonneg(0))), At(desk, start + c * 8), 0, Link(At(x, 0))), At(u, 0)), Done(after, Tt()),
    ],
) -> Eq[
    frees(fuel, w, m, At(x, 0), nonneg(i), nonneg(count), At(desk, start), nonneg(c), bag, nonneg(n)),
    collect_free_loop1(fuel, w, after, nonneg(suc(i)), nonneg(count), At(desk, start), nonneg(suc(c)), bag, nonneg(n)),
]:
    return step(owner, step(zero, step(
        stores_link(put(m, At(u, 0), 0, Count(nonneg(0))), desk, start + c * 8, x, room), step(ends, Refl())
    )))


def freed_turn(
    fuel: Nat, w: World, m: Memory, node: Ptr, i: Int, count: Int, desk: Ptr, c: Int, bag: Ptr, n: Int, b: Bool, end: Out[And[Int, Int]],
    asked: Eq[ask_free(m, node), Done(m, b)], yes: Eq[b, True], runs: Eq[frees(fuel, w, m, node, i, count, desk, c, bag, n), end],
) -> Eq[turn(fuel, w, m, node, i, count, desk, c, bag, n), end]:
    match yes:
        case Refl():
            return step(asked, runs)


def left_turn(
    fuel: Nat, w: World, m: Memory, x: Nat, u: Nat, i: Nat, count: Nat, desk: Ptr, c: Nat, bag: Nat, top: Nat, n: Nat, b: Bool,
    asked: Eq[ask_free(m, At(x, 0)), Done(m, b)], no: Eq[b, False], owner: Eq[load_ptr(m, At(x, 0), 0), Done(m, At(u, 0))],
    room: Eq[usable(m.heap(bag)(top + n * 8)), True],
) -> Eq[
    turn(fuel, w, m, At(x, 0), nonneg(i), nonneg(count), desk, nonneg(c), At(bag, top), nonneg(n)),
    collect_free_loop1(
        fuel, w, put(m, At(bag, top + n * 8), 0, Link(At(u, 0))), nonneg(suc(i)), nonneg(count), desk, nonneg(c), At(bag, top), nonneg(suc(n))
    ),
]:
    match no:
        case Refl():
            return step(asked, step(left_asked(m, x, At(u, 0), owner), step(
                step(owner, step(stores_link(m, bag, top + n * 8, u, room), Refl())), Refl()
            )))


def gone_turn(
    fuel: Nat, w: World, m: Memory, x: Nat, i: Nat, count: Nat, desk: Ptr, c: Int, bag: Ptr, n: Int,
    owner: Eq[load_ptr(m, At(x, 0), 0), Done(m, Null())],
) -> Eq[turn(fuel, w, m, At(x, 0), nonneg(i), nonneg(count), desk, c, bag, n), collect_free_loop1(
    fuel, w, m, nonneg(suc(i)), nonneg(count), desk, c, bag, n
)]:
    return step(free_empty(m, x, owner), step(left_asked(m, x, Null(), owner), Refl()))


def raised_low(i: Nat, c: Nat, e: Eq[c <= i, True]) -> Eq[c <= suc(i), True]:
    return linear(e)


def low_inside(i: Nat, c: Nat, total: Nat, e: Eq[c <= i, True], f: Eq[i < total, True]) -> Eq[c < total, True]:
    return linear(e, f)


def joined_has(a: Bool, b: Bool, x: Bool, end: Bool, first: Fn[Eq[a, True], Eq[x, end]], second: Fn[Eq[b, True], Eq[x, end]], e: Eq[
    a or b, True
]) -> Eq[x, end]:
    match look(a), look(b):
        case (Inl(yes), _):
            return first(yes)
        case (_, Inl(yes)):
            return second(yes)
        case (Inr(no), Inr(other)):
            return absurd(true_is_false(a or b, e, both_false(a, b, no, other)))


def entry_words(
    y: Yard, off: Fn[Nat, Bool], counts: Fn[Nat, Nat], m: Memory, start: Nat, g: Fn[Nat, Flags], i: Nat, u: Nat,
    standing: Standing[y, off, off, counts, m], objects: Objects(y, off), fresh: Eq[off(u), False], entry: Entered[y, start, g, i, u],
) -> And[
    Eq[load_ptr(m, At(y.s.k.node(u), 0), 0), Done(m, At(u, 0))],
    And[Eq[m.heap(y.s.k.node(u))(16), State(g(u))], Eq[m.heap(u)(8), Count(y.kind(u))]],
]:
    """What the loop reads about the entry is still there."""
    match entry:
        case Entry(_, owner, state, tag, node, away, _, out):
            return Both(
                reads_ptr(m, At(y.s.k.node(u), 0), 0, At(u, 0), firm(
                    y, off, off, counts, m, y.s.k.node(u), 0, Link(At(u, 0)), standing, object_only(y, off, y.s.k.node(u), objects, node),
                    both_false(
                        y.s.thing(y.s.k.node(u)) and 0 == 0, y.s.k.node(u) == y.desk or y.s.k.node(u) == y.bag,
                        and_left_false(y.s.thing(y.s.k.node(u)), 0 == 0, node), away,
                    ), owner,
                )),
                Both(
                    firm(
                        y, off, off, counts, m, y.s.k.node(u), 16, State(g(u)), standing, object_only(y, off, y.s.k.node(u), objects, node),
                        both_false(
                            y.s.thing(y.s.k.node(u)) and 16 == 0, y.s.k.node(u) == y.desk or y.s.k.node(u) == y.bag,
                            and_left_false(y.s.thing(y.s.k.node(u)), 16 == 0, node), away,
                        ), state,
                    ),
                    firm(
                        y, off, off, counts, m, u, 8, Count(y.kind(u)), standing, fresh,
                        both_false(y.s.thing(u) and 8 == 0, u == y.desk or u == y.bag, and_no(y.s.thing(u), 8 == 0, Refl()), out), tag,
                    ),
                ),
            )


def entry_word[y: Yard, start: Nat, g: Fn[Nat, Flags], i: Nat, u: Nat](entry: Entered[y, start, g, i, u]) -> Eq[
    y.s.base.heap(y.desk)(start + i * 8), Link(At(y.s.k.node(u), 0))
]:
    match entry:
        case Entry(word, _, _, _, _, _, _, _):
            return word


def entry_thing[y: Yard, start: Nat, g: Fn[Nat, Flags], i: Nat, u: Nat](entry: Entered[y, start, g, i, u]) -> Eq[y.s.thing(u), True]:
    match entry:
        case Entry(_, _, _, _, _, _, thing, _):
            return thing


def flipped(a: Nat, b: Nat, no: Eq[a == b, False]) -> Eq[b == a, False]:
    return differ(b, a, lambda e: true_is_false(a == b, nat_eq_of_eq(a, b, sym(e)), no))


def joins_objects(y: Yard, off: Fn[Nat, Bool], u: Nat, objects: Objects(y, off), thing: Eq[y.s.thing(u), True]) -> Objects(y, joins(off, u)):
    return lambda v: lambda e: joined_has(off(v), v == u, y.s.thing(v), True, objects(v), lambda same: trans(
        cong(lambda x: y.s.thing(x), nat_eq_true(v, u, same)), thing
    ), e)


def joins_plain(y: Yard, off: Fn[Nat, Bool], u: Nat, classes: NoClass(y, off), plain: Eq[deferred_kind(y.kind(u)), False]) -> NoClass(
    y, joins(off, u)
):
    return lambda v: lambda e: joined_has(off(v), v == u, deferred_kind(y.kind(v)), False, classes(v), lambda same: trans(
        cong(lambda x: deferred_kind(y.kind(x)), nat_eq_true(v, u, same)), plain
    ), e)


def both_up(i: Nat, c: Nat, e: Eq[c <= i, True]) -> Eq[suc(c) <= suc(i), True]:
    return linear(e)


def sweeps_paid(
    y: Yard, off: Fn[Nat, Bool], counts: Fn[Nat, Nat], own: List[Nat], others: List[Nat], start: Nat, top: Nat, c: Nat, n: Nat,
    nodes: List[Nat], left: List[Nat], m: Memory, out: Out[And[Int, Int]],
    more: Swept[y, off, drop(lambda v: every(v), drop(lambda v: every(v), counts, own), others), start, top, c, n, nodes, left, m, out],
) -> Swept[y, off, drop(lambda v: every(v), counts, joined(own, others)), start, top, c, n, nodes, left, m, out]:
    return subst(
        lambda f: Swept[y, off, f, start, top, c, n, nodes, left, m, out], sym(drop_append(lambda v: every(v), counts, own, others)), more
    )


def frees_batch(
    y: Yard, start: Nat, top: Nat, g: Fn[Nat, Flags], off: Fn[Nat, Bool], end: Fn[Nat, Bool], counts: Fn[Nat, Nat], m: Memory, i: Nat,
    total: Nat, c: Nat, n: Nat, items: List[Maybe[Nat]], nodes: List[Nat], left: List[Nat], kids: List[Nat], spare: Nat,
    standing: Standing[y, off, off, counts, m], upper: Upper(y.desk, start, c, y.s.base, m), bag_upper: Upper(y.bag, top, n, y.s.base, m),
    objects: Objects(y, off), classes: NoClass(y, off), room: Room(y.desk, start, total, y.s.base), space: Room(y.bag, top, total, y.s.base),
    no_desk: Eq[y.s.thing(y.desk), False], no_bag: Eq[y.s.thing(y.bag), False], apart: Eq[y.desk == y.bag, False],
    trip: Trip[y, start, g, off, i, items, nodes, left, kids, end], pays: Pays(lambda v: every(v), counts, kids),
    size: Eq[total, i + length(items)], low: Eq[c <= i, True], bag_low: Eq[n <= i, True],
) -> Swept[
    y, end, drop(lambda v: every(v), counts, kids), start, top, c, n, nodes, left, m,
    collect_free_loop1(
        spare + suc(length(items)), y.s.w, m, nonneg(i), nonneg(total), At(y.desk, start), nonneg(c), At(y.bag, top), nonneg(n)
    ),
]:
    """Each unmarked object that is no class is freed once. The others are named in the second array."""
    match items, trip:
        case (Nil(), TripEnd()):
            return Sweeps(
                m, otherwise(past_array(i, total, size), Refl()), standing, lambda j: lambda e: Refl(), lambda j: lambda e: Refl(),
                NamedEnd(), NamedEnd(),
            )
        case (Cons(Nothing(), rest), TripBlank(word, more)):
            return sweeps_first(
                y, end, drop(lambda v: every(v), counts, kids), start, top, c, n, nodes, left, m,
                collect_free_loop1(
                    spare + suc(length(Cons(Nothing(), rest))), y.s.w, m, nonneg(i), nonneg(total), At(y.desk, start), nonneg(c),
                    At(y.bag, top), nonneg(n),
                ),
                collect_free_loop1(
                    spare + suc(length(rest)), y.s.w, m, nonneg(suc(i)), nonneg(total), At(y.desk, start), nonneg(c), At(y.bag, top), nonneg(n)
                ),
                turns(
                    spare + suc(length(rest)), y.s.w, m, Null(), i, total, At(y.desk, start), nonneg(c), At(y.bag, top), nonneg(n),
                    inside_array(i, total, length(rest), size),
                    reads_ptr(m, At(y.desk, start + i * 8), 0, Null(), trans(upper(i)(low), word)),
                    collect_free_loop1(
                        spare + suc(length(rest)), y.s.w, m, nonneg(suc(i)), nonneg(total), At(y.desk, start), nonneg(c), At(y.bag, top),
                        nonneg(n),
                    ),
                    Refl(),
                ),
                frees_batch(
                    y, start, top, g, off, end, counts, m, suc(i), total, c, n, rest, nodes, left, kids, spare, standing, upper, bag_upper,
                    objects, classes, room, space, no_desk, no_bag, apart, more, pays, next_size(i, total, length(rest), size),
                    raised_low(i, c, low), raised_low(i, n, bag_low),
                ),
            )
        case (Cons(Nothing(), rest), TripGone(x, word, empty, node, away, more)):
            return sweeps_first(
                y, end, drop(lambda v: every(v), counts, kids), start, top, c, n, nodes, left, m,
                collect_free_loop1(
                    spare + suc(length(Cons(Nothing(), rest))), y.s.w, m, nonneg(i), nonneg(total), At(y.desk, start), nonneg(c),
                    At(y.bag, top), nonneg(n),
                ),
                collect_free_loop1(
                    spare + suc(length(rest)), y.s.w, m, nonneg(suc(i)), nonneg(total), At(y.desk, start), nonneg(c), At(y.bag, top), nonneg(n)
                ),
                turns(
                    spare + suc(length(rest)), y.s.w, m, At(x, 0), i, total, At(y.desk, start), nonneg(c), At(y.bag, top), nonneg(n),
                    inside_array(i, total, length(rest), size),
                    reads_ptr(m, At(y.desk, start + i * 8), 0, At(x, 0), trans(upper(i)(low), word)),
                    collect_free_loop1(
                        spare + suc(length(rest)), y.s.w, m, nonneg(suc(i)), nonneg(total), At(y.desk, start), nonneg(c), At(y.bag, top),
                        nonneg(n),
                    ),
                    gone_turn(
                        spare + suc(length(rest)), y.s.w, m, x, i, total, At(y.desk, start), nonneg(c), At(y.bag, top), nonneg(n),
                        reads_ptr(m, At(x, 0), 0, Null(), firm(
                            y, off, off, counts, m, x, 0, Link(Null()), standing, object_only(y, off, x, objects, node), both_false(
                                y.s.thing(x) and 0 == 0, x == y.desk or x == y.bag, and_left_false(y.s.thing(x), 0 == 0, node), away
                            ), empty,
                        )),
                    ),
                ),
                frees_batch(
                    y, start, top, g, off, end, counts, m, suc(i), total, c, n, rest, nodes, left, kids, spare, standing, upper, bag_upper,
                    objects, classes, room, space, no_desk, no_bag, apart, more, pays, next_size(i, total, length(rest), size),
                    raised_low(i, c, low), raised_low(i, n, bag_low),
                ),
            )
        case (Cons(Just(u), rest), TripLeft(entry, stays, fresh, more)):
            match left:
                case Cons(_, others):
                    match entry_words(y, off, counts, m, start, g, i, u, standing, objects, fresh, entry):
                        case Both(owner, Both(state, tag)):
                            return sweeps_left(
                                y, end, drop(lambda v: every(v), counts, kids), start, top, c, n, u, nodes, others, m,
                                collect_free_loop1(
                                    spare + suc(length(Cons(Just(u), rest))), y.s.w, m, nonneg(i), nonneg(total), At(y.desk, start), nonneg(c),
                                    At(y.bag, top), nonneg(n),
                                ),
                                collect_free_loop1(
                                    spare + suc(length(rest)), y.s.w, put(m, At(y.bag, top + n * 8), 0, Link(At(u, 0))), nonneg(suc(i)),
                                    nonneg(total), At(y.desk, start), nonneg(c), At(y.bag, top), nonneg(suc(n)),
                                ),
                                turns(
                                    spare + suc(length(rest)), y.s.w, m, At(y.s.k.node(u), 0), i, total, At(y.desk, start), nonneg(c),
                                    At(y.bag, top), nonneg(n), inside_array(i, total, length(rest), size),
                                    reads_ptr(m, At(y.desk, start + i * 8), 0, At(y.s.k.node(u), 0), trans(upper(i)(low), entry_word(entry))),
                                    collect_free_loop1(
                                        spare + suc(length(rest)), y.s.w, put(m, At(y.bag, top + n * 8), 0, Link(At(u, 0))), nonneg(suc(i)),
                                        nonneg(total), At(y.desk, start), nonneg(c), At(y.bag, top), nonneg(suc(n)),
                                    ),
                                    left_turn(
                                        spare + suc(length(rest)), y.s.w, m, y.s.k.node(u), u, i, total, At(y.desk, start), c, y.bag, top, n,
                                        unmarked(g(u)) and not (deferred_kind(y.kind(u))),
                                        free_asked(m, y.s.k.node(u), u, g(u), y.kind(u), owner, state, tag), stays, owner,
                                        usable_same(
                                            m.heap(y.bag)(top + n * 8), y.s.base.heap(y.bag)(top + n * 8), bag_upper(n)(linear()),
                                            space(n)(low_inside(i, n, total, bag_low, inside_array(i, total, length(rest), size))),
                                        ),
                                    ),
                                ),
                                apart,
                                frees_batch(
                                    y, start, top, g, off, end, counts, put(m, At(y.bag, top + n * 8), 0, Link(At(u, 0))), suc(i), total, c,
                                    suc(n), rest, nodes, others, kids, spare,
                                    writes_array(
                                        y, off, off, counts, m, y.bag, top + n * 8, u, bag_loose(y, off, top + n * 8), no_bag, objects, standing
                                    ),
                                    lambda j: lambda e: trans(put_other(
                                        m, y.bag, top + n * 8, Link(At(u, 0)), y.desk, start + j * 8,
                                        and_no(start + j * 8 == top + n * 8, y.desk == y.bag, apart),
                                    ), upper(j)(e)),
                                    lambda j: lambda e: trans(put_other(
                                        m, y.bag, top + n * 8, Link(At(u, 0)), y.bag, top + j * 8,
                                        and_left_false(top + j * 8 == top + n * 8, y.bag == y.bag, spot_apart(top, j, n, above_not(n, j, e))),
                                    ), bag_upper(j)(weaker(n, j, e))),
                                    objects, classes, room, space, no_desk, no_bag, apart, more, pays, next_size(i, total, length(rest), size),
                                    raised_low(i, c, low), both_up(i, n, bag_low),
                                ),
                            )
        case (Cons(Just(u), rest), TripFreed(own, others, split, entry, goes, plain, fresh, ending, more)):
            match nodes, split:
                case (Cons(_, later), Refl()):
                    match entry_words(y, off, counts, m, start, g, i, u, standing, objects, fresh, entry), frees_one(
                        y, off, counts, m, start, c, y.s.k.node(u), u, own, standing, objects, classes, fresh, entry_thing(entry), plain, no_desk,
                        ending, pays_first(lambda v: every(v), counts, own, others, pays),
                    ):
                        case (Both(owner, Both(state, tag)), Ends(after, ended, last, written, aside)):
                            return sweeps_paid(
                                y, end, counts, own, others, start, top, c, n, Cons(y.s.k.node(u), later), left, m,
                                collect_free_loop1(
                                    spare + suc(length(Cons(Just(u), rest))), y.s.w, m, nonneg(i), nonneg(total), At(y.desk, start), nonneg(c),
                                    At(y.bag, top), nonneg(n),
                                ),
                                sweeps_freed(
                                    y, end, drop(lambda v: every(v), drop(lambda v: every(v), counts, own), others), start, top, c, n,
                                    y.s.k.node(u), later, left, m, after,
                                    collect_free_loop1(
                                        spare + suc(length(Cons(Just(u), rest))), y.s.w, m, nonneg(i), nonneg(total), At(y.desk, start),
                                        nonneg(c), At(y.bag, top), nonneg(n),
                                    ),
                                    collect_free_loop1(
                                        spare + suc(length(rest)), y.s.w, after, nonneg(suc(i)), nonneg(total), At(y.desk, start),
                                        nonneg(suc(c)), At(y.bag, top), nonneg(n),
                                    ),
                                    turns(
                                        spare + suc(length(rest)), y.s.w, m, At(y.s.k.node(u), 0), i, total, At(y.desk, start), nonneg(c),
                                        At(y.bag, top), nonneg(n), inside_array(i, total, length(rest), size),
                                        reads_ptr(
                                            m, At(y.desk, start + i * 8), 0, At(y.s.k.node(u), 0), trans(upper(i)(low), entry_word(entry))
                                        ),
                                        collect_free_loop1(
                                            spare + suc(length(rest)), y.s.w, after, nonneg(suc(i)), nonneg(total), At(y.desk, start),
                                            nonneg(suc(c)), At(y.bag, top), nonneg(n),
                                        ),
                                        freed_turn(
                                            spare + suc(length(rest)), y.s.w, m, At(y.s.k.node(u), 0), nonneg(i), nonneg(total), At(y.desk, start),
                                            nonneg(c), At(y.bag, top), nonneg(n), unmarked(g(u)) and not (deferred_kind(y.kind(u))),
                                            collect_free_loop1(
                                                spare + suc(length(rest)), y.s.w, after, nonneg(suc(i)), nonneg(total), At(y.desk, start),
                                                nonneg(suc(c)), At(y.bag, top), nonneg(n),
                                            ),
                                            free_asked(m, y.s.k.node(u), u, g(u), y.kind(u), owner, state, tag), goes,
                                            frees_run(
                                                spare + suc(length(rest)), y.s.w, m, y.s.k.node(u), u, i, total, y.desk, start, c, At(y.bag, top), n,
                                                after, owner, counts_out(y, off, counts, m, u, standing, entry_thing(entry), fresh),
                                                usable_same(
                                                    put(m, At(u, 0), 0, Count(nonneg(0))).heap(y.desk)(start + c * 8),
                                                    y.s.base.heap(y.desk)(start + c * 8),
                                                    trans(put_other(m, u, 0, Count(nonneg(0)), y.desk, start + c * 8, and_no(
                                                        start + c * 8 == 0, y.desk == u, not_block(y, y.desk, u, entry_thing(entry), no_desk)
                                                    )), upper(c)(linear())),
                                                    room(c)(low_inside(i, c, total, low, inside_array(i, total, length(rest), size))),
                                                ),
                                                ended,
                                            ),
                                        ),
                                    ),
                                    no_desk, no_bag, flipped(y.desk, y.bag, apart), written, aside,
                                    frees_batch(
                                        y, start, top, g, joins(off, u), end, drop(lambda v: every(v), counts, own), after, suc(i), total, suc(c),
                                        n, rest, later, left, others, spare, last,
                                        lambda j: lambda e: trans(aside(y.desk)(start + j * 8)(no_desk)(and_left_false(
                                            start + j * 8 == start + c * 8, y.desk == y.desk, spot_apart(start, j, c, above_not(c, j, e))
                                        )), upper(j)(weaker(c, j, e))),
                                        lambda j: lambda e: trans(aside(y.bag)(top + j * 8)(no_bag)(and_no(
                                            top + j * 8 == start + c * 8, y.bag == y.desk, flipped(y.desk, y.bag, apart)
                                        )), bag_upper(j)(e)),
                                        joins_objects(y, off, u, objects, entry_thing(entry)), joins_plain(y, off, u, classes, plain), room,
                                        space, no_desk, no_bag, apart, more, pays_rest(lambda v: every(v), counts, own, others, pays),
                                        next_size(i, total, length(rest), size), both_up(i, c, low), raised_low(i, n, bag_low),
                                    ),
                                ),
                            )
