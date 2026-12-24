"""The runtime moves references without counting them, and every count stays exact.

``take_moves_the_reference`` runs the source of ``_set_take_entry_locked`` on
any memory: the table's reference to the key becomes the caller's.
``give_moves_the_reference`` runs the source of ``_sorted_key_moved``: the
reference of a root slot becomes one of the list's. Both say which memory is
left, that no count of an object was written, and that the heap which that
memory shows is ``Sound`` again, with one owner more or one owner less. By
``named_is_live`` everything reachable then still has its storage.

``Take`` and ``Give`` in ``heap_safety`` are the same two steps between any
moves of other threads and of the collector. That each is one step is what the
runtime provides: the set's table lock, or a list that only this sort has. A
stop for the collector cannot come between either, because the translation of
these functions reaches no call that could wait.

A ``Spot`` is a place in memory where an object stores a reference. The places
of a list are those below its length, and the caller's root slots are none.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.candidate_revalidation import counted
from pcc.proof.collection import Edge, First, Later, Member, Ref, into, look, tally
from pcc.proof.collector_groups import from_zero, same_cell
from pcc.proof.collector_refinement import (
    branch, differ, otherwise, reads_count, reads_ptr, step, stored, stores_count, true_is_false,
)
from pcc.proof.heap_safety import (
    Acquire, Good, Heap, Link as Store, Run, Sound, State, Stop, Then, acquire_good, edge_to_owner, give_good, link_good, lowered, perform,
    raised, raised_owned, run_good, tally_swap,
)
from pcc.proof.memory import (
    At, Cell, Count, Done, Global, Link, Memory, Null, Out, Ptr, World, bind, cell, is_null, item, load_i64, load_ptr, poke, put, same_kind,
    store,
)
from pcc.proof.prelude import (
    And, Both, Cons, Empty, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Or, Refl, Tt, Unit, absurd, cong, subst, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, impossible, linear, nonneg, suc
from pcc.proof.transfer_source import set_call_bump_version, set_take_entry_locked, sorted_key_moved
from pcc.proof.world_stop import suc_not_self


# -- the references that a memory shows --------------------------------------

class Place(Data):
    pass


@dataclass(frozen=True)
class Spot(Place):
    """``owner`` keeps a reference in ``block`` at ``offset``."""
    owner: Nat
    block: Nat
    offset: Nat


def named(c: Cell) -> Maybe[Nat]:
    """The object that a word refers to. Null, a small integer and the dummy of a set are none."""
    match c:
        case Link(At(v, _)):
            return Just(v)
        case _:
            return Nothing()


def with_reference(owner: Nat, target: Maybe[Nat], rest: List[Edge]) -> List[Edge]:
    match target:
        case Just(v):
            return Cons(Ref(owner, v), rest)
        case Nothing():
            return rest


def edges_of(m: Memory, places: List[Place]) -> List[Edge]:
    match places:
        case Nil():
            return Nil()
        case Cons(Spot(owner, block, offset), rest):
            return with_reference(owner, named(m.heap(block)(offset)), edges_of(m, rest))


def is_spot(b: Nat, o: Nat, block: Nat, offset: Nat) -> Bool:
    return b == block and o == offset


def absent(places: List[Place], b: Nat, o: Nat) -> Bool:
    match places:
        case Nil():
            return True
        case Cons(Spot(_, block, offset), rest):
            return not is_spot(block, offset, b, o) and absent(rest, b, o)


class Once[places: List[Place], owner: Nat, b: Nat, o: Nat](Data):
    """The place is listed one time."""


@dataclass(frozen=True)
class Here[rest: List[Place], owner: Nat, b: Nat, o: Nat](Once[Cons(Spot(owner, b, o), rest), owner, b, o]):
    others: Eq[absent(rest, b, o), True]


@dataclass(frozen=True)
class There[rest: List[Place], owner: Nat, b: Nat, o: Nat, first: Nat, block: Nat, offset: Nat](
    Once[Cons(Spot(first, block, offset), rest), owner, b, o]
):
    other: Eq[is_spot(block, offset, b, o), False]
    below: Once[rest, owner, b, o]


def Elsewhere(before: Memory, after: Memory, b: Nat, o: Nat) -> Type:
    """Every place but one refers to what it did."""
    return Pi[Nat, lambda x: Pi[Nat, lambda y: Fn[
        Eq[is_spot(x, y, b, o), False], Eq[named(after.heap(x)(y)), named(before.heap(x)(y))]
    ]]]


# -- a list of places after one of them changed ------------------------------

def not_true(a: Bool, e: Eq[not a, True]) -> Eq[a, False]:
    match a:
        case False:
            return Refl()
        case True:
            return impossible(e)


def first_of(a: Bool, b: Bool, e: Eq[a and b, True]) -> Eq[a, True]:
    match a:
        case True:
            return Refl()
        case False:
            return impossible(e)


def second_of(a: Bool, b: Bool, e: Eq[a and b, True]) -> Eq[b, True]:
    match a:
        case True:
            return e
        case False:
            return impossible(e)


def one_more(owner: Nat, a: Maybe[Nat], b: Maybe[Nat], s: List[Edge], t: List[Edge], e: Eq[a, b], f: Eq[s, t]) -> Eq[
    with_reference(owner, a, s), with_reference(owner, b, t)
]:
    match e, f:
        case (Refl(), Refl()):
            return Refl()


def edges_same(
    before: Memory, after: Memory, places: List[Place], b: Nat, o: Nat, elsewhere: Elsewhere(before, after, b, o),
    none: Eq[absent(places, b, o), True],
) -> Eq[edges_of(after, places), edges_of(before, places)]:
    match places:
        case Nil():
            return Refl()
        case Cons(Spot(owner, block, offset), rest):
            return one_more(
                owner, named(after.heap(block)(offset)), named(before.heap(block)(offset)), edges_of(after, rest), edges_of(before, rest),
                elsewhere(block)(offset)(not_true(
                    is_spot(block, offset, b, o), first_of(not is_spot(block, offset, b, o), absent(rest, b, o), none)
                )),
                edges_same(before, after, rest, b, o, elsewhere, second_of(not is_spot(block, offset, b, o), absent(rest, b, o), none)),
            )


def into_more(owner: Nat, target: Maybe[Nat], s: List[Edge], t: List[Edge], k: Nat, x: Nat, e: Eq[
    into(s, x), tally(k == x, into(t, x))
]) -> Eq[into(with_reference(owner, target, s), x), tally(k == x, into(with_reference(owner, target, t), x))]:
    match target:
        case Nothing():
            return e
        case Just(v):
            return tally_swap(v == x, k == x, into(s, x), into(t, x), e)


def emptied_place(owner: Nat, was: Maybe[Nat], now: Maybe[Nat], s: List[Edge], t: List[Edge], k: Nat, x: Nat, e: Eq[was, Just(k)], f: Eq[
    now, Nothing()
], same: Eq[t, s]) -> Eq[into(with_reference(owner, was, s), x), tally(k == x, into(with_reference(owner, now, t), x))]:
    match e, f, same:
        case (Refl(), Refl(), Refl()):
            return Refl()


def one_reference_less(
    before: Memory, after: Memory, places: List[Place], s: Nat, b: Nat, o: Nat, k: Nat, x: Nat, elsewhere: Elsewhere(before, after, b, o),
    was: Eq[named(before.heap(b)(o)), Just(k)], now: Eq[named(after.heap(b)(o)), Nothing()], once: Once[places, s, b, o],
) -> Eq[into(edges_of(before, places), x), tally(k == x, into(edges_of(after, places), x))]:
    match places, once:
        case (Cons(Spot(owner, block, offset), rest), Here(others)):
            return emptied_place(
                s, named(before.heap(b)(o)), named(after.heap(b)(o)), edges_of(before, rest), edges_of(after, rest), k, x, was, now,
                edges_same(before, after, rest, b, o, elsewhere, others),
            )
        case (Cons(Spot(owner, block, offset), rest), There(other, below)):
            return trans(
                into_more(
                    owner, named(before.heap(block)(offset)), edges_of(before, rest), edges_of(after, rest), k, x,
                    one_reference_less(before, after, rest, s, b, o, k, x, elsewhere, was, now, below),
                ),
                cong(
                    lambda r: tally(k == x, into(with_reference(owner, r, edges_of(after, rest)), x)),
                    sym(elsewhere(block)(offset)(other)),
                ),
            )


def member_more(owner: Nat, a: Maybe[Nat], b: Maybe[Nat], s: List[Edge], t: List[Edge], edge: Edge, same: Eq[a, b], keep: Fn[
    Member[edge, s], Member[edge, t]
], m: Member[edge, with_reference(owner, a, s)]) -> Member[edge, with_reference(owner, b, t)]:
    match same:
        case Refl():
            match a:
                case Nothing():
                    return keep(m)
                case Just(v):
                    match m:
                        case First():
                            return First()
                        case Later(below):
                            return Later(keep(below))


def member_wider(owner: Nat, now: Maybe[Nat], was: Maybe[Nat], s: List[Edge], t: List[Edge], edge: Edge, k: Nat, e: Eq[was, Just(k)], f: Eq[
    now, Nothing()
], same: Eq[s, t], m: Member[edge, with_reference(owner, now, s)]) -> Member[edge, with_reference(owner, was, t)]:
    match e, f, same:
        case (Refl(), Refl(), Refl()):
            return Later(m)


def was_there(
    before: Memory, after: Memory, places: List[Place], s: Nat, b: Nat, o: Nat, k: Nat, edge: Edge, elsewhere: Elsewhere(before, after, b, o),
    was: Eq[named(before.heap(b)(o)), Just(k)], now: Eq[named(after.heap(b)(o)), Nothing()], once: Once[places, s, b, o],
    m: Member[edge, edges_of(after, places)],
) -> Member[edge, edges_of(before, places)]:
    match places, once:
        case (Cons(Spot(owner, block, offset), rest), Here(others)):
            return member_wider(
                s, named(after.heap(b)(o)), named(before.heap(b)(o)), edges_of(after, rest), edges_of(before, rest), edge, k, was, now,
                edges_same(before, after, rest, b, o, elsewhere, others), m,
            )
        case (Cons(Spot(owner, block, offset), rest), There(other, below)):
            return member_more(
                owner, named(after.heap(block)(offset)), named(before.heap(block)(offset)), edges_of(after, rest), edges_of(before, rest), edge,
                elsewhere(block)(offset)(other),
                lambda q: was_there(before, after, rest, s, b, o, k, edge, elsewhere, was, now, below, q), m,
            )


def holds_first(owner: Nat, was: Maybe[Nat], rest: List[Edge], k: Nat, e: Eq[was, Just(k)]) -> Member[
    Ref(owner, k), with_reference(owner, was, rest)
]:
    match e:
        case Refl():
            return First()


def holds_later(owner: Nat, other: Maybe[Nat], rest: List[Edge], edge: Edge, m: Member[edge, rest]) -> Member[
    edge, with_reference(owner, other, rest)
]:
    match other:
        case Nothing():
            return m
        case Just(_):
            return Later(m)


def the_reference(m: Memory, places: List[Place], s: Nat, b: Nat, o: Nat, k: Nat, was: Eq[named(m.heap(b)(o)), Just(k)], once: Once[
    places, s, b, o
]) -> Member[Ref(s, k), edges_of(m, places)]:
    match places, once:
        case (Cons(Spot(owner, block, offset), rest), Here(others)):
            return holds_first(s, named(m.heap(b)(o)), edges_of(m, rest), k, was)
        case (Cons(Spot(owner, block, offset), rest), There(other, below)):
            return holds_later(
                owner, named(m.heap(block)(offset)), edges_of(m, rest), Ref(s, k), the_reference(m, rest, s, b, o, k, was, below)
            )


# -- one store ---------------------------------------------------------------

def at(b: Nat, n: Nat) -> Eq[item(At(b, 0), nonneg(n)), At(b, n)]:
    return cong(lambda o: At(b, o), from_zero(n))


def stores_link(m: Memory, p: Ptr, o: Nat, new: Ptr, e: Eq[same_kind(cell(m, p, o), Link(new)), True]) -> Eq[
    store(m, p, o, Link(new)), Done(put(m, p, o, Link(new)), Tt())
]:
    return branch(e, Refl())


def link_over_link(c: Cell, old: Ptr, new: Ptr, e: Eq[c, Link(old)]) -> Eq[same_kind(c, Link(new)), True]:
    return cong(lambda c: same_kind(c, Link(new)), e)


def over(here: Bool, spot: Bool, new: Cell, now: Cell, none: Eq[named(new), Nothing()], both: Fn[
    Eq[here, True], Fn[Eq[spot, True], Eq[named(now), Nothing()]]
]) -> Eq[named((new if here else now) if spot else now), named(now)]:
    """A word that refers to nothing, stored over another one."""
    match here, spot:
        case (True, True):
            return trans(none, sym(both(Refl())(Refl())))
        case (True, False):
            return Refl()
        case (False, True):
            return Refl()
        case (False, False):
            return Refl()


def word_at(m: Memory, b: Nat, o: Nat, x: Nat, y: Nat, c: Cell, e: Eq[m.heap(b)(o), c], p: Eq[x == b, True], q: Eq[y == o, True]) -> Eq[
    m.heap(x)(y), c
]:
    match nat_eq_true(x, b, p), nat_eq_true(y, o, q):
        case (Refl(), Refl()):
            return e


def count_over_count(m: Memory, b: Nat, o: Nat, old: Int, new: Int, e: Eq[m.heap(b)(o), Count(old)], x: Nat, y: Nat) -> Eq[
    named(poke(m.heap, b, o, Count(new))(x)(y)), named(m.heap(x)(y))
]:
    return over(
        x == b, y == o, Count(new), m.heap(x)(y), Refl(),
        lambda p: lambda q: cong(named, word_at(m, b, o, x, y, Count(old), e, p, q)),
    )


def not_both(a: Bool, b: Bool, e: Eq[a and b, False]) -> Or[Eq[a, False], Eq[b, False]]:
    match a:
        case True:
            return Inr(e)
        case False:
            return Inl(Refl())


def neither_left(a: Bool, b: Bool, e: Eq[a or b, False]) -> Eq[a, False]:
    match a:
        case False:
            return Refl()
        case True:
            return impossible(e)


def neither_right(a: Bool, b: Bool, e: Eq[a or b, False]) -> Eq[b, False]:
    match a:
        case False:
            return e
        case True:
            return impossible(e)


def other_block(x: Nat, b: Nat, y: Nat, o: Nat, new: Cell, old: Cell, e: Eq[x == b, False]) -> Eq[
    (new if x == b else old) if y == o else old, old
]:
    return same_cell(x == b, y == o, new, old, Inl(e))


def other_word(x: Nat, b: Nat, y: Nat, o: Nat, new: Cell, old: Cell, e: Eq[y == o, False]) -> Eq[
    (new if x == b else old) if y == o else old, old
]:
    return same_cell(x == b, y == o, new, old, Inr(e))


def written(c: Cell, old: Cell, b: Nat, o: Nat) -> Eq[(c if b == b else old) if o == o else old, c]:
    return branch(nat_eq_refl(o), branch(nat_eq_refl(b), Refl()))


# -- a set gives its key to the caller ---------------------------------------

def key_word(i: Nat) -> Nat:
    return i * 16 + 8


def without_key(m: Memory, e: Nat, i: Nat, dummy: Nat) -> Memory:
    return put(m, At(e, key_word(i)), 0, Link(Global(dummy)))


def one_fewer(m: Memory, s: Nat, e: Nat, i: Nat, dummy: Nat, size: Int) -> Memory:
    return put(without_key(m, e, i, dummy), At(s, 0), 16, Count(size - nonneg(1)))


def taken(m: Memory, s: Nat, e: Nat, c: Nat, i: Nat, dummy: Nat, size: Int, version: Int) -> Memory:
    return put(one_fewer(m, s, e, i, dummy, size), At(e, c * 16), 0, Count(version + nonneg(1)))


def clash(i: Nat, c: Nat, below: Eq[i < c, True], same: Eq[c * 16, i * 16 + 8]) -> Eq[suc(i * 16 + 8) <= i * 16 + 8, True]:
    return linear(below, same)


def version_apart(i: Nat, c: Nat, below: Eq[i < c, True]) -> Eq[c * 16 == key_word(i), False]:
    return differ(c * 16, key_word(i), lambda same: suc_not_self(key_word(i), clash(i, c, below, same)))


def bump(m: Memory, version: Ptr) -> Out[Unit]:
    return bind(load_i64(m, version, 0), lambda m: lambda old: bind(
        store(m, version, 0, Count(old + nonneg(1))), lambda m: lambda _: Done(m, Tt())
    ))


def take_at(m: Memory, s: Ptr, place: Ptr, version: Ptr) -> Out[Ptr]:
    """``_set_take_entry_locked`` with its two addresses computed."""
    return bind(load_ptr(m, place, 0), lambda m: lambda first: bind(Done(m, first), lambda m: lambda key: bind(
        load_ptr(m, Global(0), 0), lambda m: lambda dummy: bind(store(m, place, 0, Link(dummy)), lambda m: lambda _: bind(
            load_i64(m, s, 16), lambda m: lambda size: bind(store(m, s, 16, Count(size - nonneg(1))), lambda m: lambda _: bind(
                bump(m, version), lambda m: lambda _: Done(m, key)
            ))
        ))
    )))


def take_is(w: World, m: Memory, s: Ptr, e: Nat, c: Nat, i: Nat) -> Eq[
    set_take_entry_locked(w, m, s, At(e, 0), nonneg(c), nonneg(i)), take_at(m, s, At(e, key_word(i)), At(e, c * 16))
]:
    return trans(
        cong(lambda p: take_at(m, s, p, item(At(e, 0), nonneg(c * 16))), at(e, key_word(i))),
        cong(lambda q: take_at(m, s, At(e, key_word(i)), q), at(e, c * 16)),
    )


def size_now(m: Memory, s: Nat, e: Nat, i: Nat, dummy: Nat, size: Int, apart: Eq[s == e, False], sizes: Eq[
    m.heap(s)(16), Count(size)
]) -> Eq[without_key(m, e, i, dummy).heap(s)(16), Count(size)]:
    return trans(other_block(s, e, 16, key_word(i), Link(Global(dummy)), m.heap(s)(16), apart), sizes)


def version_now(
    m: Memory, s: Nat, e: Nat, c: Nat, i: Nat, dummy: Nat, size: Int, version: Int, below: Eq[i < c, True], apart: Eq[e == s, False],
    versions: Eq[m.heap(e)(c * 16), Count(version)],
) -> Eq[one_fewer(m, s, e, i, dummy, size).heap(e)(c * 16), Count(version)]:
    return trans(
        other_block(e, s, c * 16, 16, Count(size - nonneg(1)), without_key(m, e, i, dummy).heap(e)(c * 16), apart),
        trans(
            other_word(e, e, c * 16, key_word(i), Link(Global(dummy)), m.heap(e)(c * 16), version_apart(i, c, below)), versions
        ),
    )


def bump_runs(m: Memory, b: Nat, o: Nat, version: Int, e: Eq[cell(m, At(b, o), 0), Count(version)]) -> Eq[
    bump(m, At(b, o)), Done(put(m, At(b, o), 0, Count(version + nonneg(1))), Tt())
]:
    return step(reads_count(m, At(b, o), 0, version, e), step(
        stores_count(m, At(b, o), 0, version, version + nonneg(1), e), Refl()
    ))


def take_at_runs(
    m: Memory, s: Nat, e: Nat, c: Nat, i: Nat, k: Nat, dummy: Nat, size: Int, version: Int,
    below: Eq[i < c, True], apart: Eq[s == e, False], apart2: Eq[e == s, False],
    key: Eq[m.heap(e)(key_word(i)), Link(At(k, 0))], sentinel: Eq[m.globals(0), Link(Global(dummy))],
    sizes: Eq[m.heap(s)(16), Count(size)], versions: Eq[m.heap(e)(c * 16), Count(version)],
) -> Eq[
    take_at(m, At(s, 0), At(e, key_word(i)), At(e, c * 16)), Done(taken(m, s, e, c, i, dummy, size, version), At(k, 0))
]:
    return step(reads_ptr(m, At(e, key_word(i)), 0, At(k, 0), key), step(
        reads_ptr(m, Global(0), 0, Global(dummy), sentinel), step(
            stores_link(m, At(e, key_word(i)), 0, Global(dummy), link_over_link(m.heap(e)(key_word(i)), At(k, 0), Global(dummy), key)),
            step(
                reads_count(without_key(m, e, i, dummy), At(s, 0), 16, size, size_now(m, s, e, i, dummy, size, apart, sizes)), step(
                    stores_count(
                        without_key(m, e, i, dummy), At(s, 0), 16, size, size - nonneg(1), size_now(m, s, e, i, dummy, size, apart, sizes)
                    ),
                    step(
                        bump_runs(
                            one_fewer(m, s, e, i, dummy, size), e, c * 16, version,
                            version_now(m, s, e, c, i, dummy, size, version, below, apart2, versions),
                        ),
                        Refl(),
                    ),
                ),
            ),
        ),
    ))


def taken_elsewhere(
    m: Memory, s: Nat, e: Nat, c: Nat, i: Nat, dummy: Nat, size: Int, version: Int, below: Eq[i < c, True], apart: Eq[s == e, False],
    apart2: Eq[e == s, False], sizes: Eq[m.heap(s)(16), Count(size)], versions: Eq[m.heap(e)(c * 16), Count(version)],
) -> Elsewhere(m, taken(m, s, e, c, i, dummy, size, version), e, key_word(i)):
    return lambda x: lambda y: lambda no: trans(
        count_over_count(
            one_fewer(m, s, e, i, dummy, size), e, c * 16, version, version + nonneg(1),
            version_now(m, s, e, c, i, dummy, size, version, below, apart2, versions), x, y,
        ),
        trans(
            count_over_count(
                without_key(m, e, i, dummy), s, 16, size, size - nonneg(1), size_now(m, s, e, i, dummy, size, apart, sizes), x, y
            ),
            cong(named, same_cell(
                x == e, y == key_word(i), Link(Global(dummy)), m.heap(x)(y), not_both(x == e, y == key_word(i), no)
            )),
        ),
    )


def key_gone(
    m: Memory, s: Nat, e: Nat, c: Nat, i: Nat, dummy: Nat, size: Int, version: Int, below: Eq[i < c, True], apart: Eq[s == e, False],
    apart2: Eq[e == s, False], sizes: Eq[m.heap(s)(16), Count(size)], versions: Eq[m.heap(e)(c * 16), Count(version)],
) -> Eq[named(taken(m, s, e, c, i, dummy, size, version).heap(e)(key_word(i))), Nothing()]:
    return trans(
        count_over_count(
            one_fewer(m, s, e, i, dummy, size), e, c * 16, version, version + nonneg(1),
            version_now(m, s, e, c, i, dummy, size, version, below, apart2, versions), e, key_word(i),
        ),
        trans(
            count_over_count(
                without_key(m, e, i, dummy), s, 16, size, size - nonneg(1), size_now(m, s, e, i, dummy, size, apart, sizes), e, key_word(i)
            ),
            cong(named, written(Link(Global(dummy)), m.heap(e)(key_word(i)), e, key_word(i))),
        ),
    )


def reference_moved(
    before: Memory, after: Memory, places: List[Place], s: Nat, b: Nat, o: Nat, k: Nat, live: Fn[Nat, Bool], owners: Fn[Nat, Nat],
    counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool], elsewhere: Elsewhere(before, after, b, o),
    was: Eq[named(before.heap(b)(o)), Just(k)], now: Eq[named(after.heap(b)(o)), Nothing()], once: Once[places, s, b, o],
    good: Sound[State(live, owners, counts, held, rooted, edges_of(before, places))],
) -> Sound[State(live, raised(owners, k), counts, held, rooted, edges_of(after, places))]:
    match good:
        case Good(exact, sources, targets, owned, borrowed, holds):
            return Good(
                lambda x: edge_to_owner(
                    k == x, counts(x), owners(x), into(edges_of(before, places), x), into(edges_of(after, places), x), held(x), exact(x),
                    one_reference_less(before, after, places, s, b, o, k, x, elsewhere, was, now, once),
                ),
                lambda p: lambda q: lambda r: sources(p)(q)(
                    was_there(before, after, places, s, b, o, k, Ref(p, q), elsewhere, was, now, once, r)
                ),
                lambda p: lambda q: lambda r: targets(p)(q)(
                    was_there(before, after, places, s, b, o, k, Ref(p, q), elsewhere, was, now, once, r)
                ),
                lambda x: lambda some: raised_owned(
                    live, owners, k, x, targets(s)(k)(the_reference(before, places, s, b, o, k, was, once)), lambda e: owned(x)(e), some
                ),
                borrowed, holds,
            )


def Headers(before: Memory, after: Memory, other: Fn[Nat, Bool]) -> Type:
    """No object's count was written. The blocks that ``other`` names are arrays and slots without one."""
    return Pi[Nat, lambda x: Fn[Eq[other(x), False], Eq[after.heap(x)(0), before.heap(x)(0)]]]


class Taking[
    before: Memory, places: List[Place], e: Nat, k: Nat, live: Fn[Nat, Bool], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat],
    held: Fn[Nat, Bool], rooted: Fn[Nat, Bool], out: Out[Ptr],
](Data):
    """The run ends with the key, and with one owner of it more."""


@dataclass(frozen=True)
class Took[
    before: Memory, places: List[Place], e: Nat, k: Nat, live: Fn[Nat, Bool], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat],
    held: Fn[Nat, Bool], rooted: Fn[Nat, Bool], out: Out[Ptr],
](Taking[before, places, e, k, live, owners, counts, held, rooted, out]):
    after: Memory
    ends: Eq[out, Done(after, At(k, 0))]
    headers: Headers(before, after, lambda x: x == e)
    sound: Sound[State(live, raised(owners, k), counts, held, rooted, edges_of(after, places))]


def headers_after_take(m: Memory, s: Nat, e: Nat, c: Nat, i: Nat, dummy: Nat, size: Int, version: Int) -> Headers(
    m, taken(m, s, e, c, i, dummy, size, version), lambda x: x == e
):
    return lambda x: lambda other: trans(
        other_block(x, e, 0, c * 16, Count(version + nonneg(1)), one_fewer(m, s, e, i, dummy, size).heap(x)(0), other),
        trans(
            other_word(x, s, 0, 16, Count(size - nonneg(1)), without_key(m, e, i, dummy).heap(x)(0), Refl()),
            other_block(x, e, 0, key_word(i), Link(Global(dummy)), m.heap(x)(0), other),
        ),
    )


def take_moves_the_reference(
    w: World, m: Memory, places: List[Place], s: Nat, e: Nat, c: Nat, i: Nat, k: Nat, dummy: Nat, size: Int, version: Int,
    live: Fn[Nat, Bool], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool],
    below: Eq[i < c, True], apart: Eq[s == e, False], apart2: Eq[e == s, False],
    key: Eq[m.heap(e)(key_word(i)), Link(At(k, 0))], sentinel: Eq[m.globals(0), Link(Global(dummy))],
    sizes: Eq[m.heap(s)(16), Count(size)], versions: Eq[m.heap(e)(c * 16), Count(version)], once: Once[places, s, e, key_word(i)],
    good: Sound[State(live, owners, counts, held, rooted, edges_of(m, places))],
) -> Taking[
    m, places, e, k, live, owners, counts, held, rooted, set_take_entry_locked(w, m, At(s, 0), At(e, 0), nonneg(c), nonneg(i))
]:
    return Took(
        taken(m, s, e, c, i, dummy, size, version),
        trans(
            take_is(w, m, At(s, 0), e, c, i),
            take_at_runs(m, s, e, c, i, k, dummy, size, version, below, apart, apart2, key, sentinel, sizes, versions),
        ),
        headers_after_take(m, s, e, c, i, dummy, size, version),
        reference_moved(
            m, taken(m, s, e, c, i, dummy, size, version), places, s, e, key_word(i), k, live, owners, counts, held, rooted,
            taken_elsewhere(m, s, e, c, i, dummy, size, version, below, apart, apart2, sizes, versions),
            cong(named, key), key_gone(m, s, e, c, i, dummy, size, version, below, apart, apart2, sizes, versions), once, good,
        ),
    )


# -- a sort's key list takes a key -------------------------------------------

def filled(m: Memory, t: Nat, i: Nat, v: Nat) -> Memory:
    return put(m, At(t, i * 8), 0, Link(At(v, 0)))


def longer(m: Memory, l: Nat, t: Nat, i: Nat, v: Nat) -> Memory:
    return put(filled(m, t, i, v), At(l, 0), 16, Count(nonneg(i) + nonneg(1)))


def given_over(m: Memory, l: Nat, t: Nat, r: Nat, q: Nat, i: Nat, v: Nat) -> Memory:
    return put(longer(m, l, t, i, v), At(r, q), 0, Link(Null()))


def stores_key(m: Memory, t: Nat, i: Nat, v: Nat, room: Eq[same_kind(m.heap(t)(i * 8), Link(At(v, 0))), True]) -> Eq[
    store(m, item(At(t, 0), nonneg(i) * nonneg(8)), 0, Link(At(v, 0))), Done(filled(m, t, i, v), Tt())
]:
    return trans(
        cong(lambda p: store(m, p, 0, Link(At(v, 0))), at(t, i * 8)), stores_link(m, At(t, i * 8), 0, At(v, 0), room)
    )


def same_length(i: Nat) -> Eq[not (i == i), False]:
    return cong(lambda b: not b, nat_eq_refl(i))


def has_room(i: Nat, c: Nat, below: Eq[i < c, True]) -> Eq[c <= i, False]:
    return linear(below)


def length_now(m: Memory, l: Nat, t: Nat, i: Nat, v: Nat, apart: Eq[l == t, False], length: Eq[m.heap(l)(16), Count(nonneg(i))]) -> Eq[
    filled(m, t, i, v).heap(l)(16), Count(nonneg(i))
]:
    return trans(other_block(l, t, 16, i * 8, Link(At(v, 0)), m.heap(l)(16), apart), length)


def slot_now(m: Memory, l: Nat, t: Nat, r: Nat, q: Nat, i: Nat, v: Nat, apart: Eq[r == l, False], apart2: Eq[r == t, False], value: Eq[
    m.heap(r)(q), Link(At(v, 0))
]) -> Eq[longer(m, l, t, i, v).heap(r)(q), Link(At(v, 0))]:
    return trans(
        other_block(r, l, q, 16, Count(nonneg(i) + nonneg(1)), filled(m, t, i, v).heap(r)(q), apart),
        trans(other_block(r, t, q, i * 8, Link(At(v, 0)), m.heap(r)(q), apart2), value),
    )


def give_runs(
    w: World, m: Memory, l: Nat, t: Nat, r: Nat, q: Nat, i: Nat, c: Nat, v: Nat, below: Eq[i < c, True],
    list_apart: Eq[l == t, False], slot_apart: Eq[r == l, False], slot_apart2: Eq[r == t, False], value: Eq[m.heap(r)(q), Link(At(v, 0))],
    length: Eq[m.heap(l)(16), Count(nonneg(i))], capacity: Eq[m.heap(l)(24), Count(nonneg(c))], items: Eq[m.heap(l)(32), Link(At(t, 0))],
    room: Eq[same_kind(m.heap(t)(i * 8), Link(At(v, 0))), True],
) -> Eq[sorted_key_moved(w, m, At(l, 0), At(r, q), nonneg(i)), Done(given_over(m, l, t, r, q, i, v), nonneg(1))]:
    return step(reads_ptr(m, At(r, q), 0, At(v, 0), value), step(reads_count(m, At(l, 0), 16, nonneg(i), length), step(
        otherwise(same_length(i), step(reads_count(m, At(l, 0), 24, nonneg(c), capacity), Refl())), otherwise(has_room(i, c, below), step(
            reads_ptr(m, At(l, 0), 32, At(t, 0), items), step(stores_key(m, t, i, v, room), step(
                stores_count(
                    filled(m, t, i, v), At(l, 0), 16, nonneg(i), nonneg(i) + nonneg(1), length_now(m, l, t, i, v, list_apart, length)
                ),
                step(
                    stores_link(longer(m, l, t, i, v), At(r, q), 0, Null(), link_over_link(
                        longer(m, l, t, i, v).heap(r)(q), At(v, 0), Null(), slot_now(m, l, t, r, q, i, v, slot_apart, slot_apart2, value)
                    )),
                    Refl(),
                ),
            )),
        )),
    )))


def refuses_a_changed_list(
    w: World, m: Memory, l: Nat, r: Nat, q: Nat, i: Nat, n: Int, v: Nat, value: Eq[m.heap(r)(q), Link(At(v, 0))],
    length: Eq[m.heap(l)(16), Count(n)], other: Eq[n == nonneg(i), False],
) -> Eq[sorted_key_moved(w, m, At(l, 0), At(r, q), nonneg(i)), Done(m, nonneg(0))]:
    """Another length than the sort left there: nothing is done."""
    return step(reads_ptr(m, At(r, q), 0, At(v, 0), value), step(reads_count(m, At(l, 0), 16, n, length), step(
        branch(cong(lambda b: not b, other), Refl()), Refl()
    )))


def refuses_a_full_list(
    w: World, m: Memory, l: Nat, r: Nat, q: Nat, i: Nat, c: Int, v: Nat, value: Eq[m.heap(r)(q), Link(At(v, 0))],
    length: Eq[m.heap(l)(16), Count(nonneg(i))], capacity: Eq[m.heap(l)(24), Count(c)], full: Eq[c <= nonneg(i), True],
) -> Eq[sorted_key_moved(w, m, At(l, 0), At(r, q), nonneg(i)), Done(m, nonneg(0))]:
    return step(reads_ptr(m, At(r, q), 0, At(v, 0), value), step(reads_count(m, At(l, 0), 16, nonneg(i), length), step(
        otherwise(same_length(i), step(reads_count(m, At(l, 0), 24, c, capacity), Refl())), branch(full, Refl())
    )))


def key_stored(m: Memory, l: Nat, t: Nat, i: Nat, v: Nat, apart: Eq[l == t, False], length: Eq[m.heap(l)(16), Count(nonneg(i))]) -> Elsewhere(
    m, longer(m, l, t, i, v), t, i * 8
):
    return lambda x: lambda y: lambda no: trans(
        count_over_count(
            filled(m, t, i, v), l, 16, nonneg(i), nonneg(i) + nonneg(1), length_now(m, l, t, i, v, apart, length), x, y
        ),
        cong(named, same_cell(x == t, y == i * 8, Link(At(v, 0)), m.heap(x)(y), not_both(x == t, y == i * 8, no))),
    )


def slot_cleared(m: Memory, l: Nat, t: Nat, r: Nat, q: Nat, i: Nat, v: Nat) -> Elsewhere(
    longer(m, l, t, i, v), given_over(m, l, t, r, q, i, v), r, q
):
    return lambda x: lambda y: lambda no: cong(named, same_cell(
        x == r, y == q, Link(Null()), longer(m, l, t, i, v).heap(x)(y), not_both(x == r, y == q, no)
    ))


def key_in_list(m: Memory, l: Nat, t: Nat, r: Nat, q: Nat, i: Nat, v: Nat, apart: Eq[t == l, False], apart2: Eq[t == r, False]) -> Eq[
    given_over(m, l, t, r, q, i, v).heap(t)(i * 8), Link(At(v, 0))
]:
    return trans(
        other_block(t, r, i * 8, q, Link(Null()), longer(m, l, t, i, v).heap(t)(i * 8), apart2),
        trans(
            other_block(t, l, i * 8, 16, Count(nonneg(i) + nonneg(1)), filled(m, t, i, v).heap(t)(i * 8), apart),
            written(Link(At(v, 0)), m.heap(t)(i * 8), t, i * 8),
        ),
    )


def longer_list(
    m: Memory, places: List[Place], l: Nat, t: Nat, r: Nat, q: Nat, i: Nat, v: Nat, list_apart: Eq[l == t, False],
    items_apart: Eq[t == l, False], items_apart2: Eq[t == r, False], length: Eq[m.heap(l)(16), Count(nonneg(i))],
    unused: Eq[absent(places, t, i * 8), True], no_field: Eq[absent(places, r, q), True],
) -> Eq[Cons(Ref(l, v), edges_of(m, places)), edges_of(given_over(m, l, t, r, q, i, v), Cons(Spot(l, t, i * 8), places))]:
    return sym(one_more(
        l, named(given_over(m, l, t, r, q, i, v).heap(t)(i * 8)), Just(v), edges_of(given_over(m, l, t, r, q, i, v), places),
        edges_of(m, places), cong(named, key_in_list(m, l, t, r, q, i, v, items_apart, items_apart2)),
        trans(
            edges_same(
                longer(m, l, t, i, v), given_over(m, l, t, r, q, i, v), places, r, q, slot_cleared(m, l, t, r, q, i, v), no_field
            ),
            edges_same(m, longer(m, l, t, i, v), places, t, i * 8, key_stored(m, l, t, i, v, list_apart, length), unused),
        ),
    ))


def headers_after_give(m: Memory, l: Nat, t: Nat, r: Nat, q: Nat, i: Nat, v: Nat) -> Headers(
    m, given_over(m, l, t, r, q, i, v), lambda x: x == t or x == r
):
    return lambda x: lambda other: trans(
        other_block(x, r, 0, q, Link(Null()), longer(m, l, t, i, v).heap(x)(0), neither_right(x == t, x == r, other)),
        trans(
            other_word(x, l, 0, 16, Count(nonneg(i) + nonneg(1)), filled(m, t, i, v).heap(x)(0), Refl()),
            other_block(x, t, 0, i * 8, Link(At(v, 0)), m.heap(x)(0), neither_left(x == t, x == r, other)),
        ),
    )


class Giving[
    before: Memory, places: List[Place], l: Nat, t: Nat, r: Nat, q: Nat, i: Nat, v: Nat, live: Fn[Nat, Bool], owners: Fn[Nat, Nat],
    counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool], out: Out[Int],
](Data):
    """The run ends with the key as the list's last item, an empty slot, and one owner of the key less."""


@dataclass(frozen=True)
class Gave[
    before: Memory, places: List[Place], l: Nat, t: Nat, r: Nat, q: Nat, i: Nat, v: Nat, live: Fn[Nat, Bool], owners: Fn[Nat, Nat],
    counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool], out: Out[Int],
](Giving[before, places, l, t, r, q, i, v, live, owners, counts, held, rooted, out]):
    after: Memory
    ends: Eq[out, Done(after, nonneg(1))]
    headers: Headers(before, after, lambda x: x == t or x == r)
    emptied: Eq[after.heap(r)(q), Link(Null())]
    sound: Sound[State(live, lowered(owners, v), counts, held, rooted, edges_of(after, Cons(Spot(l, t, i * 8), places)))]


def give_moves_the_reference(
    w: World, m: Memory, places: List[Place], l: Nat, t: Nat, r: Nat, q: Nat, i: Nat, c: Nat, v: Nat, live: Fn[Nat, Bool],
    owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool], below: Eq[i < c, True],
    list_apart: Eq[l == t, False], slot_apart: Eq[r == l, False], slot_apart2: Eq[r == t, False], items_apart: Eq[t == l, False],
    items_apart2: Eq[t == r, False], value: Eq[m.heap(r)(q), Link(At(v, 0))], length: Eq[m.heap(l)(16), Count(nonneg(i))],
    capacity: Eq[m.heap(l)(24), Count(nonneg(c))], items: Eq[m.heap(l)(32), Link(At(t, 0))],
    room: Eq[same_kind(m.heap(t)(i * 8), Link(At(v, 0))), True], unused: Eq[absent(places, t, i * 8), True],
    no_field: Eq[absent(places, r, q), True], here: Eq[live(l), True], mine: Eq[1 <= owners(v), True],
    good: Sound[State(live, owners, counts, held, rooted, edges_of(m, places))],
) -> Giving[
    m, places, l, t, r, q, i, v, live, owners, counts, held, rooted, sorted_key_moved(w, m, At(l, 0), At(r, q), nonneg(i))
]:
    return Gave(
        given_over(m, l, t, r, q, i, v),
        give_runs(w, m, l, t, r, q, i, c, v, below, list_apart, slot_apart, slot_apart2, value, length, capacity, items, room),
        headers_after_give(m, l, t, r, q, i, v),
        written(Link(Null()), longer(m, l, t, i, v).heap(r)(q), r, q),
        subst(
            lambda edges: Sound[State(live, lowered(owners, v), counts, held, rooted, edges)],
            longer_list(m, places, l, t, r, q, i, v, list_apart, items_apart, items_apart2, length, unused, no_field),
            give_good(State(live, owners, counts, held, rooted, edges_of(m, places)), l, v, good, here, mine),
        ),
    )


# -- a str that only its variable names --------------------------------------

def only_one(o: Nat, i: Nat, e: Eq[1, o + i], some: Eq[1 <= o, True]) -> And[Eq[o, 1], Eq[i, 0]]:
    return Both(linear(e, some), linear(e, some))


def too_many(o: Nat, i: Nat, e: Eq[1, suc(o + i)], some: Eq[1 <= o, True]) -> Empty:
    return suc_not_self(o, linear(e, some))


def one_owner(c: Nat, o: Nat, i: Nat, held: Bool, exact: Eq[c, counted(o, i, held)], one: Eq[c, 1], some: Eq[1 <= o, True]) -> And[
    Eq[held, False], And[Eq[o, 1], Eq[i, 0]]
]:
    match held:
        case False:
            return Both(Refl(), only_one(o, i, trans(sym(one), exact), some))
        case True:
            return absurd(too_many(o, i, trans(sym(one), exact), some))


def sole_reference(h: Heap, v: Nat, good: Sound[h], one: Eq[h.counts(v), 1], mine: Eq[1 <= h.owners(v), True]) -> And[
    Eq[h.held(v), False], And[Eq[h.owners(v), 1], Eq[into(h.edges, v), 0]]
]:
    """A count of one that the variable itself gives: no object, no other thread and no collection has the object.

    So ``_str_append_in_place`` changes a str that nobody else can read.
    """
    match good:
        case Good(exact, _, _, _, _, _):
            return one_owner(h.counts(v), h.owners(v), into(h.edges, v), h.held(v), exact(v), one, mine)


# -- a dict finds or inserts a key -------------------------------------------

def setdefault_finds(h: Heap, d: Nat, v: Nat, good: Sound[h], edge: Member[Ref(d, v), h.edges]) -> Sound[perform(h, Acquire(v))]:
    """While the table's lock keeps the reference there, its value can be retained for the caller."""
    match good:
        case Good(_, _, targets, _, _, _):
            return acquire_good(h, v, good, targets(d)(v)(edge))


def setdefault_inserts(
    h: Heap, d: Nat, k: Nat, v: Nat, good: Sound[h], here: Eq[h.live(d), True], key: Eq[1 <= h.owners(k), True],
    value: Eq[1 <= h.owners(v), True],
) -> And[Run[h, perform(perform(h, Store(d, k)), Store(d, v))], Sound[perform(perform(h, Store(d, k)), Store(d, v))]]:
    """The key and the value are the caller's, so the table may count them. The world runs again only after both."""
    match good:
        case Good(_, _, _, owned, _, _):
            return Both(
                Then(Store(d, k), Both(here, owned(k)(key)), Then(Store(d, v), Both(here, owned(v)(value)), Stop())),
                link_good(
                    perform(h, Store(d, k)), d, v, link_good(h, d, k, good, here, owned(k)(key)), here, owned(v)(value)
                ),
            )


def setdefault_keeps(h: Heap, v: Nat, good: Sound[h], value: Eq[1 <= h.owners(v), True]) -> Sound[perform(h, Acquire(v))]:
    """After the lock is free, other threads may have emptied the dict. The caller still owns the value that it returns."""
    match good:
        case Good(_, _, _, owned, _, _):
            return acquire_good(h, v, good, owned(v)(value))


# -- a callback borrows its argument -----------------------------------------

def borrowed_is_live(h: Heap, after: Heap, v: Nat, run: Run[h, after], good: Sound[h], mine: Eq[1 <= after.owners(v), True]) -> Eq[
    after.live(v), True
]:
    """Whatever ran meanwhile: while the caller's root slot keeps its reference, a callee may use the object without a count."""
    match run_good(h, after, run, good):
        case Good(_, _, _, owned, _, _):
            return owned(v)(mine)
