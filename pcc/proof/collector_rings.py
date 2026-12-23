"""Groups as a tree of parents and a ring of members.

``up`` names a node's parent, and a root is its own parent. ``ring`` names the
next member of the group. Two groups become one by one new parent and by the
exchange of one ring link of each: the ring through the new root then passes
through both groups and through nothing else.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.arithmetic import nat_eq_of_eq, nat_eq_refl, nat_eq_true
from pcc.proof.collection import First, Later, Member
from pcc.proof.collector_refinement import differ, look, true_is_false
from pcc.proof.prelude import And, Both, Cons, Empty, Eq, Inl, Inr, List, Nil, Or, Refl, absurd, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible, suc


def change(f: Fn[Nat, Nat], n: Nat, v: Nat) -> Fn[Nat, Nat]:
    return lambda x: v if x == n else f(x)


def pick(c: Bool, a: Nat, b: Nat, e: Eq[c, True]) -> Eq[a if c else b, a]:
    match e:
        case Refl():
            return Refl()


def pass_by(c: Bool, a: Nat, b: Nat, e: Eq[c, False]) -> Eq[a if c else b, b]:
    match e:
        case Refl():
            return Refl()


def changed(f: Fn[Nat, Nat], n: Nat, v: Nat, x: Nat, same: Eq[x, n]) -> Eq[change(f, n, v)(x), v]:
    return pick(x == n, v, f(x), nat_eq_of_eq(x, n, same))


def unchanged(f: Fn[Nat, Nat], n: Nat, v: Nat, x: Nat, other: Eq[x == n, False]) -> Eq[change(f, n, v)(x), f(x)]:
    return pass_by(x == n, v, f(x), other)


# -- parents -----------------------------------------------------------------


class Rooted[up: Fn[Nat, Nat], x: Nat, r: Nat, bound: Nat](Data):
    """``r`` is the root above ``x``, at most ``bound`` parents away."""


@dataclass(frozen=True)
class Top[up: Fn[Nat, Nat], x: Nat, r: Nat, bound: Nat](Rooted[up, x, r, bound]):
    here: Eq[x, r]
    root: Eq[up(r), r]


@dataclass(frozen=True)
class Hop[up: Fn[Nat, Nat], x: Nat, r: Nat, bound: Nat](Rooted[up, x, r, suc(bound)]):
    above: Rooted[up, up(x), r, bound]


def from_other(up: Fn[Nat, Nat], x: Nat, y: Nat, r: Nat, bound: Nat, same: Eq[x, y], path: Rooted[up, y, r, bound]) -> Rooted[up, x, r, bound]:
    match same:
        case Refl():
            return path


def to_other(up: Fn[Nat, Nat], x: Nat, r: Nat, q: Nat, bound: Nat, same: Eq[q, r], path: Rooted[up, x, r, bound]) -> Rooted[up, x, q, bound]:
    match same:
        case Refl():
            return path


def looser(up: Fn[Nat, Nat], x: Nat, r: Nat, bound: Nat, path: Rooted[up, x, r, bound]) -> Rooted[up, x, r, suc(bound)]:
    match path:
        case Top(here, root):
            return Top(here, root)
        case Hop(above):
            return Hop(looser(up, up(x), r, bound - 1, above))


def is_root(up: Fn[Nat, Nat], x: Nat, r: Nat, bound: Nat, path: Rooted[up, x, r, bound]) -> Eq[up(r), r]:
    match path:
        case Top(_, root):
            return root
        case Hop(above):
            return is_root(up, up(x), r, bound - 1, above)


def own_root(up: Fn[Nat, Nat], x: Nat, r: Nat, bound: Nat, fixed: Eq[up(x), x], path: Rooted[up, x, r, bound]) -> Eq[x, r]:
    match path:
        case Top(here, _):
            return here
        case Hop(above):
            return trans(sym(fixed), own_root(up, up(x), r, bound - 1, cong(up, fixed), above))


def Inside(live: Fn[Nat, Bool], up: Fn[Nat, Nat]) -> Type:
    return Pi[Nat, lambda x: Fn[Eq[live(x), True], Eq[live(up(x)), True]]]


def live_same(live: Fn[Nat, Bool], x: Nat, y: Nat, same: Eq[x, y], e: Eq[live(x), True]) -> Eq[live(y), True]:
    match same:
        case Refl():
            return e


def live_root(live: Fn[Nat, Bool], up: Fn[Nat, Nat], x: Nat, r: Nat, bound: Nat, inside: Inside(live, up), here: Eq[live(x), True], path: Rooted[
    up, x, r, bound
]) -> Eq[live(r), True]:
    match path:
        case Top(same, _):
            return live_same(live, x, r, same, here)
        case Hop(above):
            return live_root(live, up, up(x), r, bound - 1, inside, inside(x)(here), above)


def halved(up: Fn[Nat, Nat], n: Nat) -> Fn[Nat, Nat]:
    """``n`` now names the parent of its parent."""
    return change(up, n, up(up(n)))


def root_stays(up: Fn[Nat, Nat], n: Nat, r: Nat, root: Eq[up(r), r]) -> Eq[halved(up, n)(r), r]:
    match look(r == n):
        case Inl(same):
            return trans(changed(up, n, up(up(n)), r, nat_eq_true(r, n, same)), trans(
                cong(lambda x: up(up(x)), sym(nat_eq_true(r, n, same))), trans(cong(up, root), root)
            ))
        case Inr(other):
            return trans(unchanged(up, n, up(up(n)), r, other), root)


def two_up(up: Fn[Nat, Nat], n: Nat, x: Nat, same: Eq[x == n, True]) -> Eq[halved(up, n)(x), up(up(x))]:
    return trans(changed(up, n, up(up(n)), x, nat_eq_true(x, n, same)), cong(lambda y: up(up(y)), sym(nat_eq_true(x, n, same))))


def halving_keeps(up: Fn[Nat, Nat], n: Nat, x: Nat, r: Nat, bound: Nat, path: Rooted[up, x, r, bound]) -> Rooted[halved(up, n), x, r, bound]:
    """No node gets another root, and none gets further away from it."""
    match path:
        case Top(here, root):
            return Top(here, root_stays(up, n, r, root))
        case Hop(above):
            match look(x == n):
                case Inr(other):
                    return Hop(from_other(
                        halved(up, n), halved(up, n)(x), up(x), r, bound - 1, unchanged(up, n, up(up(n)), x, other),
                        halving_keeps(up, n, up(x), r, bound - 1, above),
                    ))
                case Inl(same):
                    match above:
                        case Top(next, root):
                            return Hop(Top(trans(two_up(up, n, x, same), trans(cong(up, next), root)), root_stays(up, n, r, root)))
                        case Hop(further):
                            return Hop(from_other(
                                halved(up, n), halved(up, n)(x), up(up(x)), r, bound - 1, two_up(up, n, x, same),
                                looser(halved(up, n), up(up(x)), r, bound - 2, halving_keeps(up, n, up(up(x)), r, bound - 2, further)),
                            ))


def skip_one(up: Fn[Nat, Nat], n: Nat, r: Nat, bound: Nat, above: Rooted[up, up(n), r, bound]) -> Rooted[up, up(up(n)), r, bound]:
    match above:
        case Top(here, root):
            return Top(trans(cong(up, here), root), root)
        case Hop(further):
            return looser(up, up(up(n)), r, bound - 1, further)


def led(r: Nat, s: Nat, t: Nat) -> Nat:
    """The root that was ``t`` after ``s`` went below ``r``."""
    return r if t == s else t


def not_same(x: Nat, t: Nat, s: Nat, here: Eq[x, t], other: Eq[x == s, False]) -> Eq[t == s, False]:
    match here:
        case Refl():
            return other


# -- rings -------------------------------------------------------------------


def at_root(up: Fn[Nat, Nat], x: Nat, s: Nat, same: Eq[x, s], child: Eq[up(s), s]) -> Eq[up(x), x]:
    match same:
        case Refl():
            return child


def joining_keeps(
    up: Fn[Nat, Nat], r: Nat, s: Nat, x: Nat, t: Nat, bound: Nat, apart: Eq[r == s, False], root: Eq[up(r), r], child: Eq[up(s), s],
    path: Rooted[up, x, t, bound],
) -> Rooted[change(up, s, r), x, led(r, s, t), suc(bound)]:
    match look(x == s):
        case Inl(same):
            return to_other(change(up, s, r), x, r, led(r, s, t), suc(bound), pick(t == s, r, t, nat_eq_of_eq(t, s, trans(
                sym(own_root(up, x, t, bound, at_root(up, x, s, nat_eq_true(x, s, same), child), path)), nat_eq_true(x, s, same)
            ))), Hop(Top(changed(up, s, r, x, nat_eq_true(x, s, same)), trans(unchanged(up, s, r, r, apart), root))))
        case Inr(other):
            match path:
                case Top(here, top):
                    return to_other(change(up, s, r), x, t, led(r, s, t), suc(bound), pass_by(t == s, r, t, not_same(x, t, s, here, other)), Top(
                        here, trans(unchanged(up, s, r, t, not_same(x, t, s, here, other)), top)
                    ))
                case Hop(above):
                    return Hop(from_other(
                        change(up, s, r), change(up, s, r)(x), up(x), led(r, s, t), bound, unchanged(up, s, r, x, other),
                        joining_keeps(up, r, s, up(x), t, bound - 1, apart, root, child, above),
                    ))


class Chain[ring: Fn[Nat, Nat], a: Nat, items: List[Nat], z: Nat](Data):
    """From ``a`` the links pass through exactly ``items`` and arrive at ``z``."""


@dataclass(frozen=True)
class Arrive[ring: Fn[Nat, Nat], a: Nat, z: Nat](Chain[ring, a, Nil(), z]):
    end: Eq[ring(a), z]


@dataclass(frozen=True)
class Through[ring: Fn[Nat, Nat], a: Nat, x: Nat, rest: List[Nat], z: Nat](Chain[ring, a, Cons(x, rest), z]):
    go: Eq[ring(a), x]
    more: Chain[ring, x, rest, z]


def Agree(old: Fn[Nat, Nat], new: Fn[Nat, Nat], items: List[Nat]) -> Type:
    return Pi[Nat, lambda x: Fn[Member[x, items], Eq[new(x), old(x)]]]


def leave_from(
    old: Fn[Nat, Nat], new: Fn[Nat, Nat], a: Nat, c: Nat, items: List[Nat], z: Nat, start: Eq[new(c), old(a)], agree: Agree(old, new, items),
    chain: Chain[old, a, items, z],
) -> Chain[new, c, items, z]:
    """The same members in the same order, entered from another node."""
    match items, chain:
        case (Nil(), Arrive(end)):
            return Arrive(trans(start, end))
        case (Cons(x, rest), Through(go, more)):
            return Through(trans(start, go), leave_from(old, new, x, x, rest, z, agree(x)(First()), lambda y: lambda m: agree(y)(Later(m)), more))


def joined(xs: List[Nat], s: Nat, ys: List[Nat]) -> List[Nat]:
    match xs:
        case Nil():
            return Cons(s, ys)
        case Cons(x, rest):
            return Cons(x, joined(rest, s, ys))


def go_on(ring: Fn[Nat, Nat], a: Nat, xs: List[Nat], s: Nat, ys: List[Nat], z: Nat, first: Chain[ring, a, xs, s], then: Chain[ring, s, ys, z]) -> Chain[
    ring, a, joined(xs, s, ys), z
]:
    match xs, first:
        case (Nil(), Arrive(end)):
            return Through(end, then)
        case (Cons(x, rest), Through(go, more)):
            return Through(go, go_on(ring, x, rest, s, ys, z, more, then))


def moved(rest: List[Nat], x: Nat, s: Nat, ys: List[Nat], y: Nat, one: Or[Member[y, rest], Or[Eq[y, s], Member[y, ys]]]) -> Or[
    Member[y, Cons(x, rest)], Or[Eq[y, s], Member[y, ys]]
]:
    match one:
        case Inl(m):
            return Inl(Later(m))
        case Inr(other):
            return Inr(other)


def in_joined(xs: List[Nat], s: Nat, ys: List[Nat], y: Nat, m: Member[y, joined(xs, s, ys)]) -> Or[Member[y, xs], Or[Eq[y, s], Member[y, ys]]]:
    match xs, m:
        case (Nil(), First()):
            return Inr(Inl(Refl()))
        case (Nil(), Later(m1)):
            return Inr(Inr(m1))
        case (Cons(_, _), First()):
            return Inl(First())
        case (Cons(x, rest), Later(m1)):
            return moved(rest, x, s, ys, y, in_joined(rest, s, ys, y, m1))


def joined_left(xs: List[Nat], s: Nat, ys: List[Nat], y: Nat, m: Member[y, xs]) -> Member[y, joined(xs, s, ys)]:
    match xs, m:
        case (Cons(_, _), First()):
            return First()
        case (Cons(_, rest), Later(m1)):
            return Later(joined_left(rest, s, ys, y, m1))


def joined_middle(xs: List[Nat], s: Nat, ys: List[Nat], y: Nat, same: Eq[y, s]) -> Member[y, joined(xs, s, ys)]:
    match xs, same:
        case (Nil(), Refl()):
            return First()
        case (Cons(_, rest), _):
            return Later(joined_middle(rest, s, ys, y, same))


def joined_right(xs: List[Nat], s: Nat, ys: List[Nat], y: Nat, m: Member[y, ys]) -> Member[y, joined(xs, s, ys)]:
    match xs:
        case Nil():
            return Later(m)
        case Cons(_, rest):
            return Later(joined_right(rest, s, ys, y, m))


def swapped(ring: Fn[Nat, Nat], r: Nat, s: Nat) -> Fn[Nat, Nat]:
    return change(change(ring, r, ring(s)), s, ring(r))


def untouched(ring: Fn[Nat, Nat], r: Nat, s: Nat, y: Nat, clear: And[Eq[y == r, False], Eq[y == s, False]]) -> Eq[swapped(ring, r, s)(y), ring(y)]:
    match clear:
        case Both(no_r, no_s):
            return trans(unchanged(change(ring, r, ring(s)), s, ring(r), y, no_s), unchanged(ring, r, ring(s), y, no_r))


# -- the groups --------------------------------------------------------------


def one_ring(
    ring: Fn[Nat, Nat], r: Nat, s: Nat, xs: List[Nat], ys: List[Nat], apart: Eq[r == s, False],
    clear_x: Pi[Nat, lambda y: Fn[Member[y, xs], And[Eq[y == r, False], Eq[y == s, False]]]],
    clear_y: Pi[Nat, lambda y: Fn[Member[y, ys], And[Eq[y == r, False], Eq[y == s, False]]]],
    first: Chain[ring, r, xs, r], second: Chain[ring, s, ys, s],
) -> Chain[swapped(ring, r, s), r, joined(ys, s, xs), r]:
    """Exchanging one link of each of two separate rings makes them one."""
    return go_on(
        swapped(ring, r, s), r, ys, s, xs, r,
        leave_from(ring, swapped(ring, r, s), s, r, ys, s, trans(
            unchanged(change(ring, r, ring(s)), s, ring(r), r, apart), changed(ring, r, ring(s), r, Refl())
        ), lambda y: lambda m: untouched(ring, r, s, y, clear_y(y)(m)), second),
        leave_from(ring, swapped(ring, r, s), r, s, xs, r, changed(change(ring, r, ring(s)), s, ring(r), s, Refl()),
                   lambda y: lambda m: untouched(ring, r, s, y, clear_x(y)(m)), first),
    )


class Grouped[live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], top: Fn[Nat, Nat], items: Fn[Nat, List[Nat]], bound: Nat](Data):
    """``top`` names each node's root, and the ring through a root passes through exactly its group."""


@dataclass(frozen=True)
class Groups[live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], top: Fn[Nat, Nat], items: Fn[Nat, List[Nat]], bound: Nat](
    Grouped[live, up, ring, top, items, bound]
):
    paths: Pi[Nat, lambda x: Fn[Eq[live(x), True], Rooted[up, x, top(x), bound]]]
    loops: Pi[Nat, lambda x: Fn[Eq[live(x), True], Eq[top(x), x], Chain[ring, x, items(x), x]]]
    owns: Pi[Nat, lambda x: Pi[Nat, lambda y: Fn[Eq[live(x), True], Eq[top(x), x], Member[y, items(x)], Eq[top(y), x]]]]
    every: Pi[Nat, lambda y: Fn[Eq[live(y), True], Or[Eq[y, top(y)], Member[y, items(top(y))]]]]
    once: Pi[Nat, lambda x: Fn[Eq[live(x), True], Eq[top(x), x], Member[x, items(x)], Empty]]


def top_after(top: Fn[Nat, Nat], r: Nat, s: Nat) -> Fn[Nat, Nat]:
    return lambda x: led(r, s, top(x))


def items_after(items: Fn[Nat, List[Nat]], r: Nat, s: Nat) -> Fn[Nat, List[Nat]]:
    return lambda x: joined(items(s), s, items(r)) if x == r else items(x)


def pick_list(c: Bool, a: List[Nat], b: List[Nat], e: Eq[c, True]) -> Eq[a if c else b, a]:
    match e:
        case Refl():
            return Refl()


def items_joined(items: Fn[Nat, List[Nat]], r: Nat, s: Nat, x: Nat, same: Eq[x == r, True]) -> Eq[items_after(items, r, s)(x), joined(items(s), s, items(r))]:
    return pick_list(x == r, joined(items(s), s, items(r)), items(x), same)


def pass_list(c: Bool, a: List[Nat], b: List[Nat], e: Eq[c, False]) -> Eq[a if c else b, b]:
    match e:
        case Refl():
            return Refl()


def items_left(items: Fn[Nat, List[Nat]], r: Nat, s: Nat, x: Nat, other: Eq[x == r, False]) -> Eq[items_after(items, r, s)(x), items(x)]:
    return pass_list(x == r, joined(items(s), s, items(r)), items(x), other)


def chain_items(ring: Fn[Nat, Nat], x: Nat, xs: List[Nat], ys: List[Nat], same: Eq[ys, xs], chain: Chain[ring, x, xs, x]) -> Chain[ring, x, ys, x]:
    match same:
        case Refl():
            return chain


def member_items(y: Nat, xs: List[Nat], ys: List[Nat], same: Eq[ys, xs], m: Member[y, ys]) -> Member[y, xs]:
    match same:
        case Refl():
            return m


def chain_at(ring: Fn[Nat, Nat], x: Nat, r: Nat, items: List[Nat], same: Eq[x, r], chain: Chain[ring, r, items, r]) -> Chain[ring, x, items, x]:
    match same:
        case Refl():
            return chain


def still_root(top: Fn[Nat, Nat], r: Nat, s: Nat, x: Nat, apart: Eq[r == s, False], root: Eq[top_after(top, r, s)(x), x]) -> Or[
    Eq[x, r], And[Eq[top(x), x], And[Eq[x == r, False], Eq[x == s, False]]]
]:
    """A root after the join was one before it, and is not ``s``."""
    match look(top(x) == s):
        case Inl(low):
            return Inl(sym(trans(sym(pick(top(x) == s, r, top(x), low)), root)))
        case Inr(other):
            match look(x == r):
                case Inl(same):
                    return Inl(nat_eq_true(x, r, same))
                case Inr(no_r):
                    return Inr(Both(trans(sym(pass_by(top(x) == s, r, top(x), other)), root), Both(no_r, not_same(top(x), x, s, trans(
                        sym(pass_by(top(x) == s, r, top(x), other)), root
                    ), other))))


def elsewhere(top: Fn[Nat, Nat], x: Nat, r: Nat, s: Nat, y: Nat, up_y: Eq[top(y), x], root: Eq[top(s), s], other: Eq[x == s, False]) -> Eq[y == s, False]:
    """A member of the group of ``x`` is not the root of another."""
    return differ(y, s, lambda same: true_is_false(x == s, nat_eq_of_eq(x, s, trans(
        sym(up_y), trans(cong(top, same), root)
    )), other))


def into_items(items: Fn[Nat, List[Nat]], r: Nat, s: Nat, x: Nat, y: Nat, same: Eq[x, r], m: Member[y, joined(items(s), s, items(r))]) -> Member[
    y, items_after(items, r, s)(x)
]:
    return member_items(y, items_after(items, r, s)(x), joined(items(s), s, items(r)), sym(items_joined(items, r, s, x, nat_eq_of_eq(x, r, same))), m)


def member_at(items: Fn[Nat, List[Nat]], x: Nat, r: Nat, y: Nat, same: Eq[x, r], m: Member[y, items(x)]) -> Member[y, items(r)]:
    match same:
        case Refl():
            return m


def below(items: Fn[Nat, List[Nat]], r: Nat, s: Nat, y: Nat, t: Nat, low: Eq[t, s], was: Or[Eq[y, t], Member[y, items(t)]]) -> Member[
    y, joined(items(s), s, items(r))
]:
    match was:
        case Inl(here):
            return joined_middle(items(s), s, items(r), y, trans(here, low))
        case Inr(m):
            return joined_left(items(s), s, items(r), y, member_at(items, t, s, y, low, m))


def every_after(top: Fn[Nat, Nat], items: Fn[Nat, List[Nat]], r: Nat, s: Nat, y: Nat, apart: Eq[r == s, False], was: Or[
    Eq[y, top(y)], Member[y, items(top(y))]
]) -> Or[Eq[y, top_after(top, r, s)(y)], Member[y, items_after(items, r, s)(top_after(top, r, s)(y))]]:
    match look(top(y) == s):
        case Inl(low):
            return Inr(into_items(items, r, s, top_after(top, r, s)(y), y, pick(top(y) == s, r, top(y), low), below(
                items, r, s, y, top(y), nat_eq_true(top(y), s, low), was
            )))
        case Inr(other):
            match look(top(y) == r), was:
                case (Inl(high), Inl(here)):
                    return Inl(trans(here, sym(pass_by(top(y) == s, r, top(y), other))))
                case (Inl(high), Inr(m)):
                    return Inr(into_items(
                        items, r, s, top_after(top, r, s)(y), y, trans(pass_by(top(y) == s, r, top(y), other), nat_eq_true(top(y), r, high)),
                        joined_right(items(s), s, items(r), y, member_at(items, top(y), r, y, nat_eq_true(top(y), r, high), m)),
                    ))
                case (Inr(_), Inl(here)):
                    return Inl(trans(here, sym(pass_by(top(y) == s, r, top(y), other))))
                case (Inr(no_r), Inr(m)):
                    return Inr(member_items(
                        y, items_after(items, r, s)(top_after(top, r, s)(y)), items(top(y)),
                        sym(trans(cong(items_after(items, r, s), pass_by(top(y) == s, r, top(y), other)), items_left(items, r, s, top(y), no_r))), m,
                    ))


def renamed(y: Nat, r: Nat, items: List[Nat], same: Eq[y, r], m: Member[y, items]) -> Member[r, items]:
    match same:
        case Refl():
            return m


def not_itself(y: Nat, r: Nat, items: List[Nat], never: Fn[Member[r, items], Empty], m: Member[y, items]) -> Eq[y == r, False]:
    return differ(y, r, lambda same: never(renamed(y, r, items, same, m)))


def turned(r: Nat, s: Nat, apart: Eq[r == s, False]) -> Eq[s == r, False]:
    return differ(s, r, lambda same: true_is_false(r == s, nat_eq_of_eq(r, s, sym(same)), apart))


def ring_after(
    live: Fn[Nat, Bool], ring: Fn[Nat, Nat], top: Fn[Nat, Nat], items: Fn[Nat, List[Nat]], r: Nat, s: Nat, x: Nat,
    lr: Eq[live(r), True], ls: Eq[live(s), True], lx: Eq[live(x), True], apart: Eq[r == s, False], tr: Eq[top(r), r], ts: Eq[top(s), s],
    loops: Pi[Nat, lambda x: Fn[Eq[live(x), True], Eq[top(x), x], Chain[ring, x, items(x), x]]],
    owns: Pi[Nat, lambda x: Pi[Nat, lambda y: Fn[Eq[live(x), True], Eq[top(x), x], Member[y, items(x)], Eq[top(y), x]]]],
    once: Pi[Nat, lambda x: Fn[Eq[live(x), True], Eq[top(x), x], Member[x, items(x)], Empty]],
    which: Or[Eq[x, r], And[Eq[top(x), x], And[Eq[x == r, False], Eq[x == s, False]]]],
) -> Chain[swapped(ring, r, s), x, items_after(items, r, s)(x), x]:
    match which:
        case Inl(same):
            return chain_items(
                swapped(ring, r, s), x, joined(items(s), s, items(r)), items_after(items, r, s)(x),
                items_joined(items, r, s, x, nat_eq_of_eq(x, r, same)), chain_at(
                    swapped(ring, r, s), x, r, joined(items(s), s, items(r)), same, one_ring(
                        ring, r, s, items(r), items(s), apart,
                        lambda y: lambda m: Both(
                            not_itself(y, r, items(r), once(r)(lr)(tr), m), elsewhere(top, r, r, s, y, owns(r)(y)(lr)(tr)(m), ts, apart)
                        ),
                        lambda y: lambda m: Both(
                            elsewhere(top, s, s, r, y, owns(s)(y)(ls)(ts)(m), tr, turned(r, s, apart)), not_itself(y, s, items(s), once(s)(ls)(ts), m)
                        ),
                        loops(r)(lr)(tr), loops(s)(ls)(ts),
                    )
                ),
            )
        case Inr(Both(tx, Both(no_r, no_s))):
            return chain_items(
                swapped(ring, r, s), x, items(x), items_after(items, r, s)(x), items_left(items, r, s, x, no_r), leave_from(
                    ring, swapped(ring, r, s), x, x, items(x), x, untouched(ring, r, s, x, Both(no_r, no_s)),
                    lambda y: lambda m: untouched(ring, r, s, y, Both(
                        elsewhere(top, x, x, r, y, owns(x)(y)(lx)(tx)(m), tr, no_r), elsewhere(top, x, x, s, y, owns(x)(y)(lx)(tx)(m), ts, no_s)
                    )), loops(x)(lx)(tx),
                )
            )


def never_twice(
    live: Fn[Nat, Bool], top: Fn[Nat, Nat], items: Fn[Nat, List[Nat]], r: Nat, s: Nat, lr: Eq[live(r), True], ls: Eq[live(s), True],
    apart: Eq[r == s, False], tr: Eq[top(r), r], ts: Eq[top(s), s],
    owns: Pi[Nat, lambda x: Pi[Nat, lambda y: Fn[Eq[live(x), True], Eq[top(x), x], Member[y, items(x)], Eq[top(y), x]]]],
    once: Pi[Nat, lambda x: Fn[Eq[live(x), True], Eq[top(x), x], Member[x, items(x)], Empty]],
    m: Or[Member[r, items(s)], Or[Eq[r, s], Member[r, items(r)]]],
) -> Empty:
    match m:
        case Inl(low):
            return true_is_false(r == s, nat_eq_of_eq(r, s, trans(sym(tr), owns(s)(r)(ls)(ts)(low))), apart)
        case Inr(Inl(same)):
            return true_is_false(r == s, nat_eq_of_eq(r, s, same), apart)
        case Inr(Inr(high)):
            return once(r)(lr)(tr)(high)


def once_after(
    live: Fn[Nat, Bool], top: Fn[Nat, Nat], items: Fn[Nat, List[Nat]], r: Nat, s: Nat, x: Nat,
    lr: Eq[live(r), True], ls: Eq[live(s), True], lx: Eq[live(x), True], apart: Eq[r == s, False], tr: Eq[top(r), r], ts: Eq[top(s), s],
    owns: Pi[Nat, lambda x: Pi[Nat, lambda y: Fn[Eq[live(x), True], Eq[top(x), x], Member[y, items(x)], Eq[top(y), x]]]],
    once: Pi[Nat, lambda x: Fn[Eq[live(x), True], Eq[top(x), x], Member[x, items(x)], Empty]],
    which: Or[Eq[x, r], And[Eq[top(x), x], And[Eq[x == r, False], Eq[x == s, False]]]], m: Member[x, items_after(items, r, s)(x)],
) -> Empty:
    match which:
        case Inl(same):
            return never_twice(live, top, items, r, s, lr, ls, apart, tr, ts, owns, once, in_joined(items(s), s, items(r), r, renamed(
                x, r, joined(items(s), s, items(r)), same, member_items(
                    x, joined(items(s), s, items(r)), items_after(items, r, s)(x), items_joined(items, r, s, x, nat_eq_of_eq(x, r, same)), m
                )
            )))
        case Inr(Both(tx, Both(no_r, no_s))):
            return once(x)(lx)(tx)(member_items(x, items(x), items_after(items, r, s)(x), items_left(items, r, s, x, no_r), m))


def split_member(
    top: Fn[Nat, Nat], r: Nat, s: Nat, y: Nat, apart: Eq[r == s, False], one: Or[Eq[top(y), s], Eq[top(y), r]],
) -> Eq[top_after(top, r, s)(y), r]:
    match one:
        case Inl(low):
            return pick(top(y) == s, r, top(y), nat_eq_of_eq(top(y), s, low))
        case Inr(high):
            return trans(pass_by(top(y) == s, r, top(y), not_same(r, top(y), s, sym(high), apart)), high)


def owner_split(
    live: Fn[Nat, Bool], top: Fn[Nat, Nat], items: Fn[Nat, List[Nat]], r: Nat, s: Nat, y: Nat, lr: Eq[live(r), True], ls: Eq[live(s), True],
    tr: Eq[top(r), r], ts: Eq[top(s), s],
    owns: Pi[Nat, lambda x: Pi[Nat, lambda y: Fn[Eq[live(x), True], Eq[top(x), x], Member[y, items(x)], Eq[top(y), x]]]],
    m: Or[Member[y, items(s)], Or[Eq[y, s], Member[y, items(r)]]],
) -> Or[Eq[top(y), s], Eq[top(y), r]]:
    match m:
        case Inl(low):
            return Inl(owns(s)(y)(ls)(ts)(low))
        case Inr(Inl(same)):
            return Inl(trans(cong(top, same), ts))
        case Inr(Inr(high)):
            return Inr(owns(r)(y)(lr)(tr)(high))


def owner_kept(top: Fn[Nat, Nat], r: Nat, s: Nat, x: Nat, y: Nat, no_s: Eq[x == s, False], e: Eq[top(y), x]) -> Eq[top_after(top, r, s)(y), x]:
    return trans(pass_by(top(y) == s, r, top(y), not_same(x, top(y), s, sym(e), no_s)), e)


def owner_after(
    live: Fn[Nat, Bool], top: Fn[Nat, Nat], items: Fn[Nat, List[Nat]], r: Nat, s: Nat, x: Nat, y: Nat,
    lr: Eq[live(r), True], ls: Eq[live(s), True], lx: Eq[live(x), True], apart: Eq[r == s, False], tr: Eq[top(r), r], ts: Eq[top(s), s],
    owns: Pi[Nat, lambda x: Pi[Nat, lambda y: Fn[Eq[live(x), True], Eq[top(x), x], Member[y, items(x)], Eq[top(y), x]]]],
    which: Or[Eq[x, r], And[Eq[top(x), x], And[Eq[x == r, False], Eq[x == s, False]]]], m: Member[y, items_after(items, r, s)(x)],
) -> Eq[top_after(top, r, s)(y), x]:
    match which:
        case Inl(same):
            return trans(split_member(top, r, s, y, apart, owner_split(
                live, top, items, r, s, y, lr, ls, tr, ts, owns, in_joined(items(s), s, items(r), y, member_items(
                    y, joined(items(s), s, items(r)), items_after(items, r, s)(x), items_joined(items, r, s, x, nat_eq_of_eq(x, r, same)), m
                ))
            )), sym(same))
        case Inr(Both(tx, Both(no_r, no_s))):
            return owner_kept(top, r, s, x, y, no_s, owns(x)(y)(lx)(tx)(member_items(
                y, items(x), items_after(items, r, s)(x), items_left(items, r, s, x, no_r), m
            )))


def groups_joined(
    live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], top: Fn[Nat, Nat], items: Fn[Nat, List[Nat]], bound: Nat, r: Nat, s: Nat,
    lr: Eq[live(r), True], ls: Eq[live(s), True], root: Eq[up(r), r], child: Eq[up(s), s], apart: Eq[r == s, False],
    tr: Eq[top(r), r], ts: Eq[top(s), s],
    paths: Pi[Nat, lambda x: Fn[Eq[live(x), True], Rooted[up, x, top(x), bound]]],
    loops: Pi[Nat, lambda x: Fn[Eq[live(x), True], Eq[top(x), x], Chain[ring, x, items(x), x]]],
    owns: Pi[Nat, lambda x: Pi[Nat, lambda y: Fn[Eq[live(x), True], Eq[top(x), x], Member[y, items(x)], Eq[top(y), x]]]],
    every: Pi[Nat, lambda y: Fn[Eq[live(y), True], Or[Eq[y, top(y)], Member[y, items(top(y))]]]],
    once: Pi[Nat, lambda x: Fn[Eq[live(x), True], Eq[top(x), x], Member[x, items(x)], Empty]],
) -> Grouped[live, change(up, s, r), swapped(ring, r, s), top_after(top, r, s), items_after(items, r, s), suc(bound)]:
    return Groups(
        lambda x: lambda lx: joining_keeps(up, r, s, x, top(x), bound, apart, root, child, paths(x)(lx)),
        lambda x: lambda lx: lambda rx: ring_after(live, ring, top, items, r, s, x, lr, ls, lx, apart, tr, ts, loops, owns, once, still_root(
            top, r, s, x, apart, rx
        )),
        lambda x: lambda y: lambda lx: lambda rx: lambda m: owner_after(live, top, items, r, s, x, y, lr, ls, lx, apart, tr, ts, owns, still_root(
            top, r, s, x, apart, rx
        ), m),
        lambda y: lambda ly: every_after(top, items, r, s, y, apart, every(y)(ly)),
        lambda x: lambda lx: lambda rx: lambda m: once_after(live, top, items, r, s, x, lr, ls, lx, apart, tr, ts, owns, once, still_root(
            top, r, s, x, apart, rx
        ), m),
    )


def groups_join(
    live: Fn[Nat, Bool], up: Fn[Nat, Nat], ring: Fn[Nat, Nat], top: Fn[Nat, Nat], items: Fn[Nat, List[Nat]], bound: Nat, r: Nat, s: Nat,
    lr: Eq[live(r), True], ls: Eq[live(s), True], root: Eq[up(r), r], child: Eq[up(s), s], apart: Eq[r == s, False],
    groups: Grouped[live, up, ring, top, items, bound],
) -> Grouped[live, change(up, s, r), swapped(ring, r, s), top_after(top, r, s), items_after(items, r, s), suc(bound)]:
    match groups:
        case Groups(paths, loops, owns, every, once):
            return groups_joined(
                live, up, ring, top, items, bound, r, s, lr, ls, root, child, apart, sym(own_root(up, r, top(r), bound, root, paths(r)(lr))),
                sym(own_root(up, s, top(s), bound, child, paths(s)(ls))), paths, loops, owns, every, once,
            )


def nothing_in(x: Nat, m: Member[x, Nil()]) -> Empty:
    return impossible(m)


def no_item(y: Nat, x: Nat, m: Member[y, Nil()]) -> Eq[y, x]:
    return impossible(m)


def alone(live: Fn[Nat, Bool]) -> Grouped[live, lambda x: x, lambda x: x, lambda x: x, lambda _: Nil(), 0]:
    """At the start each node is a group of its own."""
    return Groups(
        lambda x: lambda _: Top(Refl(), Refl()), lambda x: lambda _: lambda _: Arrive(Refl()), lambda x: lambda y: lambda _: lambda _: lambda m: no_item(y, x, m),
        lambda y: lambda _: Inl(Refl()), lambda x: lambda _: lambda _: lambda m: nothing_in(x, m),
    )
