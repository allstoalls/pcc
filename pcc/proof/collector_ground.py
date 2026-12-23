"""What the disposal of a batch may change: state words of nodes, counts of objects, and the slots it clears."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import both, nat_eq_of_eq, nat_eq_true
from pcc.proof.collector_batch import at, choose_cell, pick_state, same_node
from pcc.proof.collector_refinement import Index, Indexed, Layout, branch, differ, look, missed, otherwise, true_is_false
from pcc.proof.collector_worklist import beside
from pcc.proof.memory import At, Cell, Count, Flags, Link, Memory, Null, State, World, put
from pcc.proof.prelude import Empty, Eq, Inl, Inr, Refl, absurd, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, nonneg


class Ground(Data):
    """What stays the same during a disposal.

    ``thing`` names the counted objects, tracked or not. ``spot`` names the
    slots that are cleared. ``base`` is the memory at the start.
    """


@dataclass(frozen=True)
class Site(Ground):
    w: World
    k: Layout
    thing: Fn[Nat, Bool]
    spot: Fn[Nat, Nat, Bool]
    base: Memory


def touched(s: Ground, b: Nat, o: Nat) -> Bool:
    return (s.k.is_node(b) and o == 16) or ((s.thing(b) and o == 0) or s.spot(b)(o))


class Parted[s: Ground](Data):
    """Nodes, counts and slots are different words."""


@dataclass(frozen=True)
class Apart[s: Ground](Parted[s]):
    index: Indexed[s.w, s.k]
    things: Pi[Nat, lambda v: Fn[Eq[s.k.tracked(v), True], Eq[s.thing(v), True]]]
    nodes: Pi[Nat, lambda b: Fn[Eq[s.k.is_node(b), True], Eq[s.thing(b), False]]]
    clean: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[s.spot(b)(o), True], Eq[s.k.is_node(b), False]]]]
    counts: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[s.spot(b)(o), True], Eq[s.thing(b) and o == 0, False]]]]


class Kept[s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory](Data):
    """Nodes hold the flags ``g``, objects the counts ``counts``, the slots are empty, and no other word is changed."""


@dataclass(frozen=True)
class Keeps[s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory](Kept[s, g, counts, m]):
    states: Pi[Nat, lambda v: Fn[Eq[s.k.tracked(v), True], Eq[m.heap(s.k.node(v))(16), State(g(v))]]]
    counted: Pi[Nat, lambda v: Fn[Eq[s.thing(v), True], Eq[m.heap(v)(0), Count(nonneg(counts(v)))]]]
    same: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[touched(s, b, o), False], Eq[m.heap(b)(o), s.base.heap(b)(o)]]]]
    names: Pi[Nat, lambda x: Eq[m.globals(x), s.base.globals(x)]]
    next: Eq[m.next, s.base.next]
    empty: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[s.spot(b)(o), True], Eq[m.heap(b)(o), Link(Null())]]]]


def first_or(a: Bool, b: Bool, e: Eq[a, True]) -> Eq[a or b, True]:
    match e:
        case Refl():
            return Refl()


def last_or(a: Bool, b: Bool, e: Eq[b, True]) -> Eq[a or b, True]:
    match a:
        case True:
            return Refl()
        case False:
            return e


def node_is_node[w: World, k: Layout](index: Indexed[w, k], u: Nat, t: Eq[k.tracked(u), True]) -> Eq[k.is_node(k.node(u)), True]:
    match index:
        case Index(_, _, marked, _, _):
            return marked(u)(t)


def both_places(s: Ground, b: Nat, o: Nat, c: Nat, p: Nat, e: Eq[b, c], f: Eq[o, p]) -> Eq[touched(s, b, o), touched(s, c, p)]:
    match e, f:
        case (Refl(), Refl()):
            return Refl()


def untouched_write(
    s: Ground, b: Nat, o: Nat, b0: Nat, o0: Nat, new: Cell, old: Cell, end: Cell, hit: Eq[touched(s, b0, o0), True],
    free: Eq[touched(s, b, o), False], rest: Eq[old, end],
) -> Eq[(new if b == b0 else old) if o == o0 else old, end]:
    """A write to a touched word leaves every untouched one."""
    match look(o == o0), look(b == b0):
        case (Inr(no), _):
            return beside(o == o0, b == b0, new, old, end, no, rest)
        case (_, Inr(no)):
            return missed(o == o0, b == b0, new, old, end, no, rest)
        case (Inl(same_o), Inl(same_b)):
            return missed(o == o0, b == b0, new, old, end, differ(b, b0, lambda e: true_is_false(
                touched(s, b, o), trans(both_places(s, b, o, b0, o0, e, nat_eq_true(o, o0, same_o)), hit), free
            )), rest)


def property_at(p: Fn[Nat, Nat, Bool], b: Nat, o: Nat, c: Nat, q: Nat, e: Eq[b, c], f: Eq[o, q]) -> Eq[p(b)(o), p(c)(q)]:
    match e, f:
        case (Refl(), Refl()):
            return Refl()


def not_the_slot(
    b: Nat, o: Nat, b0: Nat, o0: Nat, p: Fn[Nat, Nat, Bool], new: Cell, old: Cell, end: Cell, yes: Eq[p(b)(o), True],
    no: Eq[p(b0)(o0), False], rest: Eq[old, end],
) -> Eq[(new if b == b0 else old) if o == o0 else old, end]:
    """A write to a word without the property ``p`` leaves the words that have it."""
    match look(o == o0), look(b == b0):
        case (Inr(other), _):
            return beside(o == o0, b == b0, new, old, end, other, rest)
        case (_, Inr(other)):
            return missed(o == o0, b == b0, new, old, end, other, rest)
        case (Inl(same_o), Inl(same_b)):
            return missed(o == o0, b == b0, new, old, end, differ(b, b0, lambda e: true_is_false(
                p(b)(o), yes, trans(property_at(p, b, o, b0, o0, e, nat_eq_true(o, o0, same_o)), no)
            )), rest)


def no_slot(b: Nat, node: Fn[Nat, Bool], spot: Fn[Nat, Nat, Bool], o: Nat, clean: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[
    Eq[spot(b)(o), True], Eq[node(b), False]
]]], yes: Eq[node(b), True]) -> Eq[spot(b)(o), False]:
    match look(spot(b)(o)):
        case Inr(no):
            return no
        case Inl(slot):
            return absurd(true_is_false(node(b), yes, clean(b)(o)(slot)))


def restated(
    s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, u: Nat, f: Flags, apart: Parted[s], kept: Kept[s, g, counts, m],
    tu: Eq[s.k.tracked(u), True],
) -> Kept[s, at(u, f, g), counts, put(m, At(s.k.node(u), 0), 16, State(f))]:
    """A new state word for one node."""
    match apart, kept:
        case (Apart(index, _, _, clean, _), Keeps(states, counted, same, names, next, empty)):
            return Keeps(
                lambda v: lambda t: trans(
                    choose_cell(
                        s.k.node(v) == s.k.node(u), v == u, State(f), m.heap(s.k.node(v))(16),
                        same_node(s.w, s.k, u, v, index, tu, t),
                    ),
                    pick_state(v == u, f, g(v), m.heap(s.k.node(v))(16), states(v)(t)),
                ),
                counted,
                lambda b: lambda o: lambda free: untouched_write(
                    s, b, o, s.k.node(u), 16, State(f), m.heap(b)(o), s.base.heap(b)(o),
                    first_or(
                        s.k.is_node(s.k.node(u)) and 16 == 16, (s.thing(s.k.node(u)) and 16 == 0) or s.spot(s.k.node(u))(16),
                        both(node_is_node(index, u, tu), Refl()),
                    ),
                    free, same(b)(o)(free),
                ),
                names, next,
                lambda b: lambda o: lambda slot: not_the_slot(
                    b, o, s.k.node(u), 16, s.spot, State(f), m.heap(b)(o), Link(Null()), slot,
                    no_slot(s.k.node(u), s.k.is_node, s.spot, 16, clean, node_is_node(index, u, tu)), empty(b)(o)(slot),
                ),
            )


def pick_number(b: Bool, x: Nat, y: Nat, old: Cell, e: Eq[old, Count(nonneg(y))]) -> Eq[
    Count(nonneg(x)) if b else old, Count(nonneg(x if b else y))
]:
    match b:
        case True:
            return Refl()
        case False:
            return e


def count_no_slot(x: Nat, thing: Fn[Nat, Bool], spot: Fn[Nat, Nat, Bool], others: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[
    Eq[spot(b)(o), True], Eq[thing(b) and o == 0, False]
]]], yes: Eq[thing(x), True]) -> Eq[spot(x)(0), False]:
    match look(spot(x)(0)):
        case Inr(no):
            return no
        case Inl(slot):
            return absurd(true_is_false(thing(x) and 0 == 0, both(yes, Refl()), others(x)(0)(slot)))


def recounted(
    s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, x: Nat, n: Nat, apart: Parted[s], kept: Kept[s, g, counts, m],
    tx: Eq[s.thing(x), True],
) -> Kept[s, g, at(x, n, counts), put(m, At(x, 0), 0, Count(nonneg(n)))]:
    """A new count for one object."""
    match apart, kept:
        case (Apart(_, _, _, _, others), Keeps(states, counted, same, names, next, empty)):
            return Keeps(
                states,
                lambda v: lambda t: pick_number(v == x, n, counts(v), m.heap(v)(0), counted(v)(t)),
                lambda b: lambda o: lambda free: untouched_write(
                    s, b, o, x, 0, Count(nonneg(n)), m.heap(b)(o), s.base.heap(b)(o),
                    last_or(s.k.is_node(x) and 0 == 16, (s.thing(x) and 0 == 0) or s.spot(x)(0), first_or(
                        s.thing(x) and 0 == 0, s.spot(x)(0), both(tx, Refl())
                    )),
                    free, same(b)(o)(free),
                ),
                names, next,
                lambda b: lambda o: lambda slot: not_the_slot(
                    b, o, x, 0, s.spot, Count(nonneg(n)), m.heap(b)(o), Link(Null()), slot,
                    count_no_slot(x, s.thing, s.spot, others, tx), empty(b)(o)(slot),
                ),
            )


def now_empty(a: Bool, c: Bool, old: Cell, e: Fn[Eq[a and c, False], Eq[old, Link(Null())]]) -> Eq[
    (Link(Null()) if a else old) if c else old, Link(Null())
]:
    match a, c:
        case (True, True):
            return Refl()
        case (True, False):
            return e(Refl())
        case (False, True):
            return e(Refl())
        case (False, False):
            return e(Refl())


def emptied(
    s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, b0: Nat, o0: Nat, apart: Parted[s],
    states: Pi[Nat, lambda v: Fn[Eq[s.k.tracked(v), True], Eq[m.heap(s.k.node(v))(16), State(g(v))]]],
    counted: Pi[Nat, lambda v: Fn[Eq[s.thing(v), True], Eq[m.heap(v)(0), Count(nonneg(counts(v)))]]],
    same: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[touched(s, b, o), False], Eq[m.heap(b)(o), s.base.heap(b)(o)]]]],
    names: Pi[Nat, lambda x: Eq[m.globals(x), s.base.globals(x)]], next: Eq[m.next, s.base.next],
    empty: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[
        Eq[s.spot(b)(o), True], Eq[b == b0 and o == o0, False], Eq[m.heap(b)(o), Link(Null())]
    ]]],
    slot: Eq[s.spot(b0)(o0), True],
) -> Kept[s, g, counts, put(m, At(b0, o0), 0, Link(Null()))]:
    """One more slot is cleared."""
    match apart:
        case Apart(index, _, _, clean, others):
            return Keeps(
                lambda v: lambda t: not_the_slot(
                    s.k.node(v), 16, b0, o0, lambda b: lambda o: s.k.is_node(b), Link(Null()), m.heap(s.k.node(v))(16), State(g(v)),
                    node_is_node(index, v, t), clean(b0)(o0)(slot), states(v)(t),
                ),
                lambda v: lambda t: not_the_slot(
                    v, 0, b0, o0, lambda b: lambda o: s.thing(b) and o == 0, Link(Null()), m.heap(v)(0), Count(nonneg(counts(v))),
                    both(t, Refl()), others(b0)(o0)(slot), counted(v)(t),
                ),
                lambda b: lambda o: lambda free: untouched_write(
                    s, b, o, b0, o0, Link(Null()), m.heap(b)(o), s.base.heap(b)(o),
                    last_or(
                        s.k.is_node(b0) and o0 == 16, (s.thing(b0) and o0 == 0) or s.spot(b0)(o0),
                        last_or(s.thing(b0) and o0 == 0, s.spot(b0)(o0), slot),
                    ),
                    free, same(b)(o)(free),
                ),
                names, next,
                lambda b: lambda o: lambda e: now_empty(b == b0, o == o0, m.heap(b)(o), empty(b)(o)(e)),
            )
