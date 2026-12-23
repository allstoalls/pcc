"""The runtime's own code joins groups as the model does, and pieces made of groups lose no garbage.

``joins_groups`` runs the source of ``_group_join`` over any list of references
between nodes. It ends normally, changes nothing but the parent and the ring
links of nodes, and afterwards both ends of every reference are in one group,
with one ring through exactly its members. ``groups_lose_nothing`` adds what
the collector does with them: a piece made of whole groups frees each of its
objects that one verdict on all candidates would have freed.

A node is a block of its own here. In the runtime many nodes share a block.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.arithmetic import nat_eq_of_eq, nat_eq_refl, nat_eq_true
from pcc.proof.collection import (
    Action, Edge, First, Later, Member, Passed, Ref, kept, marks_after, reclaimed,
)
from pcc.proof.collector_groups_source import group_join, group_root, group_root_loop1
from pcc.proof.collector_pieces import Seeds, Unjoined, Within, piece_frees_as_much
from pcc.proof.collector_refinement import branch, look, otherwise, reads_ptr, step, stored, true_is_false
from pcc.proof.collector_rings import (
    Grouped, Groups, Hop, Inside, Rooted, Top, alone, change, changed, groups_join, halved, halving_keeps, is_root, items_after, led,
    live_root, live_same, looser, own_root, pass_by, pick, skip_one, swapped, top_after, unchanged,
)
from pcc.proof.memory import At, Done, Link, Memory, Out, Ptr, World, bind, cell, load_ptr, put, store
from pcc.proof.prelude import And, Both, Cons, Empty, Eq, Inl, Inr, List, Nil, Or, Refl, Tt, Unit, absurd, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible, linear, suc
from pcc.proof.world_sight import both_true, left_of, right_of


# -- the links in memory -----------------------------------------------------


class Linked[live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], m: Memory](Data):
    """Each node holds its parent at 8 and the next member at 24."""


@dataclass(frozen=True)
class Links[live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], m: Memory](Linked[live, up, ring, m]):
    ups: Pi[Nat, lambda x: Fn[Eq[live(x), True], Eq[m.heap(x)(8), Link(At(up(x), 0))]]]
    rings: Pi[Nat, lambda x: Fn[Eq[live(x), True], Eq[m.heap(x)(24), Link(At(ring(x), 0))]]]


def Rest(live: Fn[Nat, Bool], before: Memory, after: Memory) -> Type:
    """Nothing but the two links of nodes differs."""
    return Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[
        Eq[live(b) and (o == 8 or o == 24), False], Eq[after.heap(b)(o), before.heap(b)(o)]
    ]]]


def rest_twice(live: Fn[Nat, Bool], a: Memory, b: Memory, c: Memory, first: Rest(live, a, b), then: Rest(live, b, c)) -> Rest(live, a, c):
    return lambda x: lambda o: lambda e: trans(then(x)(o)(e), first(x)(o)(e))


def linked(m: Memory, n: Nat, v: Nat, o: Nat) -> Memory:
    return put(m, At(n, 0), o, Link(At(v, 0)))


def stores_node(m: Memory, n: Nat, o: Nat, old: Nat, v: Nat, e: Eq[cell(m, At(n, 0), o), Link(At(old, 0))]) -> Eq[
    store(m, At(n, 0), o, Link(At(v, 0))), Done(linked(m, n, v, o), Tt())
]:
    return cong(lambda c: stored(m, At(n, 0), o, Link(At(v, 0)), c), e)


def new_cell(hit: Bool, f: Fn[Nat, Nat], v: Nat, x: Nat, m: Memory, o: Nat, e: Eq[m.heap(x)(o), Link(At(f(x), 0))]) -> Eq[
    Link(At(v, 0)) if hit else m.heap(x)(o), Link(At(v if hit else f(x), 0))
]:
    match hit:
        case True:
            return Refl()
        case False:
            return e


def set_up(live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], m: Memory, n: Nat, v: Nat, links: Linked[live, up, ring, m]) -> Linked[
    live, change(up, n, v), ring, linked(m, n, v, 8)
]:
    match links:
        case Links(ups, rings):
            return Links(lambda x: lambda e: new_cell(x == n, up, v, x, m, 8, ups(x)(e)), rings)


def set_ring(live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], m: Memory, n: Nat, v: Nat, links: Linked[live, up, ring, m]) -> Linked[
    live, up, change(ring, n, v), linked(m, n, v, 24)
]:
    match links:
        case Links(ups, rings):
            return Links(ups, lambda x: lambda e: new_cell(x == n, ring, v, x, m, 24, rings(x)(e)))


def link_word(o: Nat) -> Bool:
    return o == 8 or o == 24


def one_word(here: Bool, spot: Bool, live: Bool, word: Bool, own: Fn[Eq[here, True], Eq[live, True]], names: Fn[Eq[spot, True], Eq[word, True]], e: Eq[
    live and word, False
]) -> Or[Eq[here, False], Eq[spot, False]]:
    match look(here), look(spot):
        case (Inr(no), _):
            return Inl(no)
        case (_, Inr(no)):
            return Inr(no)
        case (Inl(yes), Inl(also_)):
            return absurd(true_is_false(live and word, both_true(live, word, own(yes), names(also_)), e))


def same_cell[C: Type](here: Bool, spot: Bool, new: C, old: C, which: Or[Eq[here, False], Eq[spot, False]]) -> Eq[
    (new if here else old) if spot else old, old
]:
    match here, spot, which:
        case (_, False, _):
            return Refl()
        case (False, True, _):
            return Refl()
        case (True, True, Inl(e)):
            return impossible(e)
        case (True, True, Inr(e)):
            return impossible(e)


def from_zero(n: Nat) -> Eq[0 + n, n]:
    return linear()


def one_store(live: Fn[Nat, Bool], m: Memory, n: Nat, v: Nat, at: Nat, here: Eq[live(n), True], word: Eq[link_word(at), True]) -> Rest(
    live, m, linked(m, n, v, at)
):
    return lambda b: lambda o: lambda e: same_cell(b == n, o == 0 + at, Link(At(v, 0)), m.heap(b)(o), one_word(
        b == n, o == 0 + at, live(b), link_word(o),
        lambda same: live_same(live, n, b, sym(nat_eq_true(b, n, same)), here),
        lambda same: trans(cong(link_word, trans(nat_eq_true(o, 0 + at, same), from_zero(at))), word), e,
    ))


def reads_up(live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], m: Memory, n: Nat, links: Linked[live, up, ring, m], here: Eq[live(n), True]) -> Eq[
    m.heap(n)(8), Link(At(up(n), 0))
]:
    match links:
        case Links(ups, _):
            return ups(n)(here)


def reads_ring(live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], m: Memory, n: Nat, links: Linked[live, up, ring, m], here: Eq[live(n), True]) -> Eq[
    m.heap(n)(24), Link(At(ring(n), 0))
]:
    match links:
        case Links(_, rings):
            return rings(n)(here)


# -- the way to the root -----------------------------------------------------


def Keeps(up: Fn[Nat, Nat], new: Fn[Nat, Nat]) -> Type:
    return Pi[Nat, lambda x: Pi[Nat, lambda r: Pi[Nat, lambda b: Fn[Rooted[up, x, r, b], Rooted[new, x, r, b]]]]]


class Found[live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], m: Memory, r: Nat, out: Out[Ptr]](Data):
    """``out`` is the root ``r``, and shorter ways to the same roots."""


@dataclass(frozen=True)
class Find[live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], m: Memory, r: Nat, out: Out[Ptr]](Found[live, up, ring, m, r, out]):
    after: Memory
    new: Fn[Nat, Nat]
    ended: Eq[out, Done(after, At(r, 0))]
    links: Linked[live, new, ring, after]
    inside: Inside(live, new)
    keeps: Keeps(up, new)
    rest: Rest(live, m, after)


def chosen_live(live: Fn[Nat, Bool], c: Bool, a: Nat, b: Nat, la: Eq[live(a), True], lb: Eq[live(b), True]) -> Eq[live(a if c else b), True]:
    match c:
        case True:
            return la
        case False:
            return lb


def halved_inside(live: Fn[Nat, Bool], up: Fn[Nat, Nat], n: Nat, inside: Inside(live, up), here: Eq[live(n), True]) -> Inside(live, halved(up, n)):
    return lambda x: lambda e: chosen_live(live, x == n, up(up(n)), up(x), inside(up(n))(inside(n)(here)), inside(x)(e))


def if_not[A: Type, c: Bool, yes: A, no: A, end: A](e: Eq[c, True], rest: Eq[no, end]) -> Eq[yes if not c else no, end]:
    match e:
        case Refl():
            return rest


def if_so[A: Type, c: Bool, yes: A, no: A, end: A](e: Eq[c, False], rest: Eq[yes, end]) -> Eq[yes if not c else no, end]:
    match e:
        case Refl():
            return rest


def ended_at(m: Memory, n: Nat, r: Nat, same: Eq[n, r]) -> Eq[Done(m, At(n, 0)), Done(m, At(r, 0))]:
    match same:
        case Refl():
            return Refl()


def found_after[out: Out[Ptr], more: Out[Ptr]](
    live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], m: Memory, n: Nat, r: Nat, here: Eq[live(n), True],
    same: Eq[out, more], found: Found[live, halved(up, n), ring, linked(m, n, up(up(n)), 8), r, more],
) -> Found[live, up, ring, m, r, out]:
    match found:
        case Find(after, new, ended, links, inside, keeps, rest):
            return Find(
                after, new, trans(same, ended), links, inside,
                lambda x: lambda t: lambda b: lambda path: keeps(x)(t)(b)(halving_keeps(up, n, x, t, b, path)),
                rest_twice(live, m, linked(m, n, up(up(n)), 8), after, one_store(live, m, n, up(up(n)), 8, here, Refl()), rest),
            )


class Way[up: Fn[Nat, Nat], x: Nat, r: Nat, bound: Nat](Data):
    """A way to the root that is shorter than ``bound``."""


@dataclass(frozen=True)
class Shorter[up: Fn[Nat, Nat], x: Nat, r: Nat, less: Nat](Way[up, x, r, suc(less)]):
    path: Rooted[up, x, r, less]


def next_way(up: Fn[Nat, Nat], n: Nat, r: Nat, bound: Nat, other: Eq[up(n) == n, False], path: Rooted[up, n, r, bound]) -> Way[
    up, up(up(n)), r, bound
]:
    match path:
        case Top(here, root):
            return absurd(true_is_false(up(n) == n, nat_eq_of_eq(up(n), n, trans(cong(up, here), trans(root, sym(here)))), other))
        case Hop(above):
            return Shorter(skip_one(up, n, r, bound - 1, above))


def loop_at(fuel: Nat, w: World, m: Memory, node: Nat, parent: Nat, new: Nat, e: Eq[parent, new]) -> Eq[
    group_root_loop1(fuel, w, m, At(node, 0), At(parent, 0)), group_root_loop1(fuel, w, m, At(node, 0), At(new, 0))
]:
    match e:
        case Refl():
            return Refl()


def lower_bound(bound: Nat, fuel: Nat, enough: Eq[suc(bound) < suc(fuel), True]) -> Eq[bound < fuel, True]:
    return linear(enough)


def finds_root(
    fuel: Nat, w: World, live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], m: Memory, n: Nat, r: Nat, bound: Nat,
    links: Linked[live, up, ring, m], inside: Inside(live, up), here: Eq[live(n), True], path: Rooted[up, n, r, bound], enough: Eq[bound < fuel, True],
) -> Found[live, up, ring, m, r, group_root_loop1(fuel, w, m, At(n, 0), At(up(n), 0))]:
    match fuel:
        case 0:
            return impossible(enough)
        case _:
            match look(up(n) == n):
                case Inl(same):
                    return Find(
                        m, up, if_not(same, ended_at(m, n, r, own_root(up, n, r, bound, nat_eq_true(up(n), n, same), path))),
                        links, inside, lambda x: lambda t: lambda b: lambda way: way, lambda b: lambda o: lambda _: Refl(),
                    )
                case Inr(other):
                    match next_way(up, n, r, bound, other, path):
                        case Shorter(way):
                            return found_after(
                                live, up, ring, m, n, r, here,
                                if_so(other, step(
                                    reads_ptr(m, At(up(n), 0), 8, At(up(up(n)), 0), reads_up(live, up, ring, m, up(n), links, inside(n)(here))),
                                    step(
                                        stores_node(m, n, 8, up(n), up(up(n)), reads_up(live, up, ring, m, n, links, here)),
                                        step(reads_ptr(
                                            linked(m, n, up(up(n)), 8), At(up(up(n)), 0), 8, At(halved(up, n)(up(up(n))), 0), reads_up(
                                                live, halved(up, n), ring, linked(m, n, up(up(n)), 8), up(up(n)),
                                                set_up(live, up, ring, m, n, up(up(n)), links), inside(up(n))(inside(n)(here)),
                                            )
                                        ), Refl()),
                                    ),
                                )), finds_root(
                                    fuel - 1, w, live, halved(up, n), ring, linked(m, n, up(up(n)), 8), up(up(n)), r, bound - 1,
                                    set_up(live, up, ring, m, n, up(up(n)), links), halved_inside(live, up, n, inside, here),
                                    inside(up(n))(inside(n)(here)), halving_keeps(up, n, up(up(n)), r, bound - 1, way),
                                    lower_bound(bound - 1, fuel - 1, enough),
                                ),
                            )


def finds(
    fuel: Nat, w: World, live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], m: Memory, n: Nat, r: Nat, bound: Nat,
    links: Linked[live, up, ring, m], inside: Inside(live, up), here: Eq[live(n), True], path: Rooted[up, n, r, bound], enough: Eq[bound < fuel, True],
) -> Found[live, up, ring, m, r, group_root(fuel, w, m, At(n, 0))]:
    match finds_root(fuel, w, live, up, ring, m, n, r, bound, links, inside, here, path, enough):
        case Find(after, new, ended, links1, inside1, keeps, rest):
            return Find(after, new, step(
                reads_ptr(m, At(n, 0), 8, At(up(n), 0), reads_up(live, up, ring, m, n, links, here)), step(ended, Refl())
            ), links1, inside1, keeps, rest)


# -- one join ----------------------------------------------------------------


def Together(top: Fn[Nat, Nat], new: Fn[Nat, Nat]) -> Type:
    """Nodes of one group stay in one group."""
    return Pi[Nat, lambda x: Pi[Nat, lambda y: Fn[Eq[top(x), top(y)], Eq[new(x), new(y)]]]]


class Arranged[live: Fn[Nat, Bool], bound: Nat, top: Fn[Nat, Nat], m: Memory](Data):
    """The links in ``m`` form groups, with the roots ``top``."""


@dataclass(frozen=True)
class Sorted[live: Fn[Nat, Bool], bound: Nat, top: Fn[Nat, Nat], m: Memory](Arranged[live, bound, top, m]):
    up: Fn[Nat, Nat]
    ring: Fn[Nat, Nat]
    items: Fn[Nat, List[Nat]]
    links: Linked[live, up, ring, m]
    inside: Inside(live, up)
    groups: Grouped[live, up, ring, top, items, bound]


class Joined[live: Fn[Nat, Bool], bound: Nat, top: Fn[Nat, Nat], m: Memory, a: Nat, b: Nat, out: Out[Unit]](Data):
    pass


@dataclass(frozen=True)
class Join[live: Fn[Nat, Bool], bound: Nat, top: Fn[Nat, Nat], m: Memory, a: Nat, b: Nat, out: Out[Unit]](Joined[live, bound, top, m, a, b, out]):
    after: Memory
    new: Fn[Nat, Nat]
    ended: Eq[out, Done(after, Tt())]
    state: Arranged[live, bound, new, after]
    one: Eq[new(a), new(b)]
    together: Together(top, new)
    rest: Rest(live, m, after)


def groups_keep(
    live: Fn[Nat, Bool], up: Fn[Nat, Nat], new: Fn[Nat, Nat], ring: Fn[Nat, Nat], top: Fn[Nat, Nat], items: Fn[Nat, List[Nat]], bound: Nat,
    keeps: Keeps(up, new), groups: Grouped[live, up, ring, top, items, bound],
) -> Grouped[live, new, ring, top, items, bound]:
    match groups:
        case Groups(paths, loops, owns, every, once):
            return Groups(lambda x: lambda e: keeps(x)(top(x))(bound)(paths(x)(e)), loops, owns, every, once)


def path_of(
    live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], top: Fn[Nat, Nat], items: Fn[Nat, List[Nat]], bound: Nat, x: Nat,
    groups: Grouped[live, up, ring, top, items, bound], here: Eq[live(x), True],
) -> Rooted[up, x, top(x), bound]:
    match groups:
        case Groups(paths, _, _, _, _):
            return paths(x)(here)


def looser_groups(
    live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], top: Fn[Nat, Nat], items: Fn[Nat, List[Nat]], bound: Nat,
    groups: Grouped[live, up, ring, top, items, bound],
) -> Grouped[live, up, ring, top, items, suc(bound)]:
    match groups:
        case Groups(paths, loops, owns, every, once):
            return Groups(lambda x: lambda e: looser(up, x, top(x), bound, paths(x)(e)), loops, owns, every, once)


def finish(m: Memory, r: Nat, s: Nat) -> Out[Unit]:
    """What the source does once it has both roots."""
    return Done(m, Tt()) if r == s else bind(store(m, At(s, 0), 8, Link(At(r, 0))), lambda m: lambda _: bind(
        load_ptr(m, At(r, 0), 24), lambda m: lambda following: bind(load_ptr(m, At(s, 0), 24), lambda m: lambda other: bind(
            store(m, At(r, 0), 24, Link(other)), lambda m: lambda _: bind(store(m, At(s, 0), 24, Link(following)), lambda m: lambda _: Done(m, Tt()))
        ))
    ))


def link_up(m: Memory, ring: Fn[Nat, Nat], r: Nat, s: Nat) -> Memory:
    return linked(linked(linked(m, s, r, 8), r, ring(s), 24), s, ring(r), 24)


def finishes(
    live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], m: Memory, r: Nat, s: Nat, apart: Eq[r == s, False],
    links: Linked[live, up, ring, m], lr: Eq[live(r), True], ls: Eq[live(s), True],
) -> Eq[finish(m, r, s), Done(link_up(m, ring, r, s), Tt())]:
    return otherwise(apart, step(stores_node(m, s, 8, up(s), r, reads_up(live, up, ring, m, s, links, ls)), step(
        reads_ptr(linked(m, s, r, 8), At(r, 0), 24, At(ring(r), 0), reads_ring(live, up, ring, m, r, links, lr)), step(
            reads_ptr(linked(m, s, r, 8), At(s, 0), 24, At(ring(s), 0), reads_ring(live, up, ring, m, s, links, ls)), step(
                stores_node(linked(m, s, r, 8), r, 24, ring(r), ring(s), reads_ring(live, up, ring, m, r, links, lr)), step(
                    stores_node(linked(linked(m, s, r, 8), r, ring(s), 24), s, 24, change(ring, r, ring(s))(s), ring(r), reads_ring(
                        live, change(up, s, r), change(ring, r, ring(s)), linked(linked(m, s, r, 8), r, ring(s), 24), s,
                        set_ring(live, change(up, s, r), ring, linked(m, s, r, 8), r, ring(s), set_up(live, up, ring, m, s, r, links)), ls,
                    )), Refl(),
                ),
            ),
        ),
    )))


def link_up_rest(live: Fn[Nat, Bool], ring: Fn[Nat, Nat], m: Memory, r: Nat, s: Nat, lr: Eq[live(r), True], ls: Eq[live(s), True]) -> Rest(
    live, m, link_up(m, ring, r, s)
):
    return rest_twice(live, m, linked(linked(m, s, r, 8), r, ring(s), 24), link_up(m, ring, r, s), rest_twice(
        live, m, linked(m, s, r, 8), linked(linked(m, s, r, 8), r, ring(s), 24), one_store(live, m, s, r, 8, ls, Refl()),
        one_store(live, linked(m, s, r, 8), r, ring(s), 24, lr, Refl()),
    ), one_store(live, linked(linked(m, s, r, 8), r, ring(s), 24), s, ring(r), 24, ls, Refl()))


def joins_apart(
    live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], top: Fn[Nat, Nat], items: Fn[Nat, List[Nat]], bound: Nat, m: Memory, a: Nat, b: Nat,
    links: Linked[live, up, ring, m], inside: Inside(live, up), groups: Grouped[live, up, ring, top, items, bound],
    apart: Eq[top(a) == top(b), False], lr: Eq[live(top(a)), True], ls: Eq[live(top(b)), True], root: Eq[up(top(a)), top(a)],
    child: Eq[up(top(b)), top(b)],
) -> Joined[live, suc(bound), top, m, a, b, finish(m, top(a), top(b))]:
    return Join(
        link_up(m, ring, top(a), top(b)), top_after(top, top(a), top(b)),
        finishes(live, up, ring, m, top(a), top(b), apart, links, lr, ls),
        Sorted(
            change(up, top(b), top(a)), swapped(ring, top(a), top(b)), items_after(items, top(a), top(b)),
            set_ring(live, change(up, top(b), top(a)), change(ring, top(a), ring(top(b))), linked(
                linked(m, top(b), top(a), 8), top(a), ring(top(b)), 24
            ), top(b), ring(top(a)), set_ring(
                live, change(up, top(b), top(a)), ring, linked(m, top(b), top(a), 8), top(a), ring(top(b)),
                set_up(live, up, ring, m, top(b), top(a), links),
            )),
            lambda x: lambda e: chosen_live(live, x == top(b), top(a), up(x), lr, inside(x)(e)),
            groups_join(live, up, ring, top, items, bound, top(a), top(b), lr, ls, root, child, apart, groups),
        ),
        trans(pass_by(top(a) == top(b), top(a), top(a), apart), sym(pick(top(b) == top(b), top(a), top(b), nat_eq_refl(top(b))))),
        lambda x: lambda y: lambda e: cong(lambda t: led(top(a), top(b), t), e), link_up_rest(live, ring, m, top(a), top(b), lr, ls),
    )


def joins_roots(
    live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], top: Fn[Nat, Nat], items: Fn[Nat, List[Nat]], bound: Nat, m: Memory, a: Nat, b: Nat,
    links: Linked[live, up, ring, m], inside: Inside(live, up), groups: Grouped[live, up, ring, top, items, bound],
    la: Eq[live(a), True], lb: Eq[live(b), True],
) -> Joined[live, suc(bound), top, m, a, b, finish(m, top(a), top(b))]:
    match look(top(a) == top(b)):
        case Inl(same):
            return Join(
                m, top, branch(same, Refl()), Sorted(up, ring, items, links, inside, looser_groups(live, up, ring, top, items, bound, groups)),
                nat_eq_true(top(a), top(b), same), lambda x: lambda y: lambda e: e, lambda x: lambda o: lambda _: Refl(),
            )
        case Inr(apart):
            return joins_apart(
                live, up, ring, top, items, bound, m, a, b, links, inside, groups, apart,
                live_root(live, up, a, top(a), bound, inside, la, path_of(live, up, ring, top, items, bound, a, groups, la)),
                live_root(live, up, b, top(b), bound, inside, lb, path_of(live, up, ring, top, items, bound, b, groups, lb)),
                is_root(up, a, top(a), bound, path_of(live, up, ring, top, items, bound, a, groups, la)),
                is_root(up, b, top(b), bound, path_of(live, up, ring, top, items, bound, b, groups, lb)),
            )


def joined_after(
    live: Fn[Nat, Bool], bound: Nat, top: Fn[Nat, Nat], m: Memory, mid: Memory, a: Nat, b: Nat, out: Out[Unit], more: Out[Unit],
    same: Eq[out, more], rest: Rest(live, m, mid), joined: Joined[live, bound, top, mid, a, b, more],
) -> Joined[live, bound, top, m, a, b, out]:
    match joined:
        case Join(after, new, ended, state, one, together, rest1):
            return Join(after, new, trans(same, ended), state, one, together, rest_twice(live, m, mid, after, rest, rest1))


def joins(
    fuel: Nat, w: World, live: Fn[Nat, Bool], bound: Nat, top: Fn[Nat, Nat], m: Memory, a: Nat, b: Nat, state: Arranged[live, bound, top, m],
    la: Eq[live(a), True], lb: Eq[live(b), True], enough: Eq[bound < fuel, True],
) -> Joined[live, suc(bound), top, m, a, b, group_join(fuel, w, m, At(a, 0), At(b, 0))]:
    match state:
        case Sorted(up, ring, items, links, inside, groups):
            match finds(
                fuel, w, live, up, ring, m, a, top(a), bound, links, inside, la, path_of(live, up, ring, top, items, bound, a, groups, la), enough
            ):
                case Find(m1, up1, ended1, links1, inside1, keeps1, rest1):
                    match finds(
                        fuel, w, live, up1, ring, m1, b, top(b), bound, links1, inside1, lb, keeps1(b)(top(b))(bound)(
                            path_of(live, up, ring, top, items, bound, b, groups, lb)
                        ), enough,
                    ):
                        case Find(m2, up2, ended2, links2, inside2, keeps2, rest2):
                            return joined_after(
                                live, suc(bound), top, m, m2, a, b, group_join(fuel, w, m, At(a, 0), At(b, 0)), finish(m2, top(a), top(b)),
                                step(ended1, step(ended2, Refl())), rest_twice(live, m, m1, m2, rest1, rest2), joins_roots(
                                    live, up2, ring, top, items, bound, m2, a, b, links2, inside2, groups_keep(
                                        live, up1, up2, ring, top, items, bound, keeps2, groups_keep(
                                            live, up, up1, ring, top, items, bound, keeps1, groups
                                        )
                                    ), la, lb,
                                ),
                            )


# -- all references ----------------------------------------------------------


def join_all(fuel: Nat, w: World, m: Memory, edges: List[Edge]) -> Out[Unit]:
    """The source's join for one reference after the other."""
    match edges:
        case Nil():
            return Done(m, Tt())
        case Cons(Ref(s, t), rest):
            return bind(group_join(fuel, w, m, At(s, 0), At(t, 0)), lambda m: lambda _: join_all(fuel, w, m, rest))


def count_edges(edges: List[Edge]) -> Nat:
    match edges:
        case Nil():
            return 0
        case Cons(_, rest):
            return suc(count_edges(rest))


def Among(live: Fn[Nat, Bool], edges: List[Edge]) -> Type:
    return Pi[Nat, lambda s: Pi[Nat, lambda t: Fn[Member[Ref(s, t), edges], And[Eq[live(s), True], Eq[live(t), True]]]]]


class AllJoined[live: Fn[Nat, Bool], top: Fn[Nat, Nat], m: Memory, edges: List[Edge], out: Out[Unit]](Data):
    pass


@dataclass(frozen=True)
class JoinAll[live: Fn[Nat, Bool], top: Fn[Nat, Nat], m: Memory, edges: List[Edge], out: Out[Unit]](AllJoined[live, top, m, edges, out]):
    after: Memory
    bound: Nat
    new: Fn[Nat, Nat]
    ended: Eq[out, Done(after, Tt())]
    state: Arranged[live, bound, new, after]
    ends: Pi[Nat, lambda s: Pi[Nat, lambda t: Fn[Member[Ref(s, t), edges], Eq[new(s), new(t)]]]]
    together: Together(top, new)
    rest: Rest(live, m, after)


def ends_with(s: Nat, t: Nat, rest: List[Edge], new: Fn[Nat, Nat], here: Eq[new(s), new(t)], more: Pi[Nat, lambda x: Pi[Nat, lambda y: Fn[
    Member[Ref(x, y), rest], Eq[new(x), new(y)]
]]], x: Nat, y: Nat, m: Member[Ref(x, y), Cons(Ref(s, t), rest)]) -> Eq[new(x), new(y)]:
    match m:
        case First():
            return here
        case Later(m1):
            return more(x)(y)(m1)


def first_live(live: Fn[Nat, Bool], s: Nat, t: Nat, rest: List[Edge], among: Among(live, Cons(Ref(s, t), rest))) -> And[
    Eq[live(s), True], Eq[live(t), True]
]:
    return among(s)(t)(First())


def one_less(bound: Nat, more: Nat, fuel: Nat, e: Eq[bound + suc(more) < fuel, True]) -> Eq[suc(bound) + more < fuel, True]:
    return linear(e)


def enough_now(bound: Nat, more: Nat, fuel: Nat, e: Eq[bound + more < fuel, True]) -> Eq[bound < fuel, True]:
    return linear(e)


def no_edge(s: Nat, t: Nat, top: Fn[Nat, Nat], m: Member[Ref(s, t), Nil()]) -> Eq[top(s), top(t)]:
    return impossible(m)


def joins_groups(
    fuel: Nat, w: World, live: Fn[Nat, Bool], bound: Nat, top: Fn[Nat, Nat], m: Memory, edges: List[Edge], state: Arranged[live, bound, top, m],
    among: Among(live, edges), enough: Eq[bound + count_edges(edges) < fuel, True],
) -> AllJoined[live, top, m, edges, join_all(fuel, w, m, edges)]:
    match edges:
        case Nil():
            return JoinAll(
                m, bound, top, Refl(), state, lambda s: lambda t: lambda e: no_edge(s, t, top, e), lambda x: lambda y: lambda e: e,
                lambda b: lambda o: lambda _: Refl(),
            )
        case Cons(Ref(s, t), rest):
            match first_live(live, s, t, rest, among):
                case Both(ls, lt):
                    match joins(fuel, w, live, bound, top, m, s, t, state, ls, lt, enough_now(bound, suc(count_edges(rest)), fuel, enough)):
                        case Join(m1, top1, ended1, state1, one, together1, rest1):
                            match joins_groups(
                                fuel, w, live, suc(bound), top1, m1, rest, state1, lambda x: lambda y: lambda e: among(x)(y)(Later(e)),
                                one_less(bound, count_edges(rest), fuel, enough),
                            ):
                                case JoinAll(m2, bound2, top2, ended2, state2, ends, together2, rest2):
                                    return JoinAll(
                                        m2, bound2, top2, step(ended1, ended2), state2,
                                        lambda x: lambda y: lambda e: ends_with(s, t, rest, top2, together2(s)(t)(one), ends, x, y, e),
                                        lambda x: lambda y: lambda e: together2(x)(y)(together1(x)(y)(e)), rest_twice(live, m, m1, m2, rest1, rest2),
                                    )


def at_start(live: Fn[Nat, Bool], m: Memory, links: Linked[live, lambda x: x, lambda x: x, m]) -> Arranged[live, 0, lambda x: x, m]:
    """``_group_start`` has made each node its own parent and its own ring."""
    return Sorted(lambda x: x, lambda x: x, lambda _: Nil(), links, lambda x: lambda e: e, alone(live))


# -- pieces of whole groups --------------------------------------------------


def piece_of(all: Fn[Nat, Bool], chosen: Fn[Nat, Bool], top: Fn[Nat, Nat]) -> Fn[Nat, Bool]:
    """The candidates whose groups are in the piece."""
    return lambda x: all(x) and chosen(top(x))


def piece_within(all: Fn[Nat, Bool], chosen: Fn[Nat, Bool], top: Fn[Nat, Nat]) -> Within(all, piece_of(all, chosen, top)):
    return lambda x: lambda e: left_of(all(x), chosen(top(x)), e)


def same_piece(a: Bool, b: Bool, chosen: Fn[Nat, Bool], s: Nat, t: Nat, ea: Eq[a, True], eb: Eq[b, True], one: Eq[s, t]) -> Eq[
    a and chosen(s), b and chosen(t)
]:
    match ea, eb, one:
        case (Refl(), Refl(), Refl()):
            return Refl()


def Covered(all: Fn[Nat, Bool], heap: List[Edge], joined: List[Edge]) -> Type:
    """Each reference between candidates was joined."""
    return Pi[Nat, lambda s: Pi[Nat, lambda t: Fn[
        Member[Ref(s, t), heap], Eq[all(s), True], Eq[all(t), True], Member[Ref(s, t), joined]
    ]]]


def pieces_unjoined(all: Fn[Nat, Bool], chosen: Fn[Nat, Bool], top: Fn[Nat, Nat], heap: List[Edge], edges: List[Edge], covered: Covered(
    all, heap, edges
), ends: Pi[Nat, lambda s: Pi[Nat, lambda t: Fn[Member[Ref(s, t), edges], Eq[top(s), top(t)]]]]) -> Unjoined(all, piece_of(all, chosen, top), heap):
    return lambda s: lambda t: lambda m: lambda ls: lambda lt: same_piece(
        all(s), all(t), chosen, top(s), top(t), ls, lt, ends(s)(t)(covered(s)(t)(m)(ls)(lt))
    )


def groups_lose_nothing(
    all: Fn[Nat, Bool], chosen: Fn[Nat, Bool], top: Fn[Nat, Nat], heap: List[Edge], edges: List[Edge], counts: Fn[Nat, Nat],
    held: Fn[Nat, Bool], rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool], whole: List[Action], part: List[Action],
    covered: Covered(all, heap, edges), ends: Pi[Nat, lambda s: Pi[Nat, lambda t: Fn[Member[Ref(s, t), edges], Eq[top(s), top(t)]]]],
    passed: Passed[all, heap, counts, held, rooted, finalized, whole],
    seeds: Seeds(piece_of(all, chosen, top), lambda x: kept(piece_of(all, chosen, top), heap, counts, held, rooted, finalized, x), part),
    x: Nat, here: Eq[piece_of(all, chosen, top)(x), True], gone: Eq[reclaimed(all, marks_after(all, heap, whole).marked, x), True],
) -> Eq[reclaimed(piece_of(all, chosen, top), marks_after(piece_of(all, chosen, top), heap, part).marked, x), True]:
    return piece_frees_as_much(
        all, piece_of(all, chosen, top), heap, counts, held, rooted, finalized, whole, part, piece_within(all, chosen, top),
        pieces_unjoined(all, chosen, top, heap, edges, covered, ends), passed, seeds, x, here, gone,
    )
