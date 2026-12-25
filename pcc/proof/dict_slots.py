"""The collector empties both slots of every entry of a dict that it gives up.

A slot of an entry is visited only while the entry has a key, and the clearing
visitor empties the slot that it is given. ``clears_dict`` is about the
runtime's own walk with the runtime's own visitor: what they do is the visit of
the value and the key of each entry that had a key, in this order, which is
what the theorems about the disposal of a batch take the slots of an object to
be. ``value_goes`` and ``key_goes`` say what is left: nothing, so each of the
two objects that an entry names loses the count that the entry held.

A walk that goes to the key first has no such theorem. It takes an entry whose
key is gone for a deleted one and leaves the value, with its count, behind.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_of_eq, nat_eq_refl, nat_eq_true
from pcc.proof.collector_clear import (
    Cleared, Clears, CutChild, CutEnd, CutPlain, Pays, Tagged, clear_all, clears_slots, cut, cut_free, drop, drop_append, frees, joined,
    pays_first, pays_rest, plus, second_false,
)
from pcc.proof.collector_counted_clear import clearing
from pcc.proof.collector_ground import Ground, Keeps, Kept, Parted, touched
from pcc.proof.collector_hold import link_now
from pcc.proof.collector_refinement import and_left_false, both_false, branch, differ, look, otherwise, reads_count, reads_ptr, step, true_is_false
from pcc.proof.dict_positions import (
    even_half, half_nat, key_at, key_later, key_place, odd_half, odd_nat, place, place_later, value_at, value_place,
)
from pcc.proof.dict_slots_source import visit_dict_slots, visit_dict_slots_loop1
from pcc.proof.memory import (
    At, Cell, Count, Done, Fault, Field, Flags, Link, Memory, Null, Out, Ptr, Slot, State, Unfinished, World, bind, is_null, is_tagged, item,
)
from pcc.proof.prelude import And, Both, Cons, Empty, Eq, Inl, Inr, List, Nil, Refl, Tt, Unit, absurd, cong, subst, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, linear, nonneg, suc


# -- the slots of a dict ------------------------------------------------------

def present(c: Cell) -> Bool:
    """Whether an entry with this word for its key is there."""
    match c:
        case Link(key):
            return not is_null(key)
        case _:
            return False


def there(m: Memory, e: Nat, i: Nat) -> Bool:
    return present(m.heap(e)(key_at(half_nat(i))))


def dict_slots(m: Memory, e: Nat, i: Nat, n: Nat) -> List[Slot]:
    """The slots that an entry with a key has among ``n`` positions from ``i`` on."""
    match n:
        case 0:
            return Nil()
        case _:
            return Cons(Field(At(e, place(i)), nonneg(1)), dict_slots(m, e, suc(i), n - 1)) if there(m, e, i) else dict_slots(m, e, suc(i), n - 1)


def dict_kids(m: Memory, e: Nat, below: Fn[Nat, List[Nat]], i: Nat, n: Nat) -> List[Nat]:
    """The objects that these slots name, where ``below`` has them for each position."""
    match n:
        case 0:
            return Nil()
        case _:
            return joined(below(i), dict_kids(m, e, below, suc(i), n - 1)) if there(m, e, i) else dict_kids(m, e, below, suc(i), n - 1)


def dict_gone(m: Memory, e: Nat, i: Nat, n: Nat, done: Fn[Nat, Nat, Bool]) -> Fn[Nat, Nat, Bool]:
    """The slots in ``done`` and these."""
    match n:
        case 0:
            return done
        case _:
            return dict_gone(m, e, suc(i), n - 1, plus(done, e, place(i)) if there(m, e, i) else done)


# -- a dict in memory ---------------------------------------------------------

class Value[s: Ground, c: Cell, kids: List[Nat]](Data):
    """What a slot of an entry may hold, and the object that it names."""


@dataclass(frozen=True)
class Plain[s: Ground, c: Cell](Value[s, c, Nil()]):
    q: Ptr
    word: Eq[c, Link(q)]
    plain: Eq[is_null(q) or is_tagged(q), True]


@dataclass(frozen=True)
class Object[s: Ground, c: Cell, child: Nat](Value[s, c, Cons(child, Nil())]):
    word: Eq[c, Link(At(child, 0))]
    thing: Eq[s.thing(child), True]


class Owned[s: Ground, o: Nat, e: Nat, below: Fn[Nat, List[Nat]], all: Nat](Data):
    """Block ``o`` is a dict with its entries in block ``e``, as the disposal needs it."""


@dataclass(frozen=True)
class Owns[s: Ground, o: Nat, e: Nat, below: Fn[Nat, List[Nat]], all: Nat](Owned[s, o, e, below, all]):
    entries: Eq[s.base.heap(o)(40), Link(At(e, 0))]
    stays: Eq[touched(s, o, 40), False]
    node: Eq[s.k.is_node(e), False]
    thing: Eq[s.thing(e), False]
    key: Fn[Nat, Ptr]
    keys: Pi[Nat, lambda i: Fn[Eq[i < all, True], Eq[s.base.heap(e)(key_at(half_nat(i))), Link(key(i))]]]
    spots: Pi[Nat, lambda i: Fn[Eq[i < all, True], Eq[there(s.base, e, i), True], Eq[s.spot(e)(place(i)), True]]]
    values: Pi[Nat, lambda i: Fn[Eq[i < all, True], Eq[there(s.base, e, i), True], Value[s, s.base.heap(e)(place(i)), below(i)]]]


class Fresh[done: Fn[Nat, Nat, Bool], e: Nat, i: Nat](Data):
    """The walk has emptied no slot of the positions from ``i`` on, and not the key that says that one is there."""


@dataclass(frozen=True)
class Ahead[done: Fn[Nat, Nat, Bool], e: Nat, i: Nat](Fresh[done, e, i]):
    slots: Pi[Nat, lambda j: Fn[Eq[i <= j, True], Eq[done(e)(place(j)), False]]]
    keys: Pi[Nat, lambda j: Fn[Eq[i <= j, True], Eq[done(e)(key_at(half_nat(j))), False]]]


def itself(i: Nat) -> Eq[i <= i, True]:
    return linear()


def later(i: Nat, j: Nat, e: Eq[suc(i) <= j, True]) -> Eq[i <= j, True]:
    return linear(e)


def after_it(i: Nat, j: Nat, e: Eq[suc(i) <= j, True]) -> Eq[i < j, True]:
    return linear(e)


def not_that(done: Fn[Nat, Nat, Bool], e: Nat, p: Nat, q: Nat, before: Eq[done(e)(q), False], other: Eq[q == p, False]) -> Eq[
    plus(done, e, p)(e)(q), False
]:
    return both_false(done(e)(q), e == e and q == p, before, second_false(e == e, q == p, other))


def skips(done: Fn[Nat, Nat, Bool], e: Nat, i: Nat, fresh: Fresh[done, e, i]) -> Fresh[done, e, suc(i)]:
    match fresh:
        case Ahead(slots, keys):
            return Ahead(lambda j: lambda more: slots(j)(later(i, j, more)), lambda j: lambda more: keys(j)(later(i, j, more)))


def empties_one(done: Fn[Nat, Nat, Bool], e: Nat, i: Nat, fresh: Fresh[done, e, i]) -> Fresh[plus(done, e, place(i)), e, suc(i)]:
    match fresh:
        case Ahead(slots, keys):
            return Ahead(
                lambda j: lambda more: not_that(done, e, place(i), place(j), slots(j)(later(i, j, more)), differ(
                    place(j), place(i), lambda same: place_later(i, j, after_it(i, j, more), same)
                )),
                lambda j: lambda more: not_that(done, e, place(i), key_at(half_nat(j)), keys(j)(later(i, j, more)), differ(
                    key_at(half_nat(j)), place(i), lambda same: key_later(i, j, after_it(i, j, more), same)
                )),
            )


# -- one position -------------------------------------------------------------

def alone(first: Out[Unit]) -> Eq[first, bind(first, lambda m: lambda _: Done(m, Tt()))]:
    match first:
        case Done(_, Tt()):
            return Refl()
        case Fault():
            return Refl()
        case Unfinished():
            return Refl()


def goes_to(visitor: Fn[Memory, Ptr, Int, Out[Unit]], m: Memory, e: Nat, h: Nat, c: Bool) -> Eq[
    bind(
        bind(Done(m, nonneg(h * 24) + nonneg(16)), lambda m: lambda entry_offset: Done(m, entry_offset)) if c
        else bind(Done(m, nonneg(h * 24) + nonneg(8)), lambda m: lambda entry_offset: Done(m, entry_offset)),
        lambda m: lambda entry_offset: bind(visitor(m)(item(At(e, 0), entry_offset))(nonneg(1)), lambda m: lambda _: Done(m, Tt())),
    ),
    bind(visitor(m)(At(e, value_at(h) if c else key_at(h)))(nonneg(1)), lambda m: lambda _: Done(m, Tt())),
]:
    match c:
        case True:
            return Refl()
        case False:
            return Refl()


def both_are(a: Bool, b: Bool, p: Eq[a, True], q: Eq[b, True]) -> Eq[a and b, True]:
    match p, q:
        case (Refl(), Refl()):
            return Refl()


def entries_now(
    s: Ground, done: Fn[Nat, Nat, Bool], g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, o: Nat, e: Nat, below: Fn[Nat, List[Nat]],
    all: Nat, kept: Kept[cut(s, done), g, counts, m], owned: Owned[s, o, e, below, all],
) -> Eq[m.heap(o)(40), Link(At(e, 0))]:
    match owned:
        case Owns(entries, stays, _, _, _, _, _, _):
            return link_now(cut(s, done), g, counts, m, o, 40, Link(At(e, 0)), kept, cut_free(s, done, o, 40, stays), entries)


def key_now(
    s: Ground, done: Fn[Nat, Nat, Bool], g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, o: Nat, e: Nat, below: Fn[Nat, List[Nat]],
    all: Nat, i: Nat, q: Cell, kept: Kept[cut(s, done), g, counts, m], owned: Owned[s, o, e, below, all], fresh: Fresh[done, e, i],
    word: Eq[s.base.heap(e)(key_at(half_nat(i))), q],
) -> Eq[m.heap(e)(key_at(half_nat(i))), q]:
    """The key of an entry is still in its place when the walk comes to one of its positions."""
    match owned, fresh:
        case (Owns(_, _, node, thing, _, _, _, _), Ahead(_, keys)):
            return link_now(cut(s, done), g, counts, m, e, key_at(half_nat(i)), q, kept, both_false(
                s.k.is_node(e) and key_at(half_nat(i)) == 16,
                (s.thing(e) and key_at(half_nat(i)) == 0) or (s.spot(e)(key_at(half_nat(i))) and done(e)(key_at(half_nat(i)))),
                and_left_false(s.k.is_node(e), key_at(half_nat(i)) == 16, node),
                both_false(
                    s.thing(e) and key_at(half_nat(i)) == 0, s.spot(e)(key_at(half_nat(i))) and done(e)(key_at(half_nat(i))),
                    and_left_false(s.thing(e), key_at(half_nat(i)) == 0, thing),
                    second_false(s.spot(e)(key_at(half_nat(i))), done(e)(key_at(half_nat(i))), keys(i)(itself(i))),
                ),
            ), word)


def passes_one(
    spare: Nat, w: World, m: Memory, visitor: Fn[Memory, Ptr, Int, Out[Unit]], context: Ptr, o: Nat, e: Nat, i: Nat, total: Nat, limit: Nat,
    key: Ptr, here: Eq[i < total, True], room: Eq[i < limit, True], entries: Eq[m.heap(o)(40), Link(At(e, 0))],
    word: Eq[m.heap(e)(key_at(half_nat(i))), Link(key)], none: Eq[not is_null(key), False],
) -> Eq[
    visit_dict_slots_loop1(suc(spare), w, m, At(o, 0), nonneg(i), nonneg(limit), visitor, context, nonneg(total), nonneg(i)),
    visit_dict_slots_loop1(spare, w, m, At(o, 0), nonneg(suc(i)), nonneg(limit), visitor, context, nonneg(total), nonneg(suc(i))),
]:
    """An entry with no key is counted and not visited."""
    return branch(both_are(i < total, i < limit, here, room), step(
        reads_ptr(m, At(o, 0), 40, At(e, 0), entries),
        step(step(reads_ptr(m, At(e, key_at(half_nat(i))), 0, key, word), Refl()), step(otherwise(none, Refl()), Refl())),
    ))


def visits_one(
    spare: Nat, w: World, m: Memory, visitor: Fn[Memory, Ptr, Int, Out[Unit]], context: Ptr, o: Nat, e: Nat, i: Nat, total: Nat, limit: Nat,
    key: Ptr, after: Memory, here: Eq[i < total, True], room: Eq[i < limit, True], entries: Eq[m.heap(o)(40), Link(At(e, 0))],
    word: Eq[m.heap(e)(key_at(half_nat(i))), Link(key)], some: Eq[not is_null(key), True],
    call: Eq[visitor(m)(At(e, place(i)))(nonneg(1)), Done(after, Tt())],
) -> Eq[
    visit_dict_slots_loop1(suc(spare), w, m, At(o, 0), nonneg(i), nonneg(limit), visitor, context, nonneg(total), nonneg(i)),
    visit_dict_slots_loop1(spare, w, after, At(o, 0), nonneg(suc(i)), nonneg(limit), visitor, context, nonneg(total), nonneg(suc(i))),
]:
    return branch(both_are(i < total, i < limit, here, room), step(
        reads_ptr(m, At(o, 0), 40, At(e, 0), entries),
        step(step(reads_ptr(m, At(e, key_at(half_nat(i))), 0, key, word), Refl()), step(
            branch(some, trans(goes_to(visitor, m, e, half_nat(i), odd_nat(i) == 0), step(call, Refl()))), Refl()
        )),
    ))


def clears_one(
    s: Ground, done: Fn[Nat, Nat, Bool], active: Flags, g: Fn[Nat, Flags], kind: Fn[Nat, Int], counts: Fn[Nat, Nat], m: Memory, e: Nat,
    p: Nat, kids: List[Nat], apart: Parted[s], kept: Kept[cut(s, done), g, counts, m], subset: Eq[s.base.globals(0), State(active)],
    tags: Tagged[s, kind], here: Eq[s.spot(e)(p), True], fresh: Eq[done(e)(p), False], value: Value[s, s.base.heap(e)(p), kids],
    pays: Pays(lambda v: frees(s.k, active, g, kind, v), counts, kids),
) -> Cleared[
    s, plus(done, e, p), g, drop(lambda v: frees(s.k, active, g, kind, v), counts, kids), clear_all(s.w, m, Cons(Field(At(e, p), nonneg(1)), Nil()))
]:
    match value:
        case Plain(q, word, plain):
            return clears_slots(
                s, done, plus(done, e, p), active, g, kind, counts, m, Cons(Field(At(e, p), nonneg(1)), Nil()), Nil(), apart, kept, subset, tags,
                CutPlain(q, Refl(), here, fresh, word, plain, CutEnd()), pays,
            )
        case Object(word, thing):
            return clears_slots(
                s, done, plus(done, e, p), active, g, kind, counts, m, Cons(Field(At(e, p), nonneg(1)), Nil()), kids, apart, kept, subset, tags,
                CutChild(Refl(), here, fresh, word, thing, CutEnd()), pays,
            )


# -- the walk -----------------------------------------------------------------

class Emptied[
    s: Ground, end: Fn[Nat, Nat, Bool], g: Fn[Nat, Flags], counts: Fn[Nat, Nat], total: Nat, walk: Out[And[Int, Int]], visit: Out[Unit],
](Data):
    """The walk and the visit end in the same memory, with the slots of ``end`` empty and these counts."""


@dataclass(frozen=True)
class Empties[
    s: Ground, end: Fn[Nat, Nat, Bool], g: Fn[Nat, Flags], counts: Fn[Nat, Nat], total: Nat, walk: Out[And[Int, Int]], visit: Out[Unit],
](Emptied[s, end, g, counts, total, walk, visit]):
    after: Memory
    walked: Eq[walk, Done(after, Both(nonneg(total), nonneg(total)))]
    visited: Eq[visit, Done(after, Tt())]
    kept: Kept[cut(s, end), g, counts, after]


def goes_on(
    s: Ground, end: Fn[Nat, Nat, Bool], g: Fn[Nat, Flags], counts: Fn[Nat, Nat], less: Fn[Nat, Nat], total: Nat, walk: Out[And[Int, Int]],
    rest: Out[And[Int, Int]], visit: Out[Unit], others: Out[Unit], runs: Eq[walk, rest], slots: Eq[visit, others], same: Eq[counts, less],
    more: Emptied[s, end, g, less, total, rest, others],
) -> Emptied[s, end, g, counts, total, walk, visit]:
    match runs, slots, same:
        case (Refl(), Refl(), Refl()):
            return more


def Result(
    s: Ground, done: Fn[Nat, Nat, Bool], active: Flags, g: Fn[Nat, Flags], kind: Fn[Nat, Int], counts: Fn[Nat, Nat], m: Memory, e: Nat,
    below: Fn[Nat, List[Nat]], total: Nat, i: Nat, n: Nat, walk: Out[And[Int, Int]], c: Bool,
) -> Type:
    """The result for ``n`` positions after ``i``, if ``c`` says whether the entry of this one is there."""
    return Emptied[
        s, dict_gone(s.base, e, suc(i), n, plus(done, e, place(i)) if c else done), g,
        drop(
            lambda v: frees(s.k, active, g, kind, v), counts,
            joined(below(i), dict_kids(s.base, e, below, suc(i), n)) if c else dict_kids(s.base, e, below, suc(i), n),
        ),
        total, walk, clear_all(
            s.w, m, Cons(Field(At(e, place(i)), nonneg(1)), dict_slots(s.base, e, suc(i), n)) if c else dict_slots(s.base, e, suc(i), n)
        ),
    ]


def in_front(i: Nat, n: Nat, all: Nat, size: Eq[all, i + suc(n)]) -> Eq[i < all, True]:
    return linear(size)


def within(i: Nat, n: Nat, all: Nat, limit: Nat, size: Eq[all, i + suc(n)], room: Eq[all <= limit, True]) -> Eq[i < limit, True]:
    return linear(size, room)


def one_further(i: Nat, n: Nat, all: Nat, size: Eq[all, i + suc(n)]) -> Eq[all, suc(i) + n]:
    return linear(size)


def at_end(i: Nat, all: Nat, size: Eq[all, i + 0]) -> Eq[i < all, False]:
    return linear(size)


def is_all(i: Nat, all: Nat, size: Eq[all, i + 0]) -> Eq[i, all]:
    return linear(size)


def ends_at(m: Memory, i: Nat, all: Nat, same: Eq[i, all]) -> Eq[Done(m, Both(nonneg(i), nonneg(i))), Done(m, Both(nonneg(all), nonneg(all)))]:
    match same:
        case Refl():
            return Refl()


def some_key(c: Cell, key: Ptr, b: Bool, word: Eq[c, Link(key)], e: Eq[present(c), b]) -> Eq[not is_null(key), b]:
    return trans(sym(cong(present, word)), e)


def paid_here(
    d: Fn[Nat, Bool], counts: Fn[Nat, Nat], m: Memory, e: Nat, below: Fn[Nat, List[Nat]], i: Nat, n: Nat, yes: Eq[there(m, e, i), True],
    pays: Pays(d, counts, dict_kids(m, e, below, i, suc(n))),
) -> Pays(d, counts, joined(below(i), dict_kids(m, e, below, suc(i), n))):
    return subst(lambda c: Pays(
        d, counts, joined(below(i), dict_kids(m, e, below, suc(i), n)) if c else dict_kids(m, e, below, suc(i), n)
    ), yes, pays)


def paid_later(
    d: Fn[Nat, Bool], counts: Fn[Nat, Nat], m: Memory, e: Nat, below: Fn[Nat, List[Nat]], i: Nat, n: Nat, no: Eq[there(m, e, i), False],
    pays: Pays(d, counts, dict_kids(m, e, below, i, suc(n))),
) -> Pays(d, counts, dict_kids(m, e, below, suc(i), n)):
    return subst(lambda c: Pays(
        d, counts, joined(below(i), dict_kids(m, e, below, suc(i), n)) if c else dict_kids(m, e, below, suc(i), n)
    ), no, pays)


def empties_from(
    spare: Nat, s: Ground, done: Fn[Nat, Nat, Bool], active: Flags, g: Fn[Nat, Flags], kind: Fn[Nat, Int], counts: Fn[Nat, Nat], m: Memory,
    context: Ptr, o: Nat, e: Nat, below: Fn[Nat, List[Nat]], all: Nat, limit: Nat, i: Nat, n: Nat, apart: Parted[s],
    kept: Kept[cut(s, done), g, counts, m], subset: Eq[s.base.globals(0), State(active)], tags: Tagged[s, kind],
    owned: Owned[s, o, e, below, all], size: Eq[all, i + n], room: Eq[all <= limit, True], fresh: Fresh[done, e, i],
    pays: Pays(lambda v: frees(s.k, active, g, kind, v), counts, dict_kids(s.base, e, below, i, n)),
) -> Emptied[
    s, dict_gone(s.base, e, i, n, done), g, drop(lambda v: frees(s.k, active, g, kind, v), counts, dict_kids(s.base, e, below, i, n)), all,
    visit_dict_slots_loop1(spare + suc(n), s.w, m, At(o, 0), nonneg(i), nonneg(limit), clearing(s.w), context, nonneg(all), nonneg(i)),
    clear_all(s.w, m, dict_slots(s.base, e, i, n)),
]:
    """Every slot of an entry with a key is emptied, each when its turn comes."""
    match n:
        case 0:
            return Empties(m, otherwise(
                and_left_false(i < all, i < limit, at_end(i, all, size)), ends_at(m, i, all, is_all(i, all, size))
            ), Refl(), kept)
        case _:
            match owned:
                case Owns(entries, stays, node, thing, key, keys, spots, values):
                    match look(there(s.base, e, i)), fresh:
                        case (Inr(no), _):
                            return subst(
                                lambda c: Result(
                                    s, done, active, g, kind, counts, m, e, below, all, i, n - 1,
                                    visit_dict_slots_loop1(
                                        spare + suc(n), s.w, m, At(o, 0), nonneg(i), nonneg(limit), clearing(s.w), context, nonneg(all), nonneg(i)
                                    ), c,
                                ), sym(no), goes_on(
                                    s, dict_gone(s.base, e, suc(i), n - 1, done), g,
                                    drop(lambda v: frees(s.k, active, g, kind, v), counts, dict_kids(s.base, e, below, suc(i), n - 1)),
                                    drop(lambda v: frees(s.k, active, g, kind, v), counts, dict_kids(s.base, e, below, suc(i), n - 1)), all,
                                    visit_dict_slots_loop1(
                                        spare + suc(n), s.w, m, At(o, 0), nonneg(i), nonneg(limit), clearing(s.w), context, nonneg(all), nonneg(i)
                                    ),
                                    visit_dict_slots_loop1(
                                        spare + n, s.w, m, At(o, 0), nonneg(suc(i)), nonneg(limit), clearing(s.w), context, nonneg(all),
                                        nonneg(suc(i)),
                                    ),
                                    clear_all(s.w, m, dict_slots(s.base, e, suc(i), n - 1)), clear_all(s.w, m, dict_slots(s.base, e, suc(i), n - 1)),
                                    passes_one(
                                        spare + n, s.w, m, clearing(s.w), context, o, e, i, all, limit, key(i), in_front(i, n - 1, all, size),
                                        within(i, n - 1, all, limit, size, room), entries_now(s, done, g, counts, m, o, e, below, all, kept, owned),
                                        key_now(
                                            s, done, g, counts, m, o, e, below, all, i, Link(key(i)), kept, owned, fresh,
                                            keys(i)(in_front(i, n - 1, all, size)),
                                        ),
                                        some_key(s.base.heap(e)(key_at(half_nat(i))), key(i), False, keys(i)(in_front(i, n - 1, all, size)), no),
                                    ), Refl(), Refl(),
                                    empties_from(
                                        spare, s, done, active, g, kind, counts, m, context, o, e, below, all, limit, suc(i), n - 1, apart, kept,
                                        subset, tags, owned, one_further(i, n - 1, all, size), room, skips(done, e, i, fresh),
                                        paid_later(lambda v: frees(s.k, active, g, kind, v), counts, s.base, e, below, i, n - 1, no, pays),
                                    ),
                                ),
                            )
                        case (Inl(yes), Ahead(slots, _)):
                            match clears_one(
                                s, done, active, g, kind, counts, m, e, place(i), below(i), apart, kept, subset, tags,
                                spots(i)(in_front(i, n - 1, all, size))(yes), slots(i)(itself(i)), values(i)(in_front(i, n - 1, all, size))(yes),
                                pays_first(
                                    lambda v: frees(s.k, active, g, kind, v), counts, below(i), dict_kids(s.base, e, below, suc(i), n - 1),
                                    paid_here(lambda v: frees(s.k, active, g, kind, v), counts, s.base, e, below, i, n - 1, yes, pays),
                                ),
                            ):
                                case Clears(after, ended, emptied):
                                    return subst(
                                        lambda c: Result(
                                            s, done, active, g, kind, counts, m, e, below, all, i, n - 1,
                                            visit_dict_slots_loop1(
                                                spare + suc(n), s.w, m, At(o, 0), nonneg(i), nonneg(limit), clearing(s.w), context, nonneg(all),
                                                nonneg(i),
                                            ), c,
                                        ), sym(yes), goes_on(
                                            s, dict_gone(s.base, e, suc(i), n - 1, plus(done, e, place(i))), g,
                                            drop(
                                                lambda v: frees(s.k, active, g, kind, v), counts,
                                                joined(below(i), dict_kids(s.base, e, below, suc(i), n - 1)),
                                            ),
                                            drop(
                                                lambda v: frees(s.k, active, g, kind, v),
                                                drop(lambda v: frees(s.k, active, g, kind, v), counts, below(i)),
                                                dict_kids(s.base, e, below, suc(i), n - 1),
                                            ), all,
                                            visit_dict_slots_loop1(
                                                spare + suc(n), s.w, m, At(o, 0), nonneg(i), nonneg(limit), clearing(s.w), context, nonneg(all),
                                                nonneg(i),
                                            ),
                                            visit_dict_slots_loop1(
                                                spare + n, s.w, after, At(o, 0), nonneg(suc(i)), nonneg(limit), clearing(s.w), context,
                                                nonneg(all), nonneg(suc(i)),
                                            ),
                                            clear_all(s.w, m, Cons(Field(At(e, place(i)), nonneg(1)), dict_slots(s.base, e, suc(i), n - 1))),
                                            clear_all(s.w, after, dict_slots(s.base, e, suc(i), n - 1)),
                                            visits_one(
                                                spare + n, s.w, m, clearing(s.w), context, o, e, i, all, limit, key(i), after,
                                                in_front(i, n - 1, all, size), within(i, n - 1, all, limit, size, room),
                                                entries_now(s, done, g, counts, m, o, e, below, all, kept, owned),
                                                key_now(
                                                    s, done, g, counts, m, o, e, below, all, i, Link(key(i)), kept, owned, fresh,
                                                    keys(i)(in_front(i, n - 1, all, size)),
                                                ),
                                                some_key(
                                                    s.base.heap(e)(key_at(half_nat(i))), key(i), True, keys(i)(in_front(i, n - 1, all, size)), yes
                                                ),
                                                trans(alone(clearing(s.w)(m)(At(e, place(i)))(nonneg(1))), ended),
                                            ),
                                            step(trans(alone(clearing(s.w)(m)(At(e, place(i)))(nonneg(1))), ended), Refl()),
                                            drop_append(
                                                lambda v: frees(s.k, active, g, kind, v), counts, below(i),
                                                dict_kids(s.base, e, below, suc(i), n - 1),
                                            ),
                                            empties_from(
                                                spare, s, plus(done, e, place(i)), active, g, kind,
                                                drop(lambda v: frees(s.k, active, g, kind, v), counts, below(i)), after, context, o, e, below, all,
                                                limit, suc(i), n - 1, apart, emptied, subset, tags, owned, one_further(i, n - 1, all, size), room,
                                                empties_one(done, e, i, fresh),
                                                pays_rest(
                                                    lambda v: frees(s.k, active, g, kind, v), counts, below(i),
                                                    dict_kids(s.base, e, below, suc(i), n - 1),
                                                    paid_here(
                                                        lambda v: frees(s.k, active, g, kind, v), counts, s.base, e, below, i, n - 1, yes, pays
                                                    ),
                                                ),
                                            ),
                                        ),
                                    )


# -- a whole dict -------------------------------------------------------------

def same_end[A: Type](first: Out[A]) -> Eq[bind(first, lambda m: lambda x: Done(m, x)), first]:
    match first:
        case Done(_, _):
            return Refl()
        case Fault():
            return Refl()
        case Unfinished():
            return Refl()


def clears_dict(
    spare: Nat, s: Ground, done: Fn[Nat, Nat, Bool], active: Flags, g: Fn[Nat, Flags], kind: Fn[Nat, Int], counts: Fn[Nat, Nat], m: Memory,
    context: Ptr, o: Nat, e: Nat, below: Fn[Nat, List[Nat]], n: Nat, limit: Nat, apart: Parted[s], kept: Kept[cut(s, done), g, counts, m],
    subset: Eq[s.base.globals(0), State(active)], tags: Tagged[s, kind], owned: Owned[s, o, e, below, n * 2],
    used: Eq[m.heap(o)(48), Count(nonneg(n))], room: Eq[n * 2 <= limit, True], fresh: Fresh[done, e, 0],
    pays: Pays(lambda v: frees(s.k, active, g, kind, v), counts, dict_kids(s.base, e, below, 0, n * 2)),
) -> Emptied[
    s, dict_gone(s.base, e, 0, n * 2, done), g,
    drop(lambda v: frees(s.k, active, g, kind, v), counts, dict_kids(s.base, e, below, 0, n * 2)), n * 2,
    visit_dict_slots(spare + suc(n * 2), s.w, m, At(o, 0), nonneg(0), nonneg(limit), clearing(s.w), context),
    clear_all(s.w, m, dict_slots(s.base, e, 0, n * 2)),
]:
    """The runtime's clearing of a dict with ``n`` entries, those that were deleted included."""
    return goes_on(
        s, dict_gone(s.base, e, 0, n * 2, done), g,
        drop(lambda v: frees(s.k, active, g, kind, v), counts, dict_kids(s.base, e, below, 0, n * 2)),
        drop(lambda v: frees(s.k, active, g, kind, v), counts, dict_kids(s.base, e, below, 0, n * 2)), n * 2,
        visit_dict_slots(spare + suc(n * 2), s.w, m, At(o, 0), nonneg(0), nonneg(limit), clearing(s.w), context),
        visit_dict_slots_loop1(
            spare + suc(n * 2), s.w, m, At(o, 0), nonneg(0), nonneg(limit), clearing(s.w), context, nonneg(n * 2), nonneg(0)
        ),
        clear_all(s.w, m, dict_slots(s.base, e, 0, n * 2)), clear_all(s.w, m, dict_slots(s.base, e, 0, n * 2)),
        step(reads_count(m, At(o, 0), 48, nonneg(n), used), same_end(visit_dict_slots_loop1(
            spare + suc(n * 2), s.w, m, At(o, 0), nonneg(0), nonneg(limit), clearing(s.w), context, nonneg(n * 2), nonneg(0)
        ))), Refl(), Refl(),
        empties_from(
            spare, s, done, active, g, kind, counts, m, context, o, e, below, n * 2, limit, 0, n * 2, apart, kept, subset, tags, owned,
            linear(), room, fresh, pays,
        ),
    )


# -- nothing is left ----------------------------------------------------------

def one_or(a: Bool, b: Bool, e: Eq[a, True]) -> Eq[a or b, True]:
    match e:
        case Refl():
            return Refl()


def or_one(a: Bool, b: Bool, e: Eq[b, True]) -> Eq[a or b, True]:
    match a, e:
        case (True, Refl()):
            return Refl()
        case (False, Refl()):
            return Refl()


def either_in(c: Bool, done: Fn[Nat, Nat, Bool], e: Nat, q: Nat, p: Nat, here: Eq[done(e)(p), True]) -> Eq[
    (plus(done, e, q) if c else done)(e)(p), True
]:
    match c:
        case True:
            return one_or(done(e)(p), e == e and p == q, here)
        case False:
            return here


def stays_in(m: Memory, e: Nat, i: Nat, n: Nat, done: Fn[Nat, Nat, Bool], p: Nat, here: Eq[done(e)(p), True]) -> Eq[
    dict_gone(m, e, i, n, done)(e)(p), True
]:
    match n:
        case 0:
            return here
        case _:
            return stays_in(m, e, suc(i), n - 1, plus(done, e, place(i)) if there(m, e, i) else done, p, either_in(there(m, e, i), done, e, place(i), p, here))


def now_in(c: Bool, done: Fn[Nat, Nat, Bool], e: Nat, p: Nat, yes: Eq[c, True]) -> Eq[(plus(done, e, p) if c else done)(e)(p), True]:
    match yes:
        case Refl():
            return or_one(done(e)(p), e == e and p == p, both_are(e == e, p == p, nat_eq_refl(e), nat_eq_refl(p)))


def no_room(i: Nat, j: Nat, above: Eq[i <= j, True], under: Eq[j < i + 0, True]) -> Empty:
    return linear(above, under)


def passed(i: Nat, j: Nat, above: Eq[i <= j, True], other: Eq[i == j, False]) -> Eq[suc(i) <= j, True]:
    match look(suc(i) <= j):
        case Inl(more):
            return more
        case Inr(less):
            return absurd(true_is_false(i == j, nat_eq_of_eq(i, j, linear(above, less)), other))


def still_under(i: Nat, n: Nat, j: Nat, under: Eq[j < i + suc(n), True]) -> Eq[j < suc(i) + n, True]:
    return linear(under)


def is_gone(m: Memory, e: Nat, i: Nat, n: Nat, done: Fn[Nat, Nat, Bool], j: Nat, above: Eq[i <= j, True], under: Eq[j < i + n, True], yes: Eq[
    there(m, e, j), True
]) -> Eq[dict_gone(m, e, i, n, done)(e)(place(j)), True]:
    """The slot of each position whose entry has a key is among those that are emptied."""
    match n:
        case 0:
            return absurd(no_room(i, j, above, under))
        case _:
            match look(i == j):
                case Inl(same):
                    match nat_eq_true(i, j, same):
                        case Refl():
                            return stays_in(
                                m, e, suc(i), n - 1, plus(done, e, place(i)) if there(m, e, i) else done, place(i),
                                now_in(there(m, e, i), done, e, place(i), yes),
                            )
                case Inr(other):
                    return is_gone(
                        m, e, suc(i), n - 1, plus(done, e, place(i)) if there(m, e, i) else done, j, passed(i, j, above, other),
                        still_under(i, n - 1, j, under), yes,
                    )


def left_empty(
    s: Ground, end: Fn[Nat, Nat, Bool], g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, e: Nat, p: Nat, q: Nat,
    kept: Kept[cut(s, end), g, counts, m], spot: Eq[s.spot(e)(p), True], gone: Eq[end(e)(p), True], same: Eq[p, q],
) -> Eq[m.heap(e)(q), Link(Null())]:
    match kept, same:
        case (Keeps(_, _, _, _, _, empty), Refl()):
            return empty(e)(p)(both_are(s.spot(e)(p), end(e)(p), spot, gone))


def first_of(k: Nat, n: Nat, e: Eq[k < n, True]) -> Eq[k * 2 < n * 2, True]:
    return linear(e)


def second_of(k: Nat, n: Nat, e: Eq[k < n, True]) -> Eq[suc(k * 2) < n * 2, True]:
    return linear(e)


def same_there(m: Memory, e: Nat, i: Nat, k: Nat, same: Eq[half_nat(i), k], yes: Eq[present(m.heap(e)(key_at(k))), True]) -> Eq[there(m, e, i), True]:
    match same:
        case Refl():
            return yes


def in_all(j: Nat, all: Nat, e: Eq[j < all, True]) -> Eq[j < 0 + all, True]:
    return linear(e)


def low(j: Nat) -> Eq[0 <= j, True]:
    return linear()


def value_goes(
    s: Ground, done: Fn[Nat, Nat, Bool], g: Fn[Nat, Flags], counts: Fn[Nat, Nat], after: Memory, o: Nat, e: Nat, below: Fn[Nat, List[Nat]],
    n: Nat, k: Nat, kept: Kept[cut(s, dict_gone(s.base, e, 0, n * 2, done)), g, counts, after], owned: Owned[s, o, e, below, n * 2],
    here: Eq[k < n, True], yes: Eq[present(s.base.heap(e)(key_at(k))), True],
) -> Eq[after.heap(e)(value_at(k)), Link(Null())]:
    """The value of every entry that had a key is let go."""
    match owned:
        case Owns(_, _, _, _, _, _, spots, _):
            return left_empty(
                s, dict_gone(s.base, e, 0, n * 2, done), g, counts, after, e, place(k * 2), value_at(k), kept,
                spots(k * 2)(first_of(k, n, here))(same_there(s.base, e, k * 2, k, even_half(k), yes)),
                is_gone(
                    s.base, e, 0, n * 2, done, k * 2, low(k * 2), in_all(k * 2, n * 2, first_of(k, n, here)),
                    same_there(s.base, e, k * 2, k, even_half(k), yes),
                ), value_place(k),
            )


def key_goes(
    s: Ground, done: Fn[Nat, Nat, Bool], g: Fn[Nat, Flags], counts: Fn[Nat, Nat], after: Memory, o: Nat, e: Nat, below: Fn[Nat, List[Nat]],
    n: Nat, k: Nat, kept: Kept[cut(s, dict_gone(s.base, e, 0, n * 2, done)), g, counts, after], owned: Owned[s, o, e, below, n * 2],
    here: Eq[k < n, True], yes: Eq[present(s.base.heap(e)(key_at(k))), True],
) -> Eq[after.heap(e)(key_at(k)), Link(Null())]:
    """And so is its key."""
    match owned:
        case Owns(_, _, _, _, _, _, spots, _):
            return left_empty(
                s, dict_gone(s.base, e, 0, n * 2, done), g, counts, after, e, place(suc(k * 2)), key_at(k), kept,
                spots(suc(k * 2))(second_of(k, n, here))(same_there(s.base, e, suc(k * 2), k, odd_half(k), yes)),
                is_gone(
                    s.base, e, 0, n * 2, done, suc(k * 2), low(suc(k * 2)), in_all(suc(k * 2), n * 2, second_of(k, n, here)),
                    same_there(s.base, e, suc(k * 2), k, odd_half(k), yes),
                ), key_place(k),
            )
