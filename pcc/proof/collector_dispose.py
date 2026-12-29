"""The validated batch's clear, free, drain and release loops.

Callback-time tracking changes can drop original held identities from the
validated batch. The actual collector appends those holds to the release
array separately; callback_hold_ownership and callback_hold_release prove
that additional ownership and release cut. This theorem concerns the
validated entries and never assumes a dropped hold disappeared.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, nat_eq_of_eq, nat_eq_refl, nat_eq_true
from pcc.proof.collection import Edge, Exact, inside, reclaimed
from pcc.proof.collector_batch import length
from pcc.proof.collector_budget import Budget, everything, pays_clearing, pays_freeing, pays_release
from pcc.proof.collector_clear import (
    Cleared, Clears, Lists, Pays, Tagged, clears_batch, cut, cut_free, drop, frees, head_false, joined, kids_alive, kids_dead, kids_of, rest_false, washed,
)
from pcc.proof.collector_disposal_source import (
    collect_clear, collect_clear_loop1, collect_drain, collect_drain_loop1, collect_free, collect_free_loop1, collect_release,
    collect_release_loop1,
)
from pcc.proof.collector_finish import (
    All, Drained, Drains, Let, Lets, Nodes, NodesEnd, NodesNext, Owed, Owes, Wiped, Wipes, drains_nodes, lets_go, not_flipped, size_of,
)
from pcc.proof.collector_free import Named, NamedEnd, NamedNext, Room, Swept, Sweeps, ahead, firm, frees_batch, joined_has, object_only
from pcc.proof.collector_ground import Keeps, Kept, Parted, first_or, last_or, touched
from pcc.proof.collector_hold import index_of, link_now, node_free, over
from pcc.proof.collector_plan import (
    Job, Laid, Lays, Plan, PlanBlank, PlanEnd, PlanFreed, PlanGone, PlanLeft, marks_stay, node_in, node_out, nodes_of, spread_of, trip_of,
    yard,
)
from pcc.proof.collector_refinement import (
    Index, Indexed, Layout, and_left_false, both_false, differ, look, step, true_is_false,
)
from pcc.proof.collector_progress import seen
from pcc.proof.collector_safety import Marked, closed, unowned, unrooted
from pcc.proof.collector_select import unmarked
from pcc.proof.collector_settle import (
    Fewer, Once, Settle, Spares, Split, after_all, freed_out, left_of, settled_counts, settled_good, stays_in,
)
from pcc.proof.collector_verdict import graph, listed
from pcc.proof.collector_worklist import usable_same
from pcc.proof.collector_yard import Objects, Stand, Standing, every, joins
from pcc.proof.heap_safety import Good, Heap, Sound, State as Heap_
from pcc.proof.memory import At, Bits, Count, Done, Flags, Gone, Link, Memory, Out, Ptr, State, World, bind, is_gone
from pcc.proof.prelude import (
    And, Both, Cons, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Refl, Tt, Unit, absurd, cong, subst, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, impossible, linear, nonneg, suc


def finishes(fuel: Nat, w: World, m: Memory, desk: Ptr, bag: Ptr, counted: And[Int, Int]) -> Out[Unit]:
    match counted:
        case Both(collected, survivors):
            return bind(collect_drain(fuel, w, m, collected, desk), lambda m: lambda _: collect_release(fuel, w, m, survivors, bag))


def disposes(fuel: Nat, w: World, m: Memory, count: Int, desk: Ptr, bag: Ptr) -> Out[Unit]:
    """The four loops in the order of the source. ``bag`` is the array that the source allocates for the survivors."""
    return bind(collect_clear(fuel, w, m, count, desk), lambda m: lambda _: bind(
        collect_free(fuel, w, m, nonneg(0), count, desk, nonneg(0), bag), lambda m: lambda counted: finishes(fuel, w, m, desk, bag, counted)
    ))


# -- who is freed ------------------------------------------------------------

def pick(o: Bool, a: Bool, l: Bool, f: Bool, u: Bool, same: Fn[Eq[a, True], Eq[f, u]], yes: Eq[u, True]) -> Eq[
    (o or a) or (l and f), o or ((a or l) and f)
]:
    match o, a:
        case (True, _):
            return Refl()
        case (False, False):
            return Refl()
        case (False, True):
            return sym(trans(same(Refl()), yes))


def skip(o: Bool, a: Bool, l: Bool, f: Bool, u: Bool, same: Fn[Eq[a, True], Eq[f, u]], no: Eq[u, False]) -> Eq[
    o or (l and f), o or ((a or l) and f)
]:
    match o, a, l:
        case (True, _, _):
            return Refl()
        case (False, False, _):
            return Refl()
        case (False, True, True):
            return Refl()
        case (False, True, False):
            return sym(trans(same(Refl()), no))


def nothing_more(o: Bool) -> Eq[o, o or False]:
    match o:
        case True:
            return Refl()
        case False:
            return Refl()


def final_is(
    j: Job, g: Fn[Nat, Flags], off: Fn[Nat, Bool], i: Nat, items: List[Maybe[Nat]], final: Fn[Nat, Bool],
    plan: Plan[j, g, off, i, items, final], v: Nat,
) -> Eq[final(v), off(v) or (listed(v, items) and j.freed(v))]:
    match items, plan:
        case (Nil(), PlanEnd()):
            return nothing_more(off(v))
        case (Cons(Nothing(), rest), PlanBlank(_, more)):
            return final_is(j, g, off, suc(i), rest, final, more, v)
        case (Cons(Nothing(), rest), PlanGone(_, _, _, _, _, _, more)):
            return final_is(j, g, off, suc(i), rest, final, more, v)
        case (Cons(Just(u), rest), PlanLeft(_, stays, _, more)):
            return trans(final_is(j, g, off, suc(i), rest, final, more, v), skip(
                off(v), v == u, listed(v, rest), j.freed(v), j.freed(u), lambda same: cong(lambda x: j.freed(x), nat_eq_true(v, u, same)), stays
            ))
        case (Cons(Just(u), rest), PlanFreed(_, goes, _, _, _, more)):
            return trans(final_is(j, g, joins(off, u), suc(i), rest, final, more, v), pick(
                off(v), v == u, listed(v, rest), j.freed(v), j.freed(u), lambda same: cong(lambda x: j.freed(x), nat_eq_true(v, u, same)), goes
            ))


def absorbed(l: Bool, f: Bool, e: Fn[Eq[f, True], Eq[l, True]]) -> Eq[l and f, f]:
    match l, f:
        case (True, _):
            return Refl()
        case (False, False):
            return Refl()
        case (False, True):
            return e(Refl())


# -- the nodes to drain ------------------------------------------------------

def nodes_end(k: Layout, freed: Fn[Nat, Bool], items: List[Maybe[Nat]], gone: Fn[Nat, Bool]) -> Fn[Nat, Bool]:
    """The blocks ``gone``, and the nodes of the freed objects."""
    match items:
        case Nil():
            return gone
        case Cons(Nothing(), rest):
            return nodes_end(k, freed, rest, gone)
        case Cons(Just(u), rest):
            return nodes_end(k, freed, rest, joins(gone, k.node(u)) if freed(u) else gone)


def end_yes(k: Layout, freed: Fn[Nat, Bool], rest: List[Maybe[Nat]], a: Fn[Nat, Bool], c: Fn[Nat, Bool], b: Bool, e: Eq[b, True]) -> Eq[
    nodes_end(k, freed, rest, a if b else c), nodes_end(k, freed, rest, a)
]:
    match e:
        case Refl():
            return Refl()


def end_no(k: Layout, freed: Fn[Nat, Bool], rest: List[Maybe[Nat]], a: Fn[Nat, Bool], c: Fn[Nat, Bool], b: Bool, e: Eq[b, False]) -> Eq[
    nodes_end(k, freed, rest, a if b else c), nodes_end(k, freed, rest, c)
]:
    match e:
        case Refl():
            return Refl()


def end_in(k: Layout, freed: Fn[Nat, Bool], u: Nat, rest: List[Maybe[Nat]], gone: Fn[Nat, Bool], yes: Eq[freed(u), True]) -> Eq[
    nodes_end(k, freed, Cons(Just(u), rest), gone), nodes_end(k, freed, rest, joins(gone, k.node(u)))
]:
    return end_yes(k, freed, rest, joins(gone, k.node(u)), gone, freed(u), yes)


def end_out(k: Layout, freed: Fn[Nat, Bool], u: Nat, rest: List[Maybe[Nat]], gone: Fn[Nat, Bool], no: Eq[freed(u), False]) -> Eq[
    nodes_end(k, freed, Cons(Just(u), rest), gone), nodes_end(k, freed, rest, gone)
]:
    return end_no(k, freed, rest, joins(gone, k.node(u)), gone, freed(u), no)


def Traced(k: Layout, off: Fn[Nat, Bool], gone: Fn[Nat, Bool]) -> Type:
    """The node of an object that is not freed yet has not ended."""
    return Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Eq[off(v), False], Eq[gone(k.node(v)), False]]]


def one_node(w: World, k: Layout, index: Indexed[w, k], u: Nat, v: Nat, tu: Eq[k.tracked(u), True], tv: Eq[k.tracked(v), True], no: Eq[
    v == u, False
]) -> Eq[k.node(v) == k.node(u), False]:
    match index:
        case Index(_, _, _, alone, _):
            return differ(k.node(v), k.node(u), lambda same: true_is_false(
                v == u, nat_eq_of_eq(v, u, alone(v)(u)(tv)(tu)(same)), no
            ))


def traced_on(
    w: World, k: Layout, index: Indexed[w, k], off: Fn[Nat, Bool], gone: Fn[Nat, Bool], u: Nat, tu: Eq[k.tracked(u), True],
    traced: Traced(k, off, gone),
) -> Traced(k, joins(off, u), joins(gone, k.node(u))):
    return lambda v: lambda tv: lambda e: both_false(
        gone(k.node(v)), k.node(v) == k.node(u), traced(v)(tv)(head_false(off(v), v == u, e)),
        one_node(w, k, index, u, v, tu, tv, rest_false(off(v), v == u, e)),
    )


def as_nodes(
    base: Memory, desk: Nat, off: Fn[Nat, Bool], xs: List[Nat], ys: List[Nat], end: Fn[Nat, Bool], end2: Fn[Nat, Bool], a: Eq[ys, xs],
    b: Eq[end2, end], nodes: Nodes[base, desk, off, xs, end],
) -> Nodes[base, desk, off, ys, end2]:
    match a, b:
        case (Refl(), Refl()):
            return nodes


def drain_of(
    j: Job, g: Fn[Nat, Flags], m: Memory, off: Fn[Nat, Bool], gone: Fn[Nat, Bool], i: Nat, items: List[Maybe[Nat]], final: Fn[Nat, Bool],
    index: Indexed[j.s.w, j.s.k],
    blocks: Pi[Nat, lambda i: Pi[Nat, lambda u: Fn[Laid[j, g, i, u], Eq[is_gone(m.heap(j.s.k.node(u))(0)), False]]]],
    traced: Traced(j.s.k, off, gone), plan: Plan[j, g, off, i, items, final],
) -> Nodes[m, j.desk, gone, nodes_of(j.s.k, j.freed, items), nodes_end(j.s.k, j.freed, items, gone)]:
    match items, plan:
        case (Nil(), PlanEnd()):
            return NodesEnd()
        case (Cons(Nothing(), rest), PlanBlank(_, more)):
            return drain_of(j, g, m, off, gone, suc(i), rest, final, index, blocks, traced, more)
        case (Cons(Nothing(), rest), PlanGone(_, _, _, _, _, _, more)):
            return drain_of(j, g, m, off, gone, suc(i), rest, final, index, blocks, traced, more)
        case (Cons(Just(u), rest), PlanLeft(_, stays, _, more)):
            return as_nodes(
                m, j.desk, gone, nodes_of(j.s.k, j.freed, rest), nodes_of(j.s.k, j.freed, Cons(Just(u), rest)),
                nodes_end(j.s.k, j.freed, rest, gone), nodes_end(j.s.k, j.freed, Cons(Just(u), rest), gone),
                node_out(j.s.k, j.freed, u, rest, stays), end_out(j.s.k, j.freed, u, rest, gone, stays),
                drain_of(j, g, m, off, gone, suc(i), rest, final, index, blocks, traced, more),
            )
        case (Cons(Just(u), rest), PlanFreed(laid, goes, _, fresh, _, more)):
            match laid:
                case Lays(known, word, owner, choice, node, away, thing, out):
                    return as_nodes(
                        m, j.desk, gone, Cons(j.s.k.node(u), nodes_of(j.s.k, j.freed, rest)), nodes_of(j.s.k, j.freed, Cons(Just(u), rest)),
                        nodes_end(j.s.k, j.freed, rest, joins(gone, j.s.k.node(u))), nodes_end(j.s.k, j.freed, Cons(Just(u), rest), gone),
                        node_in(j.s.k, j.freed, u, rest, goes), end_in(j.s.k, j.freed, u, rest, gone, goes),
                        NodesNext(
                            blocks(i)(u)(Lays(known, word, owner, choice, node, away, thing, out)),
                            head_false(j.s.k.node(u) == j.desk, j.s.k.node(u) == j.bag, away), traced(u)(known)(fresh),
                            drain_of(
                                j, g, m, joins(off, u), joins(gone, j.s.k.node(u)), suc(i), rest, final, index, blocks,
                                traced_on(j.s.w, j.s.k, index, off, gone, u, known, traced), more,
                            ),
                        ),
                    )


def at_point(f: Fn[Nat, Bool], g: Fn[Nat, Bool], b: Nat, e: Eq[f, g]) -> Eq[f(b), g(b)]:
    match e:
        case Refl():
            return Refl()


def no_node(
    j: Job, g: Fn[Nat, Flags], off: Fn[Nat, Bool], gone: Fn[Nat, Bool], i: Nat, items: List[Maybe[Nat]], final: Fn[Nat, Bool], b: Nat,
    other: Pi[Nat, lambda i: Pi[Nat, lambda u: Fn[Laid[j, g, i, u], Eq[b == j.s.k.node(u), False]]]], free: Eq[gone(b), False],
    plan: Plan[j, g, off, i, items, final],
) -> Eq[nodes_end(j.s.k, j.freed, items, gone)(b), False]:
    """A block that is the node of no member does not end with the nodes."""
    match items, plan:
        case (Nil(), PlanEnd()):
            return free
        case (Cons(Nothing(), rest), PlanBlank(_, more)):
            return no_node(j, g, off, gone, suc(i), rest, final, b, other, free, more)
        case (Cons(Nothing(), rest), PlanGone(_, _, _, _, _, _, more)):
            return no_node(j, g, off, gone, suc(i), rest, final, b, other, free, more)
        case (Cons(Just(u), rest), PlanLeft(_, stays, _, more)):
            return trans(at_point(
                nodes_end(j.s.k, j.freed, Cons(Just(u), rest), gone), nodes_end(j.s.k, j.freed, rest, gone), b,
                end_out(j.s.k, j.freed, u, rest, gone, stays),
            ), no_node(
                j, g, off, gone, suc(i), rest, final, b, other, free, more
            ))
        case (Cons(Just(u), rest), PlanFreed(laid, goes, _, _, _, more)):
            return trans(at_point(
                nodes_end(j.s.k, j.freed, Cons(Just(u), rest), gone), nodes_end(j.s.k, j.freed, rest, joins(gone, j.s.k.node(u))), b,
                end_in(j.s.k, j.freed, u, rest, gone, goes),
            ), no_node(
                j, g, joins(off, u), joins(gone, j.s.k.node(u)), suc(i), rest, final, b, other,
                both_false(gone(b), b == j.s.k.node(u), free, other(i)(u)(laid)), more,
            ))


def thing_no_node(j: Job, g: Fn[Nat, Flags], b: Nat, thing: Eq[j.s.thing(b), True], i: Nat, u: Nat, laid: Laid[j, g, i, u]) -> Eq[
    b == j.s.k.node(u), False
]:
    match laid:
        case Lays(_, _, _, _, node, _, _, _):
            return differ(b, j.s.k.node(u), lambda same: true_is_false(
                j.s.thing(b), thing, trans(cong(lambda x: j.s.thing(x), same), node)
            ))


def bag_no_node(j: Job, g: Fn[Nat, Flags], i: Nat, u: Nat, laid: Laid[j, g, i, u]) -> Eq[j.bag == j.s.k.node(u), False]:
    match laid:
        case Lays(_, _, _, _, _, away, _, _):
            return not_flipped(j.s.k.node(u), j.bag, rest_false(j.s.k.node(u) == j.desk, j.s.k.node(u) == j.bag, away))


# -- the objects to release --------------------------------------------------

def remains(thing: Fn[Nat, Bool], freed: Fn[Nat, Bool], v: Nat) -> Bool:
    return thing(v) and not freed(v)


def two_true(a: Bool, b: Bool, p: Eq[a, True], q: Eq[b, False]) -> Eq[a and not b, True]:
    match p, q:
        case (Refl(), Refl()):
            return Refl()


def stays_thing(j: Job, g: Fn[Nat, Flags], i: Nat, u: Nat, laid: Laid[j, g, i, u], stays: Eq[j.freed(u), False]) -> Eq[
    remains(j.s.thing, j.freed, u), True
]:
    match laid:
        case Lays(_, _, _, _, _, _, thing, _):
            return two_true(j.s.thing(u), j.freed(u), thing, stays)


def left_things(
    j: Job, g: Fn[Nat, Flags], off: Fn[Nat, Bool], i: Nat, items: List[Maybe[Nat]], final: Fn[Nat, Bool],
    plan: Plan[j, g, off, i, items, final],
) -> All(lambda v: remains(j.s.thing, j.freed, v), left_of(j.freed, items)):
    match items, plan:
        case (Nil(), PlanEnd()):
            return Refl()
        case (Cons(Nothing(), rest), PlanBlank(_, more)):
            return left_things(j, g, off, suc(i), rest, final, more)
        case (Cons(Nothing(), rest), PlanGone(_, _, _, _, _, _, more)):
            return left_things(j, g, off, suc(i), rest, final, more)
        case (Cons(Just(u), rest), PlanLeft(laid, stays, _, more)):
            return subst(
                lambda xs: All(lambda v: remains(j.s.thing, j.freed, v), xs), sym(stays_in(j.freed, u, rest, stays)),
                Both(stays_thing(j, g, i, u, laid, stays), left_things(j, g, off, suc(i), rest, final, more)),
            )
        case (Cons(Just(u), rest), PlanFreed(_, goes, _, _, _, more)):
            return subst(
                lambda xs: All(lambda v: remains(j.s.thing, j.freed, v), xs), sym(freed_out(j.freed, u, rest, goes)),
                left_things(j, g, joins(off, u), suc(i), rest, final, more),
            )


# -- enough steps ------------------------------------------------------------

class Enough[fuel: Nat, n: Nat](Data):
    pass


@dataclass(frozen=True)
class Spare[fuel: Nat, n: Nat](Enough[fuel, n]):
    more: Nat
    size: Eq[fuel, more + suc(n)]


def enough(spare: Nat, n: Nat, total: Nat, e: Eq[n <= total, True]) -> Enough[spare + suc(total), n]:
    match n:
        case 0:
            return Spare(spare + total, linear())
        case _:
            match total:
                case 0:
                    return impossible(e)
                case _:
                    match enough(spare, n - 1, total - 1, e):
                        case Spare(more, size):
                            return Spare(more, linear(size))


def grows(n: Nat, m: Nat, e: Eq[n <= m, True]) -> Eq[n <= suc(m), True]:
    return linear(e)


def fewer_nodes(k: Layout, freed: Fn[Nat, Bool], items: List[Maybe[Nat]]) -> Eq[size_of(nodes_of(k, freed, items)) <= length(items), True]:
    match items:
        case Nil():
            return Refl()
        case Cons(Nothing(), rest):
            return grows(size_of(nodes_of(k, freed, rest)), length(rest), fewer_nodes(k, freed, rest))
        case Cons(Just(u), rest):
            match look(freed(u)):
                case Inl(yes):
                    return trans(cong(lambda xs: size_of(xs) <= suc(length(rest)), node_in(k, freed, u, rest, yes)), fewer_nodes(k, freed, rest))
                case Inr(no):
                    return trans(cong(lambda xs: size_of(xs) <= suc(length(rest)), node_out(k, freed, u, rest, no)), grows(
                        size_of(nodes_of(k, freed, rest)), length(rest), fewer_nodes(k, freed, rest)
                    ))


def fewer_left_(freed: Fn[Nat, Bool], items: List[Maybe[Nat]]) -> Eq[size_of(left_of(freed, items)) <= length(items), True]:
    match items:
        case Nil():
            return Refl()
        case Cons(Nothing(), rest):
            return grows(size_of(left_of(freed, rest)), length(rest), fewer_left_(freed, rest))
        case Cons(Just(u), rest):
            match look(freed(u)):
                case Inl(yes):
                    return trans(cong(lambda xs: size_of(xs) <= suc(length(rest)), freed_out(freed, u, rest, yes)), grows(
                        size_of(left_of(freed, rest)), length(rest), fewer_left_(freed, rest)
                    ))
                case Inr(no):
                    return trans(cong(lambda xs: size_of(xs) <= suc(length(rest)), stays_in(freed, u, rest, no)), fewer_left_(freed, rest))


def one_up(a: Nat, c: Nat, n: Nat, e: Eq[a, suc(c) + n]) -> Eq[a, c + suc(n)]:
    return linear(e)


def ahead_is(c: Nat, xs: List[Nat]) -> Eq[ahead(c, xs), c + size_of(xs)]:
    match xs:
        case Nil():
            return Refl()
        case Cons(_, rest):
            return one_up(ahead(suc(c), rest), c, size_of(rest), ahead_is(suc(c), rest))


def first_listed(u: Nat, rest: List[Maybe[Nat]]) -> Eq[listed(u, Cons(Just(u), rest)), True]:
    return first_or(u == u, listed(u, rest), nat_eq_refl(u))


def later_listed(v: Nat, u: Nat, rest: List[Maybe[Nat]], e: Eq[listed(v, rest), True]) -> Eq[listed(v, Cons(Just(u), rest)), True]:
    return last_or(v == u, listed(v, rest), e)


def kids_agree(d: Fn[Nat, Bool], e: Fn[Nat, Bool], refs: Fn[Nat, List[Nat]], items: List[Maybe[Nat]], same: Pi[Nat, lambda v: Fn[
    Eq[listed(v, items), True], Eq[d(v), e(v)]
]]) -> Eq[kids_of(d, refs, items), kids_of(e, refs, items)]:
    match items:
        case Nil():
            return Refl()
        case Cons(Nothing(), rest):
            return kids_agree(d, e, refs, rest, same)
        case Cons(Just(u), rest):
            match look(e(u)):
                case Inl(yes):
                    return trans(kids_dead(d, refs, u, rest, trans(same(u)(first_listed(u, rest)), yes)), trans(
                        cong(lambda ks: joined(refs(u), ks), kids_agree(d, e, refs, rest, lambda v: lambda l: same(v)(later_listed(v, u, rest, l)))),
                        sym(kids_dead(e, refs, u, rest, yes)),
                    ))
                case Inr(no):
                    return trans(kids_alive(d, refs, u, rest, trans(same(u)(first_listed(u, rest)), no)), trans(
                        kids_agree(d, e, refs, rest, lambda v: lambda l: same(v)(later_listed(v, u, rest, l))),
                        sym(kids_alive(e, refs, u, rest, no)),
                    ))


# -- from end to end ---------------------------------------------------------

class Retired[j: Job, g: Fn[Nat, Flags], items: List[Maybe[Nat]], h: Heap, out: Out[Unit]](Data):
    pass


@dataclass(frozen=True)
class Retires[j: Job, g: Fn[Nat, Flags], items: List[Maybe[Nat]], h: Heap, out: Out[Unit]](Retired[j, g, items, h, out]):
    """``out`` is a normal end in the state ``h`` of the model.

    The storage of the freed objects and of their nodes has ended, every other
    object has the count of ``h``, and no word changed that the disposal does
    not own.
    """

    after: Memory
    ended: Eq[out, Done(after, Tt())]
    counted: Pi[Nat, lambda v: Fn[Eq[j.s.thing(v), True], Eq[j.freed(v), False], Eq[after.heap(v)(0), Count(nonneg(h.counts(v)))]]]
    freed: Pi[Nat, lambda v: Pi[Nat, lambda o: Fn[Eq[j.freed(v), True], Eq[after.heap(v)(o), Gone()]]]]
    drained: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[
        Eq[nodes_end(j.s.k, j.freed, items, lambda _: False)(b), True], Eq[after.heap(b)(o), Gone()]
    ]]]
    same: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[
        Eq[j.freed(b), False], Eq[nodes_end(j.s.k, j.freed, items, lambda _: False)(b), False],
        Eq[(j.s.thing(b) and o == 0) or (b == j.desk or b == j.bag), False], Eq[touched(j.s, b, o), False],
        Eq[after.heap(b)(o), j.s.base.heap(b)(o)],
    ]]]
    names: Pi[Nat, lambda x: Eq[after.globals(x), j.s.base.globals(x)]]
    next: Eq[after.next, j.s.base.next]
    sound: Sound[h]


def wiped_already(m: Memory) -> Wiped[m, lambda _: False, m]:
    return Wipes(lambda b: lambda o: lambda e: Refl(), lambda b: lambda o: lambda e: absurd(true_is_false(False, e, Refl())), lambda x: Refl(), Refl())


def named_after(
    base: Memory, off: Fn[Nat, Bool], m: Memory, b: Nat, start: Nat, i: Nat, xs: List[Nat], stays: Eq[off(b), False], wiped: Wiped[base, off, m],
    named: Named[base, b, start, i, xs],
) -> Named[m, b, start, i, xs]:
    match xs, named:
        case (Nil(), NamedEnd()):
            return NamedEnd()
        case (Cons(x, rest), NamedNext(word, more)):
            match wiped:
                case Wipes(same, ended, names, next):
                    return NamedNext(trans(same(b)(start + i * 8)(stays), word), named_after(
                        base, off, m, b, start, suc(i), rest, stays, Wipes(same, ended, names, next), more
                    ))


def free_run(
    fuel: Nat, w: World, m: Memory, count: Int, desk: Ptr, bag: Ptr, m1: Memory, m2: Memory, m3: Memory, m4: Memory, c: Nat, n: Nat,
    clears: Eq[collect_clear(fuel, w, m, count, desk), Done(m1, Tt())],
    frees_: Eq[collect_free(fuel, w, m1, nonneg(0), count, desk, nonneg(0), bag), Done(m2, Both(nonneg(c), nonneg(n)))],
    drains: Eq[collect_drain(fuel, w, m2, nonneg(c), desk), Done(m3, Tt())],
    lets: Eq[collect_release(fuel, w, m3, nonneg(n), bag), Done(m4, Tt())],
) -> Eq[disposes(fuel, w, m, count, desk, bag), Done(m4, Tt())]:
    return step(clears, step(frees_, step(drains, lets)))


def drained_run(w: World, m: Memory, base: Memory, end: Fn[Nat, Bool], desk: Nat, start: Nat, i: Nat, total: Nat, nodes: List[Nat], fuel: Nat,
                e: Enough[fuel, size_of(nodes)], named: Named[base, desk, start, i, nodes], blocks: Nodes[base, desk, lambda _: False, nodes, end],
                wiped: Wiped[base, lambda _: False, m], size: Eq[total, i + size_of(nodes)]) -> Drained[
    base, end, collect_drain_loop1(fuel, w, m, nonneg(total), At(desk, start), nonneg(i))
]:
    match e:
        case Spare(more, size_):
            match size_:
                case Refl():
                    return drains_nodes(
                        w, base, lambda _: False, end, m, desk, start, i, total, nodes, more, named, blocks, wiped, Refl(), size
                    )


def released_run(w: World, thing: Fn[Nat, Bool], base: Memory, counts: Fn[Nat, Nat], m: Memory, bag: Nat, total: Nat, left: List[Nat],
                 fuel: Nat, e: Enough[fuel, size_of(left)], named: Named[base, bag, 0, 0, left], things: All(thing, left),
                 owed: Owed[thing, base, counts, m], no_bag: Eq[thing(bag), False], pays: Pays(lambda v: every(v), counts, left),
                 size: Eq[total, 0 + size_of(left)]) -> Let[
    thing, base, drop(lambda v: every(v), counts, left), collect_release_loop1(fuel, w, m, nonneg(total), At(bag, 0), nonneg(0))
]:
    match e:
        case Spare(more, size_):
            match size_:
                case Refl():
                    return lets_go(w, thing, base, counts, m, bag, 0, 0, total, left, more, named, things, owed, no_bag, pays, size)


def loop_drain(fuel: Nat, w: World, m: Memory, c: Int, desk: Ptr, after: Memory, e: Eq[
    collect_drain_loop1(fuel, w, m, c, desk, nonneg(0)), Done(after, Tt())
]) -> Eq[collect_drain(fuel, w, m, c, desk), Done(after, Tt())]:
    return step(e, Refl())


def loop_release(fuel: Nat, w: World, m: Memory, n: Int, bag: Ptr, after: Memory, e: Eq[
    collect_release_loop1(fuel, w, m, n, bag, nonneg(0)), Done(after, Tt())
]) -> Eq[collect_release(fuel, w, m, n, bag), Done(after, Tt())]:
    return step(e, Refl())


def loop_clear(fuel: Nat, w: World, m: Memory, count: Int, desk: Ptr, after: Memory, e: Eq[
    collect_clear_loop1(fuel, w, m, count, desk, nonneg(0)), Done(after, Tt())
]) -> Eq[collect_clear(fuel, w, m, count, desk), Done(after, Tt())]:
    return step(e, Refl())


def loop_free(fuel: Nat, w: World, m: Memory, count: Int, desk: Ptr, bag: Ptr, after: Memory, both_: And[Int, Int], e: Eq[
    collect_free_loop1(fuel, w, m, nonneg(0), count, desk, nonneg(0), bag, nonneg(0)), Done(after, both_)
]) -> Eq[collect_free(fuel, w, m, nonneg(0), count, desk, nonneg(0), bag), Done(after, both_)]:
    return step(e, Refl())


def block_stays(
    j: Job, g: Fn[Nat, Flags], now: Fn[Nat, Flags], counts: Fn[Nat, Nat], later: Fn[Nat, Nat], m1: Memory, m2: Memory, final: Fn[Nat, Bool],
    apart: Parted[j.s], kept: Kept[cut(j.s, j.cleared), now, counts, m1], standing: Standing[yard(j, m1), final, final, later, m2],
    objects: Pi[Nat, lambda v: Fn[Eq[final(v), True], Eq[j.s.thing(v), True]]], i: Nat, u: Nat, laid: Laid[j, g, i, u],
) -> Eq[is_gone(m2.heap(j.s.k.node(u))(0)), False]:
    """The freeing loop leaves the storage of the nodes."""
    match laid:
        case Lays(known, _, owner, _, node, away, _, _):
            return cong(lambda c: is_gone(c), firm(
                yard(j, m1), final, final, later, m2, j.s.k.node(u), 0, Link(At(u, 0)), standing,
                object_only(yard(j, m1), final, j.s.k.node(u), objects, node),
                both_false(
                    j.s.thing(j.s.k.node(u)) and 0 == 0, j.s.k.node(u) == j.desk or j.s.k.node(u) == j.bag,
                    and_left_false(j.s.thing(j.s.k.node(u)), 0 == 0, node), away,
                ),
                link_now(
                    cut(j.s, j.cleared), now, counts, m1, j.s.k.node(u), 0, Link(At(u, 0)), kept,
                    cut_free(j.s, j.cleared, j.s.k.node(u), 0, node_free(j.s, j.s.k.node(u), apart, index_of(j.s, apart, u, known))), owner,
                ),
            ))


def laid_thing(j: Job, g: Fn[Nat, Flags], i: Nat, u: Nat, laid: Laid[j, g, i, u]) -> Eq[j.s.thing(u), True]:
    match laid:
        case Lays(_, _, _, _, _, _, thing, _):
            return thing


def things_final(j: Job, g: Fn[Nat, Flags], off: Fn[Nat, Bool], i: Nat, items: List[Maybe[Nat]], final: Fn[Nat, Bool], v: Nat,
                 before: Fn[Eq[off(v), True], Eq[j.s.thing(v), True]], plan: Plan[j, g, off, i, items, final], e: Eq[final(v), True]) -> Eq[
    j.s.thing(v), True
]:
    """Only objects are freed."""
    match items, plan:
        case (Nil(), PlanEnd()):
            return before(e)
        case (Cons(Nothing(), rest), PlanBlank(_, more)):
            return things_final(j, g, off, suc(i), rest, final, v, before, more, e)
        case (Cons(Nothing(), rest), PlanGone(_, _, _, _, _, _, more)):
            return things_final(j, g, off, suc(i), rest, final, v, before, more, e)
        case (Cons(Just(u), rest), PlanLeft(_, _, _, more)):
            return things_final(j, g, off, suc(i), rest, final, v, before, more, e)
        case (Cons(Just(u), rest), PlanFreed(laid, _, _, _, _, more)):
            return things_final(j, g, joins(off, u), suc(i), rest, final, v, lambda now: joined_has(
                off(v), v == u, j.s.thing(v), True, before,
                lambda same: trans(cong(lambda x: j.s.thing(x), nat_eq_true(v, u, same)), laid_thing(j, g, i, u, laid)), now,
            ), more, e)


def nothing(b: Nat, o: Nat) -> Bool:
    return False


class Deal(Data):
    """What one collection disposes of, as the verdict left it."""


@dataclass(frozen=True)
class Dealt(Deal):
    j: Job
    active: Flags
    g: Fn[Nat, Flags]
    counts: Fn[Nat, Nat]
    m: Memory
    live: Fn[Nat, Bool]
    owners: Fn[Nat, Nat]
    rooted: Fn[Nat, Bool]
    finalized: Fn[Nat, Bool]
    refs: Fn[Nat, List[Nat]]
    owned: Fn[Nat, List[Nat]]
    items: List[Maybe[Nat]]
    others: List[Edge]
    final: Fn[Nat, Bool]
    spare: Nat


def doomed(d: Deal, v: Nat) -> Bool:
    """The object is in the batch and the verdict left it without a mark."""
    return reclaimed(lambda u: listed(u, d.items), lambda u: seen(d.g(u)), v)


def before(d: Deal) -> Heap:
    """The model's heap that the verdict judged."""
    return Heap_(d.live, d.owners, d.counts, lambda v: listed(v, d.items), d.rooted, graph(d.refs, d.items, d.others))


def after(d: Deal) -> Heap:
    """The model's heap once the batch is disposed of."""
    return Settle(d.live, d.owners, d.counts, d.rooted, lambda v: doomed(d, v), d.j.freed, d.refs, d.owned, d.j.bases, d.items, d.others)


class Ready[d: Deal](Data):
    """The memory and the verdict fit the model."""


@dataclass(frozen=True)
class Readies[d: Deal](Ready[d]):
    apart: Parted[d.j.s]
    index: Indexed[d.j.s.w, d.j.s.k]
    kept: Kept[cut(d.j.s, lambda b: lambda o: nothing(b, o)), d.g, d.counts, d.m]
    tags: Tagged[d.j.s, d.j.kind]
    subset: Eq[d.j.s.base.globals(0), State(d.active)]
    lists: Lists[d.j.s, d.owned, lambda v: unmarked(d.g(v)), lambda b: lambda o: nothing(b, o), d.items, d.j.cleared]
    plan: Plan[d.j, d.g, lambda _: False, 0, d.items, d.final]
    dies: Pi[Nat, lambda v: Eq[frees(d.j.s.k, d.active, d.g, d.j.kind, v), d.j.freed(v)]]
    less: Pi[Nat, lambda v: Fn[Eq[d.j.freed(v), True], Eq[doomed(d, v), True]]]
    desk: Pi[Nat, lambda o: Eq[touched(d.j.s, d.j.desk, o), False]]
    bag: Pi[Nat, lambda o: Eq[touched(d.j.s, d.j.bag, o), False]]
    no_desk: Eq[d.j.s.thing(d.j.desk), False]
    no_bag: Eq[d.j.s.thing(d.j.bag), False]
    two: Eq[d.j.desk == d.j.bag, False]
    room: Room(d.j.desk, d.j.start, length(d.items), d.j.s.base)
    space: Room(d.j.bag, 0, length(d.items), d.j.s.base)
    good: Sound[before(d)]
    split: Split(d.refs, d.owned, d.j.bases)
    fewer: Fewer(d.j.bases, d.refs)
    spares: Spares(d.j.bases, d.j.freed)
    none: Pi[Nat, lambda v: Eq[inside(lambda u: listed(u, d.items), d.others, v), 0]]
    once: Once(d.items)
    done: Marked[
        lambda v: listed(v, d.items), graph(d.refs, d.items, d.others), d.counts, lambda v: listed(v, d.items), d.rooted, d.finalized,
        lambda v: seen(d.g(v)),
    ]


def unseen(f: Flags) -> Eq[unmarked(f), not seen(f)]:
    match f:
        case Bits(b0, _, _, _, _, _, _):
            match b0:
                case True:
                    return Refl()
                case False:
                    return Refl()


def in_batch(l: Bool, a: Bool, b: Bool, e: Eq[l, True], same: Eq[a, b]) -> Eq[a, l and b]:
    match e:
        case Refl():
            return same


def judged(d: Deal, v: Nat, e: Eq[listed(v, d.items), True]) -> Eq[unmarked(d.g(v)), doomed(d, v)]:
    return in_batch(listed(v, d.items), unmarked(d.g(v)), not seen(d.g(v)), e, unseen(d.g(v)))


def chosen(d: Deal, v: Nat, e: Eq[doomed(d, v), True]) -> Eq[listed(v, d.items), True]:
    return band_left(listed(v, d.items), not seen(d.g(v)), e)


def now(d: Deal) -> Fn[Nat, Flags]:
    return over(lambda f: washed(f), d.g, d.items)


def once_less(d: Deal) -> Fn[Nat, Nat]:
    """The counts after the clearing."""
    return drop(d.j.freed, d.counts, kids_of(lambda v: doomed(d, v), d.owned, d.items))


def twice_less(d: Deal) -> Fn[Nat, Nat]:
    """The counts after the freeing."""
    return drop(lambda v: every(v), once_less(d), kids_of(d.j.freed, d.j.bases, d.items))


def fuel_of(d: Deal) -> Nat:
    return d.spare + suc(length(d.items))


def empty_nodes(d: Deal) -> Fn[Nat, Bool]:
    """The nodes that the drain ends."""
    return nodes_end(d.j.s.k, d.j.freed, d.items, lambda _: False)


def exact_of(h: Heap, good: Sound[h]) -> Exact(h.edges, h.owners, h.counts, h.held):
    match good:
        case Good(exact, _, _, _, _, _):
            return exact


def budget_of(d: Deal, r: Ready[d]) -> Budget(lambda v: doomed(d, v), d.j.freed, d.counts, d.owned, d.j.bases, d.items):
    return lambda v: everything(
        d.owners, d.counts, lambda v: doomed(d, v), d.j.freed, d.refs, d.owned, d.j.bases, d.items, d.others, exact_of(before(d), r.good), r.split, r.less,
        lambda v: lambda e: chosen(d, v, e), r.none, v,
    )


def final_freed(d: Deal, r: Ready[d], v: Nat) -> Eq[d.final(v), d.j.freed(v)]:
    return trans(final_is(d.j, d.g, lambda _: False, 0, d.items, d.final, r.plan, v), absorbed(
        listed(v, d.items), d.j.freed(v), lambda e: chosen(d, v, r.less(v)(e))
    ))


def clear_stage(d: Deal, r: Ready[d]) -> Cleared[
    d.j.s, d.j.cleared, now(d), once_less(d),
    collect_clear_loop1(fuel_of(d), d.j.s.w, d.m, nonneg(length(d.items)), At(d.j.desk, d.j.start), nonneg(0)),
]:
    return subst(
        lambda ks: Cleared[
            d.j.s, d.j.cleared, now(d), drop(d.j.freed, d.counts, ks),
            collect_clear_loop1(fuel_of(d), d.j.s.w, d.m, nonneg(length(d.items)), At(d.j.desk, d.j.start), nonneg(0)),
        ],
        kids_agree(lambda v: unmarked(d.g(v)), lambda v: doomed(d, v), d.owned, d.items, lambda v: lambda e: judged(d, v, e)),
        clears_batch(
            d.j.s, lambda b: lambda o: nothing(b, o), d.j.cleared, d.active, d.g, d.j.kind, d.counts, d.m, d.j.desk, d.j.start, 0,
            length(d.items), d.items, d.spare, d.owned, lambda v: unmarked(d.g(v)), d.j.freed, r.apart, r.desk,
            spread_of(d.j, d.g, lambda _: False, 0, d.items, d.final, r.plan), r.kept, r.lists, r.subset, r.tags, lambda v: Refl(), r.dies,
            subst(
                lambda ks: Pays(d.j.freed, d.counts, ks), sym(kids_agree(lambda v: unmarked(d.g(v)), lambda v: doomed(d, v), d.owned, d.items, lambda v: lambda e: judged(d, v, e))),
                pays_clearing(lambda v: doomed(d, v), d.j.freed, d.counts, d.owned, d.j.bases, d.items, budget_of(d, r)),
            ),
            linear(),
        ),
    )


def base_word(d: Deal, r: Ready[d], m1: Memory, kept: Kept[cut(d.j.s, d.j.cleared), now(d), once_less(d), m1], b: Nat, o: Nat, e: Eq[
    touched(d.j.s, b, o), False
]) -> Eq[m1.heap(b)(o), d.j.s.base.heap(b)(o)]:
    return link_now(
        cut(d.j.s, d.j.cleared), now(d), once_less(d), m1, b, o, d.j.s.base.heap(b)(o), kept, cut_free(d.j.s, d.j.cleared, b, o, e), Refl()
    )


def room_now(
    d: Deal, r: Ready[d], m1: Memory, kept: Kept[cut(d.j.s, d.j.cleared), now(d), once_less(d), m1], b: Nat, start: Nat,
    free: Pi[Nat, lambda o: Eq[touched(d.j.s, b, o), False]], room: Room(b, start, length(d.items), d.j.s.base),
) -> Room(b, start, length(d.items), m1):
    return lambda i: lambda e: usable_same(
        m1.heap(b)(start + i * 8), d.j.s.base.heap(b)(start + i * 8), base_word(d, r, m1, kept, b, start + i * 8, free(start + i * 8)), room(i)(e)
    )


def fresh_yard(d: Deal, m1: Memory, kept: Kept[cut(d.j.s, d.j.cleared), now(d), once_less(d), m1]) -> Standing[
    yard(d.j, m1), lambda _: False, lambda _: False, once_less(d), m1
]:
    match kept:
        case Keeps(_, counted, _, _, _, _):
            return Stand(
                lambda v: lambda t: lambda e: counted(v)(t), lambda b: lambda o: lambda e: Refl(),
                lambda b: lambda o: lambda e: absurd(true_is_false(False, e, Refl())), lambda x: Refl(), Refl(),
            )


def free_stage(d: Deal, r: Ready[d], m1: Memory, kept: Kept[cut(d.j.s, d.j.cleared), now(d), once_less(d), m1]) -> Swept[
    yard(d.j, m1), d.final, twice_less(d), d.j.start, 0, 0, 0, nodes_of(d.j.s.k, d.j.freed, d.items), left_of(d.j.freed, d.items), m1,
    collect_free_loop1(
        fuel_of(d), d.j.s.w, m1, nonneg(0), nonneg(length(d.items)), At(d.j.desk, d.j.start), nonneg(0), At(d.j.bag, 0), nonneg(0)
    ),
]:
    return frees_batch(
        yard(d.j, m1), d.j.start, 0, now(d), lambda _: False, d.final, once_less(d), m1, 0, length(d.items), 0, 0, d.items,
        nodes_of(d.j.s.k, d.j.freed, d.items), left_of(d.j.freed, d.items), kids_of(d.j.freed, d.j.bases, d.items), d.spare,
        fresh_yard(d, m1, kept), lambda i: lambda e: Refl(), lambda i: lambda e: Refl(),
        lambda v: lambda e: absurd(true_is_false(False, e, Refl())), lambda v: lambda e: absurd(true_is_false(False, e, Refl())),
        room_now(d, r, m1, kept, d.j.desk, d.j.start, r.desk, r.room), room_now(d, r, m1, kept, d.j.bag, 0, r.bag, r.space),
        r.no_desk, r.no_bag, r.two,
        trip_of(
            d.j, d.g, now(d), once_less(d), m1, lambda _: False, 0, d.items, d.final, r.apart, r.tags, r.desk, kept,
            lambda v: marks_stay(d.g, d.items, v), r.plan,
        ),
        pays_freeing(lambda v: doomed(d, v), d.j.freed, d.counts, d.owned, d.j.bases, d.items, budget_of(d, r)), linear(), Refl(), Refl(),
    )


def final_things(d: Deal, r: Ready[d], m1: Memory) -> Objects(yard(d.j, m1), d.final):
    return lambda v: lambda e: things_final(
        d.j, d.g, lambda _: False, 0, d.items, d.final, v, lambda now: absurd(true_is_false(False, now, Refl())), r.plan, e
    )


def no_node_ends(d: Deal, r: Ready[d], b: Nat, other: Pi[Nat, lambda i: Pi[Nat, lambda u: Fn[Laid[d.j, d.g, i, u], Eq[
    b == d.j.s.k.node(u), False
]]]]) -> Eq[empty_nodes(d)(b), False]:
    return no_node(d.j, d.g, lambda _: False, lambda _: False, 0, d.items, d.final, b, other, Refl(), r.plan)


def thing_stays(d: Deal, r: Ready[d], b: Nat, t: Eq[d.j.s.thing(b), True]) -> Eq[empty_nodes(d)(b), False]:
    return no_node_ends(d, r, b, lambda i: lambda u: lambda laid: thing_no_node(d.j, d.g, b, t, i, u, laid))


def bag_stays(d: Deal, r: Ready[d]) -> Eq[empty_nodes(d)(d.j.bag), False]:
    return no_node_ends(d, r, d.j.bag, lambda i: lambda u: lambda laid: bag_no_node(d.j, d.g, i, u, laid))


def nodes_total(k: Layout, freed: Fn[Nat, Bool], items: List[Maybe[Nat]]) -> Eq[
    ahead(0, nodes_of(k, freed, items)), 0 + size_of(nodes_of(k, freed, items))
]:
    return ahead_is(0, nodes_of(k, freed, items))


def drain_stage(
    d: Deal, r: Ready[d], m1: Memory, m2: Memory, kept: Kept[cut(d.j.s, d.j.cleared), now(d), once_less(d), m1],
    standing: Standing[yard(d.j, m1), d.final, d.final, twice_less(d), m2],
    named: Named[m2, d.j.desk, d.j.start, 0, nodes_of(d.j.s.k, d.j.freed, d.items)],
) -> Drained[m2, empty_nodes(d), collect_drain_loop1(
    fuel_of(d), d.j.s.w, m2, nonneg(ahead(0, nodes_of(d.j.s.k, d.j.freed, d.items))), At(d.j.desk, d.j.start), nonneg(0)
)]:
    return drained_run(
        d.j.s.w, m2, m2, empty_nodes(d), d.j.desk, d.j.start, 0, ahead(0, nodes_of(d.j.s.k, d.j.freed, d.items)),
        nodes_of(d.j.s.k, d.j.freed, d.items), fuel_of(d),
        enough(d.spare, size_of(nodes_of(d.j.s.k, d.j.freed, d.items)), length(d.items), fewer_nodes(d.j.s.k, d.j.freed, d.items)), named,
        drain_of(
            d.j, d.g, m2, lambda _: False, lambda _: False, 0, d.items, d.final, r.index,
            lambda i: lambda u: lambda laid: block_stays(
                d.j, d.g, now(d), once_less(d), twice_less(d), m1, m2, d.final, r.apart, kept, standing, final_things(d, r, m1), i, u, laid
            ),
            lambda v: lambda t: lambda e: Refl(), r.plan,
        ),
        wiped_already(m2), nodes_total(d.j.s.k, d.j.freed, d.items),
    )


def not_true_left(a: Bool, b: Bool, e: Eq[a and not b, True]) -> Eq[a, True]:
    match a:
        case True:
            return Refl()
        case False:
            return impossible(e)


def not_true_right(a: Bool, b: Bool, e: Eq[a and not b, True]) -> Eq[b, False]:
    match a, b:
        case (True, False):
            return Refl()
        case (True, True):
            return sym(e)
        case (False, _):
            return impossible(e)


def count_kept(
    d: Deal, r: Ready[d], m1: Memory, m2: Memory, m3: Memory, standing: Standing[yard(d.j, m1), d.final, d.final, twice_less(d), m2],
    wiped: Wiped[m2, empty_nodes(d), m3], v: Nat, e: Eq[remains(d.j.s.thing, d.j.freed, v), True],
) -> Eq[m3.heap(v)(0), Count(nonneg(twice_less(d)(v)))]:
    match standing, wiped:
        case (Stand(counted, _, _, _, _), Wipes(same, _, _, _)):
            return trans(
                same(v)(0)(thing_stays(d, r, v, not_true_left(d.j.s.thing(v), d.j.freed(v), e))),
                counted(v)(not_true_left(d.j.s.thing(v), d.j.freed(v), e))(
                    trans(final_freed(d, r, v), not_true_right(d.j.s.thing(v), d.j.freed(v), e))
                ),
            )


def release_stage(
    d: Deal, r: Ready[d], m1: Memory, m2: Memory, m3: Memory, standing: Standing[yard(d.j, m1), d.final, d.final, twice_less(d), m2],
    wiped: Wiped[m2, empty_nodes(d), m3], named: Named[m2, d.j.bag, 0, 0, left_of(d.j.freed, d.items)],
) -> Let[
    lambda v: remains(d.j.s.thing, d.j.freed, v), m3, after_all(lambda v: doomed(d, v), d.j.freed, d.counts, d.owned, d.j.bases, d.items),
    collect_release_loop1(fuel_of(d), d.j.s.w, m3, nonneg(ahead(0, left_of(d.j.freed, d.items))), At(d.j.bag, 0), nonneg(0)),
]:
    return released_run(
        d.j.s.w, lambda v: remains(d.j.s.thing, d.j.freed, v), m3, twice_less(d), m3, d.j.bag, ahead(0, left_of(d.j.freed, d.items)),
        left_of(d.j.freed, d.items), fuel_of(d),
        enough(d.spare, size_of(left_of(d.j.freed, d.items)), length(d.items), fewer_left_(d.j.freed, d.items)),
        named_after(m2, empty_nodes(d), m3, d.j.bag, 0, 0, left_of(d.j.freed, d.items), bag_stays(d, r), wiped, named),
        left_things(d.j, d.g, lambda _: False, 0, d.items, d.final, r.plan),
        Owes(
            lambda v: lambda e: count_kept(d, r, m1, m2, m3, standing, wiped, v, e), lambda b: lambda o: lambda e: Refl(), lambda x: Refl(),
            Refl(),
        ),
        and_left_false(d.j.s.thing(d.j.bag), not d.j.freed(d.j.bag), r.no_bag),
        pays_release(lambda v: doomed(d, v), d.j.freed, d.counts, d.owned, d.j.bases, d.items, budget_of(d, r), r.once),
        ahead_is(0, left_of(d.j.freed, d.items)),
    )


def run_of(d: Deal) -> Out[Unit]:
    """The source, on the memory and the arrays of the deal."""
    return disposes(fuel_of(d), d.j.s.w, d.m, nonneg(length(d.items)), At(d.j.desk, d.j.start), At(d.j.bag, 0))


def first_apart(a: Bool, b: Bool, c: Bool, e: Eq[(a and c) or b, False]) -> Eq[a and c, False]:
    return head_false(a and c, b, e)


def not_released(a: Bool, f: Bool, c: Bool, e: Eq[a and c, False]) -> Eq[(a and not f) and c, False]:
    match a, f:
        case (True, True):
            return Refl()
        case (True, False):
            return e
        case (False, _):
            return Refl()


def not_released_freed(a: Bool, f: Bool, c: Bool, e: Eq[f, True]) -> Eq[(a and not f) and c, False]:
    match a, e:
        case (True, Refl()):
            return Refl()
        case (False, Refl()):
            return Refl()


def node_no_thing(d: Deal, r: Ready[d], b: Nat, e: Eq[empty_nodes(d)(b), True]) -> Eq[d.j.s.thing(b), False]:
    match look(d.j.s.thing(b)):
        case Inl(t):
            return absurd(true_is_false(empty_nodes(d)(b), e, thing_stays(d, r, b, t)))
        case Inr(no):
            return no


def retires(
    d: Deal, r: Ready[d], m1: Memory, m2: Memory, m3: Memory, m4: Memory,
    kept: Kept[cut(d.j.s, d.j.cleared), now(d), once_less(d), m1],
    standing: Standing[yard(d.j, m1), d.final, d.final, twice_less(d), m2], wiped: Wiped[m2, empty_nodes(d), m3],
    owed: Owed[
        lambda v: remains(d.j.s.thing, d.j.freed, v), m3, after_all(lambda v: doomed(d, v), d.j.freed, d.counts, d.owned, d.j.bases, d.items), m4
    ],
    runs: Eq[run_of(d), Done(m4, Tt())],
) -> Retired[d.j, d.g, d.items, after(d), run_of(d)]:
    match kept, standing, wiped, owed:
        case (Keeps(_, _, _, kept_names, kept_next, _), Stand(_, same2, ended2, names2, next2), Wipes(same3, ended3, names3, next3),
              Owes(counted4, same4, names4, next4)):
            return Retires(
                m4, runs,
                lambda v: lambda t: lambda no: trans(
                    counted4(v)(two_true(d.j.s.thing(v), d.j.freed(v), t, no)),
                    cong(lambda n: Count(nonneg(n)), settled_counts(
                        d.live, d.owners, d.counts, d.rooted, lambda v: doomed(d, v), d.j.freed, d.refs, d.owned, d.j.bases, d.items, d.others, r.less,
                        lambda v: lambda e: chosen(d, v, e), r.none, r.once, v, no,
                    )),
                ),
                lambda v: lambda o: lambda yes: trans(
                    same4(v)(o)(not_released_freed(d.j.s.thing(v), d.j.freed(v), o == 0, yes)),
                    trans(
                        same3(v)(o)(thing_stays(d, r, v, final_things(d, r, m1)(v)(trans(final_freed(d, r, v), yes)))),
                        ended2(v)(o)(trans(final_freed(d, r, v), yes)),
                    ),
                ),
                lambda b: lambda o: lambda e: trans(
                    same4(b)(o)(not_released(d.j.s.thing(b), d.j.freed(b), o == 0, and_left_false(d.j.s.thing(b), o == 0, node_no_thing(d, r, b, e)))),
                    ended3(b)(o)(e),
                ),
                lambda b: lambda o: lambda no: lambda no_node_: lambda apart: lambda free: trans(
                    same4(b)(o)(not_released(d.j.s.thing(b), d.j.freed(b), o == 0, first_apart(
                        d.j.s.thing(b), b == d.j.desk or b == d.j.bag, o == 0, apart
                    ))),
                    trans(same3(b)(o)(no_node_), trans(
                        same2(b)(o)(both_false(
                            d.final(b), (d.j.s.thing(b) and o == 0) or (b == d.j.desk or b == d.j.bag), trans(final_freed(d, r, b), no), apart
                        )),
                        base_word(d, r, m1, kept, b, o, free),
                    )),
                ),
                lambda x: trans(names4(x), trans(names3(x), trans(names2(x), kept_names(x)))),
                trans(next4, trans(next3, trans(next2, kept_next))),
                settled_good(
                    d.live, d.owners, d.counts, d.rooted, lambda v: doomed(d, v), d.j.freed, d.refs, d.owned, d.j.bases, d.items, d.others, r.good, r.split,
                    r.fewer, r.spares, r.less, lambda v: lambda e: chosen(d, v, e), r.none, lambda v: lambda e: unowned(
                        lambda u: listed(u, d.items), graph(d.refs, d.items, d.others), d.owners, d.counts, lambda u: listed(u, d.items),
                        d.rooted, d.finalized, lambda u: seen(d.g(u)), exact_of(before(d), r.good), r.done, v, e,
                    ),
                    lambda v: lambda e: unrooted(
                        lambda u: listed(u, d.items), graph(d.refs, d.items, d.others), d.counts, lambda u: listed(u, d.items), d.rooted,
                        d.finalized, lambda u: seen(d.g(u)), r.done, v, e,
                    ),
                    lambda u: lambda v: lambda edge: lambda e: closed(
                        lambda x: listed(x, d.items), graph(d.refs, d.items, d.others), d.owners, d.counts, lambda x: listed(x, d.items),
                        d.rooted, d.finalized, lambda x: seen(d.g(x)), exact_of(before(d), r.good), r.done, u, v, edge, e,
                    ),
                ),
            )


def stage_four(
    d: Deal, r: Ready[d], m1: Memory, m2: Memory, m3: Memory, kept: Kept[cut(d.j.s, d.j.cleared), now(d), once_less(d), m1],
    standing: Standing[yard(d.j, m1), d.final, d.final, twice_less(d), m2], wiped: Wiped[m2, empty_nodes(d), m3],
    one: Eq[collect_clear_loop1(
        fuel_of(d), d.j.s.w, d.m, nonneg(length(d.items)), At(d.j.desk, d.j.start), nonneg(0)
    ), Done(m1, Tt())],
    two: Eq[collect_free_loop1(
        fuel_of(d), d.j.s.w, m1, nonneg(0), nonneg(length(d.items)), At(d.j.desk, d.j.start), nonneg(0), At(d.j.bag, 0), nonneg(0)
    ), Done(m2, Both(nonneg(ahead(0, nodes_of(d.j.s.k, d.j.freed, d.items))), nonneg(ahead(0, left_of(d.j.freed, d.items)))))],
    three: Eq[collect_drain_loop1(
        fuel_of(d), d.j.s.w, m2, nonneg(ahead(0, nodes_of(d.j.s.k, d.j.freed, d.items))), At(d.j.desk, d.j.start), nonneg(0)
    ), Done(m3, Tt())],
    four: Let[
        lambda v: remains(d.j.s.thing, d.j.freed, v), m3, after_all(lambda v: doomed(d, v), d.j.freed, d.counts, d.owned, d.j.bases, d.items),
        collect_release_loop1(fuel_of(d), d.j.s.w, m3, nonneg(ahead(0, left_of(d.j.freed, d.items))), At(d.j.bag, 0), nonneg(0)),
    ],
) -> Retired[d.j, d.g, d.items, after(d), run_of(d)]:
    match four:
        case Lets(m4, ended, owed):
            return retires(d, r, m1, m2, m3, m4, kept, standing, wiped, owed, free_run(
                fuel_of(d), d.j.s.w, d.m, nonneg(length(d.items)), At(d.j.desk, d.j.start), At(d.j.bag, 0), m1, m2, m3, m4,
                ahead(0, nodes_of(d.j.s.k, d.j.freed, d.items)), ahead(0, left_of(d.j.freed, d.items)),
                loop_clear(fuel_of(d), d.j.s.w, d.m, nonneg(length(d.items)), At(d.j.desk, d.j.start), m1, one),
                loop_free(
                    fuel_of(d), d.j.s.w, m1, nonneg(length(d.items)), At(d.j.desk, d.j.start), At(d.j.bag, 0), m2,
                    Both(nonneg(ahead(0, nodes_of(d.j.s.k, d.j.freed, d.items))), nonneg(ahead(0, left_of(d.j.freed, d.items)))), two,
                ),
                loop_drain(fuel_of(d), d.j.s.w, m2, nonneg(ahead(0, nodes_of(d.j.s.k, d.j.freed, d.items))), At(d.j.desk, d.j.start), m3, three),
                loop_release(fuel_of(d), d.j.s.w, m3, nonneg(ahead(0, left_of(d.j.freed, d.items))), At(d.j.bag, 0), m4, ended),
            ))


def stage_three(
    d: Deal, r: Ready[d], m1: Memory, m2: Memory, kept: Kept[cut(d.j.s, d.j.cleared), now(d), once_less(d), m1],
    standing: Standing[yard(d.j, m1), d.final, d.final, twice_less(d), m2], named: Named[m2, d.j.bag, 0, 0, left_of(d.j.freed, d.items)],
    one: Eq[collect_clear_loop1(
        fuel_of(d), d.j.s.w, d.m, nonneg(length(d.items)), At(d.j.desk, d.j.start), nonneg(0)
    ), Done(m1, Tt())],
    two: Eq[collect_free_loop1(
        fuel_of(d), d.j.s.w, m1, nonneg(0), nonneg(length(d.items)), At(d.j.desk, d.j.start), nonneg(0), At(d.j.bag, 0), nonneg(0)
    ), Done(m2, Both(nonneg(ahead(0, nodes_of(d.j.s.k, d.j.freed, d.items))), nonneg(ahead(0, left_of(d.j.freed, d.items)))))],
    three: Drained[m2, empty_nodes(d), collect_drain_loop1(
        fuel_of(d), d.j.s.w, m2, nonneg(ahead(0, nodes_of(d.j.s.k, d.j.freed, d.items))), At(d.j.desk, d.j.start), nonneg(0)
    )],
) -> Retired[d.j, d.g, d.items, after(d), run_of(d)]:
    match three:
        case Drains(m3, ended, wiped):
            return stage_four(d, r, m1, m2, m3, kept, standing, wiped, one, two, ended, release_stage(d, r, m1, m2, m3, standing, wiped, named))


def stage_two(
    d: Deal, r: Ready[d], m1: Memory, kept: Kept[cut(d.j.s, d.j.cleared), now(d), once_less(d), m1],
    one: Eq[collect_clear_loop1(
        fuel_of(d), d.j.s.w, d.m, nonneg(length(d.items)), At(d.j.desk, d.j.start), nonneg(0)
    ), Done(m1, Tt())],
    two: Swept[
        yard(d.j, m1), d.final, twice_less(d), d.j.start, 0, 0, 0, nodes_of(d.j.s.k, d.j.freed, d.items), left_of(d.j.freed, d.items), m1,
        collect_free_loop1(
            fuel_of(d), d.j.s.w, m1, nonneg(0), nonneg(length(d.items)), At(d.j.desk, d.j.start), nonneg(0), At(d.j.bag, 0), nonneg(0)
        ),
    ],
) -> Retired[d.j, d.g, d.items, after(d), run_of(d)]:
    match two:
        case Sweeps(m2, ended, standing, _, _, freed, held):
            return stage_three(d, r, m1, m2, kept, standing, held, one, ended, drain_stage(d, r, m1, m2, kept, standing, freed))


def disposes_batch(d: Deal, r: Ready[d]) -> Retired[d.j, d.g, d.items, after(d), run_of(d)]:
    """The four loops end without a fault, and what they leave is a sound state of the model."""
    match clear_stage(d, r):
        case Clears(m1, ended, kept):
            return stage_two(d, r, m1, kept, ended, free_stage(d, r, m1, kept))
