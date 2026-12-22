"""What marking has done so far: which nodes gained the mark, and which are queued."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_of_eq, nat_eq_true
from pcc.proof.collection import First, Later, Member
from pcc.proof.collector_batch import at
from pcc.proof.collector_refinement import Layout, branch, chosen, covered, look, otherwise
from pcc.proof.memory import Bits, Flags, flags_and, flags_or, flags_zero
from pcc.proof.prelude import Cons, Empty, Eq, Inl, Inr, List, Nil, Or, Refl, absurd, cong, subst, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible, linear, suc


# -- the mark bit ------------------------------------------------------------

def seen(f: Flags) -> Bool:
    """The source's test for the mark."""
    return not flags_zero(flags_and(f, Bits(True, False, False, False, False, False, False)))


def lit(f: Flags) -> Flags:
    return flags_or(f, Bits(True, False, False, False, False, False, False))


def lit_seen(f: Flags) -> Eq[seen(lit(f)), True]:
    match f:
        case Bits(_, _, _, _, _, _, _):
            return Refl()


def lit_twice(f: Flags) -> Eq[lit(lit(f)), lit(f)]:
    match f:
        case Bits(_, _, _, _, _, _, _):
            return Refl()


def lit_chosen(active: Flags, f: Flags) -> Eq[chosen(active, lit(f)), chosen(active, f)]:
    match f:
        case Bits(_, _, _, _, _, _, _):
            return Refl()


# -- more marks, nothing else ------------------------------------------------

def Grown(f: Fn[Nat, Flags], g: Fn[Nat, Flags]) -> Type:
    """``g`` is ``f`` with the mark added to some nodes."""
    return Pi[Nat, lambda v: Or[Eq[g(v), f(v)], Eq[g(v), lit(f(v))]]]


def grown_same(f: Fn[Nat, Flags]) -> Grown(f, f):
    return lambda v: Inl(Refl())


def grown_one(a: Flags, b: Flags, c: Flags, p: Or[Eq[b, a], Eq[b, lit(a)]], q: Or[Eq[c, b], Eq[c, lit(b)]]) -> Or[
    Eq[c, a], Eq[c, lit(a)]
]:
    match p, q:
        case (Inl(x), Inl(y)):
            return Inl(trans(y, x))
        case (Inl(x), Inr(y)):
            return Inr(trans(y, cong(lambda f: lit(f), x)))
        case (Inr(x), Inl(y)):
            return Inr(trans(y, x))
        case (Inr(x), Inr(y)):
            return Inr(trans(y, trans(cong(lambda f: lit(f), x), lit_twice(a))))


def grown_twice(f: Fn[Nat, Flags], g: Fn[Nat, Flags], h: Fn[Nat, Flags], p: Grown(f, g), q: Grown(g, h)) -> Grown(f, h):
    return lambda v: grown_one(f(v), g(v), h(v), p(v), q(v))


def seen_stays(a: Flags, b: Flags, p: Or[Eq[b, a], Eq[b, lit(a)]], e: Eq[seen(a), True]) -> Eq[seen(b), True]:
    match p:
        case Inl(x):
            return trans(cong(lambda f: seen(f), x), e)
        case Inr(x):
            return trans(cong(lambda f: seen(f), x), lit_seen(a))


def chosen_stays(active: Flags, a: Flags, b: Flags, p: Or[Eq[b, a], Eq[b, lit(a)]]) -> Eq[
    chosen(active, b), chosen(active, a)
]:
    match p:
        case Inl(x):
            return cong(lambda f: chosen(active, f), x)
        case Inr(x):
            return trans(cong(lambda f: chosen(active, f), x), lit_chosen(active, a))


def covered_stays(
    k: Layout, active: Flags, f: Fn[Nat, Flags], g: Fn[Nat, Flags], p: Grown(f, g), v: Nat,
) -> Eq[covered(k, active, g, v), covered(k, active, f, v)]:
    return cong(lambda b: k.tracked(v) and b, chosen_stays(active, f(v), g(v), p(v)))


def paint(f: Fn[Nat, Flags], c: Nat) -> Fn[Nat, Flags]:
    return at(c, lit(f(c)), f)


def painted_here(f: Fn[Nat, Flags], c: Nat, v: Nat, e: Eq[v == c, True]) -> Eq[paint(f, c)(v), lit(f(v))]:
    return trans(branch(e, Refl()), cong(lambda x: lit(f(x)), sym(nat_eq_true(v, c, e))))


def paint_grows(f: Fn[Nat, Flags], c: Nat, v: Nat) -> Or[Eq[paint(f, c)(v), f(v)], Eq[paint(f, c)(v), lit(f(v))]]:
    match look(v == c):
        case Inl(same):
            return Inr(painted_here(f, c, v, same))
        case Inr(other):
            return Inl(otherwise(other, Refl()))


# -- objects that are still to be marked -------------------------------------

def size(items: List[Nat]) -> Nat:
    match items:
        case Nil():
            return 0
        case Cons(_, rest):
            return suc(size(rest))


def one(b: Bool) -> Nat:
    return 1 if b else 0


def open_(k: Layout, active: Flags, f: Fn[Nat, Flags], v: Nat) -> Bool:
    return covered(k, active, f, v) and not seen(f(v))


def room(k: Layout, active: Flags, f: Fn[Nat, Flags], every: List[Nat]) -> Nat:
    """How many of ``every`` the marking could still reach."""
    match every:
        case Nil():
            return 0
        case Cons(v, rest):
            return one(open_(k, active, f, v)) + room(k, active, f, rest)


def never(e: Eq[False, True]) -> Empty:
    return impossible(e)


def closed_stays(x: Bool, y: Bool, a: Bool, b: Bool, same: Eq[y, x], more: Fn[Eq[a, True], Eq[b, True]]) -> Eq[
    one(y and not b) <= one(x and not a), True
]:
    match same:
        case Refl():
            match x, a, b:
                case (False, _, _):
                    return Refl()
                case (True, False, False):
                    return Refl()
                case (True, False, True):
                    return Refl()
                case (True, True, True):
                    return Refl()
                case (True, True, False):
                    return absurd(never(more(Refl())))


def add_least(a: Nat, b: Nat, c: Nat, d: Nat, p: Eq[a <= b, True], q: Eq[c <= d, True]) -> Eq[a + c <= b + d, True]:
    return linear(p, q)


def room_shrinks(
    k: Layout, active: Flags, f: Fn[Nat, Flags], g: Fn[Nat, Flags], p: Grown(f, g), every: List[Nat],
) -> Eq[room(k, active, g, every) <= room(k, active, f, every), True]:
    match every:
        case Nil():
            return Refl()
        case Cons(v, rest):
            return add_least(
                one(open_(k, active, g, v)), one(open_(k, active, f, v)), room(k, active, g, rest),
                room(k, active, f, rest),
                closed_stays(
                    covered(k, active, f, v), covered(k, active, g, v), seen(f(v)), seen(g(v)),
                    covered_stays(k, active, f, g, p, v), lambda e: seen_stays(f(v), g(v), p(v), e),
                ),
                room_shrinks(k, active, f, g, p, rest),
            )


def closes(x: Bool, a: Bool, y: Bool, b: Bool, cover: Eq[x, True], new: Eq[a, False], done: Eq[b, True]) -> Eq[
    suc(one(y and not b)) <= one(x and not a), True
]:
    match cover, new, done:
        case (Refl(), Refl(), Refl()):
            match y:
                case True:
                    return Refl()
                case False:
                    return Refl()


def add_less(a: Nat, b: Nat, c: Nat, d: Nat, p: Eq[suc(a) <= b, True], q: Eq[c <= d, True]) -> Eq[
    suc(a + c) <= b + d, True
]:
    return linear(p, q)


def add_least_less(a: Nat, b: Nat, c: Nat, d: Nat, p: Eq[a <= b, True], q: Eq[suc(c) <= d, True]) -> Eq[
    suc(a + c) <= b + d, True
]:
    return linear(p, q)


def paint_sees(f: Fn[Nat, Flags], c: Nat, v: Nat, e: Eq[v, c]) -> Eq[seen(paint(f, c)(v)), True]:
    return trans(cong(lambda x: seen(x), painted_here(f, c, v, nat_eq_of_eq(v, c, e))), lit_seen(f(v)))


def paint_uses_room(
    k: Layout, active: Flags, f: Fn[Nat, Flags], c: Nat, every: List[Nat], here: Member[c, every],
    cover: Eq[covered(k, active, f, c), True], new: Eq[seen(f(c)), False],
) -> Eq[suc(room(k, active, paint(f, c), every)) <= room(k, active, f, every), True]:
    match every, here:
        case (Cons(v, rest), First()):
            return add_less(
                one(open_(k, active, paint(f, c), v)), one(open_(k, active, f, v)),
                room(k, active, paint(f, c), rest), room(k, active, f, rest),
                closes(
                    covered(k, active, f, v), seen(f(v)), covered(k, active, paint(f, c), v), seen(paint(f, c)(v)),
                    cover, new, paint_sees(f, c, v, Refl()),
                ),
                room_shrinks(k, active, f, paint(f, c), lambda x: paint_grows(f, c, x), rest),
            )
        case (Cons(v, rest), Later(below)):
            return add_least_less(
                one(open_(k, active, paint(f, c), v)), one(open_(k, active, f, v)),
                room(k, active, paint(f, c), rest), room(k, active, f, rest),
                closed_stays(
                    covered(k, active, f, v), covered(k, active, paint(f, c), v), seen(f(v)), seen(paint(f, c)(v)),
                    covered_stays(k, active, f, paint(f, c), lambda x: paint_grows(f, c, x), v),
                    lambda e: seen_stays(f(v), paint(f, c)(v), paint_grows(f, c, v), e),
                ),
                paint_uses_room(k, active, f, c, rest, below, cover, new),
            )


# -- progress ----------------------------------------------------------------

def Settled(k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], f: Fn[Nat, Flags], u: Nat) -> Type:
    """Everything that ``u`` refers to and the verdict covers is marked."""
    return Pi[Nat, lambda t: Fn[Member[t, refs(u)], Eq[covered(k, active, f, t), True], Eq[seen(f(t)), True]]]


def settled_stays(
    k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], f: Fn[Nat, Flags], g: Fn[Nat, Flags], p: Grown(f, g), u: Nat,
    s: Settled(k, active, refs, f, u),
) -> Settled(k, active, refs, g, u):
    return lambda t: lambda edge: lambda cover: seen_stays(
        f(t), g(t), p(t), s(t)(edge)(trans(sym(covered_stays(k, active, f, g, p, t)), cover))
    )


class Progress[
    k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], every: List[Nat],
    f: Fn[Nat, Flags], gray: List[Nat], g: Fn[Nat, Flags], more: List[Nat],
](Data):
    """From the marks ``f`` and the queue ``gray`` to the marks ``g`` and the queue ``more``."""


@dataclass(frozen=True)
class Onward[
    k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], every: List[Nat],
    f: Fn[Nat, Flags], gray: List[Nat], g: Fn[Nat, Flags], more: List[Nat],
](Progress[k, active, refs, every, f, gray, g, more]):
    grown: Grown(f, g)
    queue: Pi[Nat, lambda v: Fn[Member[v, gray], Member[v, more]]]
    fresh: Pi[Nat, lambda v: Fn[
        Eq[seen(g(v)), True], Or[Eq[seen(f(v)), True], Or[Member[v, more], Settled(k, active, refs, g, v)]]
    ]]
    work: Eq[room(k, active, g, every) + size(more) <= room(k, active, f, every) + size(gray), True]


def at_most_itself(n: Nat) -> Eq[n <= n, True]:
    return linear()


def stand(
    k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], every: List[Nat], f: Fn[Nat, Flags], gray: List[Nat],
) -> Progress[k, active, refs, every, f, gray, f, gray]:
    return Onward(
        grown_same(f), lambda v: lambda m: m, lambda v: lambda e: Inl(e),
        at_most_itself(room(k, active, f, every) + size(gray)),
    )


def fresh_twice(
    k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], f: Fn[Nat, Flags], g: Fn[Nat, Flags], h: Fn[Nat, Flags],
    more: List[Nat], most: List[Nat], v: Nat, q: Grown(g, h), queue: Fn[Member[v, more], Member[v, most]],
    first: Fn[Eq[seen(g(v)), True], Or[Eq[seen(f(v)), True], Or[Member[v, more], Settled(k, active, refs, g, v)]]],
    second: Or[Eq[seen(g(v)), True], Or[Member[v, most], Settled(k, active, refs, h, v)]],
) -> Or[Eq[seen(f(v)), True], Or[Member[v, most], Settled(k, active, refs, h, v)]]:
    match second:
        case Inr(rest):
            return Inr(rest)
        case Inl(old):
            match first(old):
                case Inl(older):
                    return Inl(older)
                case Inr(Inl(queued)):
                    return Inr(Inl(queue(queued)))
                case Inr(Inr(settled)):
                    return Inr(Inr(settled_stays(k, active, refs, g, h, q, v, settled)))


def at_most(a: Nat, b: Nat, c: Nat, p: Eq[a <= b, True], q: Eq[b <= c, True]) -> Eq[a <= c, True]:
    return linear(p, q)


def onward(
    k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], every: List[Nat], f: Fn[Nat, Flags], gray: List[Nat],
    g: Fn[Nat, Flags], more: List[Nat], h: Fn[Nat, Flags], most: List[Nat],
    p: Progress[k, active, refs, every, f, gray, g, more], q: Progress[k, active, refs, every, g, more, h, most],
) -> Progress[k, active, refs, every, f, gray, h, most]:
    match p, q:
        case (Onward(grown, queue, fresh, work), Onward(grown2, queue2, fresh2, work2)):
            return Onward(
                grown_twice(f, g, h, grown, grown2), lambda v: lambda m: queue2(v)(queue(v)(m)),
                lambda v: lambda e: fresh_twice(
                    k, active, refs, f, g, h, more, most, v, grown2, queue2(v), fresh(v), fresh2(v)(e)
                ),
                at_most(
                    room(k, active, h, every) + size(most), room(k, active, g, every) + size(more),
                    room(k, active, f, every) + size(gray), work2, work,
                ),
            )


def painted_fresh(f: Fn[Nat, Flags], c: Nat, v: Nat, e: Eq[seen(paint(f, c)(v)), True]) -> Or[
    Eq[v, c], Eq[seen(f(v)), True]
]:
    match look(v == c):
        case Inl(same):
            return Inl(nat_eq_true(v, c, same))
        case Inr(other):
            return Inr(trans(cong(lambda x: seen(x), sym(otherwise(other, Refl()))), e))


def queued_first(v: Nat, c: Nat, gray: List[Nat], e: Eq[v, c]) -> Member[v, Cons(c, gray)]:
    match e:
        case Refl():
            return First()


def push_fresh(
    k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], f: Fn[Nat, Flags], gray: List[Nat], c: Nat, v: Nat,
    e: Eq[seen(paint(f, c)(v)), True],
) -> Or[Eq[seen(f(v)), True], Or[Member[v, Cons(c, gray)], Settled(k, active, refs, paint(f, c), v)]]:
    match painted_fresh(f, c, v, e):
        case Inl(same):
            return Inr(Inl(queued_first(v, c, gray, same)))
        case Inr(old):
            return Inl(old)


def push_work(a: Nat, b: Nat, n: Nat, p: Eq[suc(a) <= b, True]) -> Eq[a + suc(n) <= b + n, True]:
    return linear(p)


def pushes(
    k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], every: List[Nat], f: Fn[Nat, Flags], gray: List[Nat], c: Nat,
    here: Member[c, every], cover: Eq[covered(k, active, f, c), True], new: Eq[seen(f(c)), False],
) -> Progress[k, active, refs, every, f, gray, paint(f, c), Cons(c, gray)]:
    """A new mark, and its object in the queue."""
    return Onward(
        lambda v: paint_grows(f, c, v), lambda v: lambda m: Later(m),
        lambda v: lambda e: push_fresh(k, active, refs, f, gray, c, v, e),
        push_work(
            room(k, active, paint(f, c), every), room(k, active, f, every), size(gray),
            paint_uses_room(k, active, f, c, every, here, cover, new),
        ),
    )


def scan_fresh(
    k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], f: Fn[Nat, Flags], g: Fn[Nat, Flags], more: List[Nat],
    c: Nat, v: Nat, settled: Settled(k, active, refs, g, c),
    old: Or[Eq[seen(paint(f, c)(v)), True], Or[Member[v, more], Settled(k, active, refs, g, v)]],
) -> Or[Eq[seen(f(v)), True], Or[Member[v, more], Settled(k, active, refs, g, v)]]:
    match old:
        case Inr(rest):
            return Inr(rest)
        case Inl(marked):
            match painted_fresh(f, c, v, marked):
                case Inr(before):
                    return Inl(before)
                case Inl(same):
                    return Inr(Inr(subst(lambda x: Settled(k, active, refs, g, x), sym(same), settled)))


def loosen(a: Nat, b: Nat, c: Nat, n: Nat, p: Eq[a <= b + n, True], q: Eq[suc(b) <= c, True]) -> Eq[a <= c + n, True]:
    return linear(p, q)


def scans(
    k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], every: List[Nat], f: Fn[Nat, Flags], gray: List[Nat], c: Nat,
    g: Fn[Nat, Flags], more: List[Nat],
    here: Member[c, every], cover: Eq[covered(k, active, f, c), True], new: Eq[seen(f(c)), False],
    p: Progress[k, active, refs, every, paint(f, c), gray, g, more], settled: Settled(k, active, refs, g, c),
) -> Progress[k, active, refs, every, f, gray, g, more]:
    """A new mark whose object was read at once instead of queued."""
    match p:
        case Onward(grown, queue, fresh, work):
            return Onward(
                grown_twice(f, paint(f, c), g, lambda v: paint_grows(f, c, v), grown), queue,
                lambda v: lambda e: scan_fresh(k, active, refs, f, g, more, c, v, settled, fresh(v)(e)),
                loosen(
                    room(k, active, g, every) + size(more), room(k, active, paint(f, c), every),
                    room(k, active, f, every), size(gray), work,
                    paint_uses_room(k, active, f, c, every, here, cover, new),
                ),
            )
