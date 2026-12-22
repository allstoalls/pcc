"""The runtime's roots: the pinned objects, from the list of all nodes or from the subset's records."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.collector_batch import inside_array, next_size, past_array
from pcc.proof.collector_marking import Known, Knows
from pcc.proof.collector_passes import (
    Pass, Passed, Stands, aims, and_then, ends_as, global_now, marks_object, nobody, nothing_done, word_now,
)
from pcc.proof.collector_progress import grown_same, room
from pcc.proof.collector_refinement import (
    Index, Indexed, Layout, and_left_false, branch, look, otherwise, reads_flags, reads_ptr, scratch_word, step, true_is_false,
)
from pcc.proof.collector_roots import AnObject, Names, NoObject, head_fuel, is_item, itself, link_now, many, none_left, plain_apart, tail_fuel
from pcc.proof.collector_source import (
    mark_runtime_roots_loop1, mark_runtime_roots_loop2, pcc_gc_backend0_mark_reachable, subset_node,
)
from pcc.proof.collector_worklist import Setting
from pcc.proof.memory import (
    At, Bits, Cell, Done, Flags, Global, Link, Memory, Null, Out, Ptr, State, World, bind, flags_and, flags_zero, is_gone, is_null, is_tagged,
    item, load_i32, load_ptr, same_ptr,
)
from pcc.proof.prelude import (
    Cons, Empty, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Or, Refl, Tt, Unit, absurd, cong, subst, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, impossible, linear, nonneg, suc


# -- pinned objects ----------------------------------------------------------

def pinned(f: Flags) -> Bool:
    return not flags_zero(flags_and(f, Bits(False, False, False, False, False, False, True)))


def is_pinned(own: Fn[Nat, Flags], v: Nat, item_: Maybe[Nat]) -> Bool:
    return is_item(v, item_) and pinned(own(v))


def some_pinned(own: Fn[Nat, Flags], v: Nat, items: List[Maybe[Nat]]) -> Bool:
    match items:
        case Nil():
            return False
        case Cons(first, rest):
            return is_pinned(own, v, first) or some_pinned(own, v, rest)


class Owned[k: Layout, m: Memory, own: Fn[Nat, Flags], item_: Maybe[Nat]](Data):
    """The flag word of an object, when there is one."""


@dataclass(frozen=True)
class NoOwn[k: Layout, m: Memory, own: Fn[Nat, Flags]](Owned[k, m, own, Nothing()]):
    pass


@dataclass(frozen=True)
class Own[k: Layout, m: Memory, own: Fn[Nat, Flags], u: Nat](Owned[k, m, own, Just(u)]):
    outside: Eq[k.is_node(u), False]
    word: Eq[m.heap(u)(12), State(own(u))]


def mark_pinned(fuel: Nat, w: World, m: Memory, x: Ptr) -> Out[Unit]:
    return bind(load_i32(m, x, 12), lambda m: lambda f: bind(
        bind(pcc_gc_backend0_mark_reachable(fuel, w, m, x), lambda m: lambda _: Done(m, Tt())) if (
            not flags_zero(flags_and(f, Bits(False, False, False, False, False, False, True)))
        ) else Done(m, Tt()),
        lambda m: lambda _: Done(m, Tt()),
    ))


def left_part(a: Bool, b: Bool, e: Eq[a and b, True]) -> Eq[a, True]:
    match a:
        case True:
            return Refl()
        case False:
            return impossible(e)


def right_part(a: Bool, b: Bool, e: Eq[a and b, True]) -> Eq[b, True]:
    match a:
        case True:
            return e
        case False:
            return impossible(e)


def same_pin(own: Fn[Nat, Flags], v: Nat, u: Nat, e: Eq[v == u, True], p: Eq[pinned(own(v)), True]) -> Eq[pinned(own(u)), True]:
    return subst(lambda x: Eq[pinned(own(x)), True], nat_eq_true(v, u, e), p)


def pin_clash(own: Fn[Nat, Flags], v: Nat, u: Nat, no: Eq[pinned(own(u)), False], e: Eq[is_pinned(own, v, Just(u)), True]) -> Empty:
    return true_is_false(
        pinned(own(u)), same_pin(own, v, u, left_part(v == u, pinned(own(v)), e), right_part(v == u, pinned(own(v)), e)), no
    )


def nothing_pinned(
    s: Setting, base: Memory, f: Fn[Nat, Flags], m: Memory, own: Fn[Nat, Flags], u: Nat, no: Eq[pinned(own(u)), False],
    out: Out[Unit], e: Eq[out, Done(m, Tt())], stands: Stands[s, base, f, m],
) -> Passed[s, base, f, lambda v: is_pinned(own, v, Just(u)), Unit, out]:
    return Pass(
        m, Tt(), f, e, stands, grown_same(f), lambda v: lambda e: Inl(e),
        lambda v: lambda e: lambda _: absurd(pin_clash(own, v, u, no, e)),
    )


def own_now(
    s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], own: Fn[Nat, Flags], u: Nat, outside: Eq[s.k.is_node(u), False],
    word: Eq[base.heap(u)(12), State(own(u))], stands: Stands[s, base, f, m],
) -> Eq[load_i32(m, At(u, 0), 12), Done(m, own(u))]:
    return reads_flags(m, At(u, 0), 12, own(u), word_now(
        s, base, f, m, stands, u, 12, State(own(u)), plain_apart(s.k.is_node(u), scratch_word(12), outside), Refl(), word
    ))


def marks_pinned(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], own: Fn[Nat, Flags], u: Nat,
    outside: Eq[s.k.is_node(u), False], word: Eq[base.heap(u)(12), State(own(u))], known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) < fuel, True],
) -> Passed[s, base, f, lambda v: is_pinned(own, v, Just(u)), Unit, mark_pinned(fuel, s.w, m, At(u, 0))]:
    match look(pinned(own(u))):
        case Inr(no):
            return nothing_pinned(
                s, base, f, m, own, u, no,
                mark_pinned(fuel, s.w, m, At(u, 0)),
                step(own_now(s, base, m, f, own, u, outside, word, stands), step(otherwise(no, Refl()), Refl())), stands,
            )
        case Inl(yes):
            match aims(
                s, base, f, lambda v: is_pinned(own, v, Just(u)), lambda v: v == u,
                pcc_gc_backend0_mark_reachable(fuel, s.w, m, At(u, 0)),
                lambda v: lambda e: left_part(v == u, pinned(own(v)), e), marks_object(fuel, s, base, m, f, u, known, stands, enough),
            ):
                case Pass(after, x, g, ended, stands2, grown, leaves, sees):
                    return Pass(
                        after, Tt(), g,
                        step(
                            own_now(s, base, m, f, own, u, outside, word, stands),
                            step(branch(yes, step(ended, Refl())), Refl()),
                        ),
                        stands2, grown, leaves, sees,
                    )


# -- the list of all nodes ---------------------------------------------------

class Chain[k: Layout, m: Memory, own: Fn[Nat, Flags], p: Ptr, items: List[Maybe[Nat]]](Data):
    """The nodes from ``p`` on, and the object of each. A node may have lost its object."""


@dataclass(frozen=True)
class ChainEnd[k: Layout, m: Memory, own: Fn[Nat, Flags]](Chain[k, m, own, Null(), Nil()]):
    pass


@dataclass(frozen=True)
class ChainNode[k: Layout, m: Memory, own: Fn[Nat, Flags], n: Nat, first: Maybe[Nat], rest: List[Maybe[Nat]]](
    Chain[k, m, own, At(n, 0), Cons(first, rest)]
):
    q: Ptr
    next: Ptr
    has_object: Eq[m.heap(n)(0), Link(q)]
    has_next: Eq[m.heap(n)(32), Link(next)]
    names: Names[q, first]
    owned: Owned[k, m, own, first]
    more: Chain[k, m, own, next, rest]


def mark_pinned_if(fuel: Nat, w: World, m: Memory, q: Ptr) -> Out[Unit]:
    return mark_pinned(fuel, w, m, q) if not is_null(q) and not is_tagged(q) else Done(m, Tt())


def neither(a: Bool, b: Bool, e: Eq[a or b, True]) -> Eq[not a and not b, False]:
    match a:
        case True:
            return Refl()
        case False:
            match b:
                case True:
                    return Refl()
                case False:
                    return impossible(e)


def marks_pinned_if(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], own: Fn[Nat, Flags], q: Ptr, first: Maybe[Nat],
    names: Names[q, first], owned: Owned[s.k, base, own, first], known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) < fuel, True],
) -> Passed[s, base, f, lambda v: is_pinned(own, v, first), Unit, mark_pinned_if(fuel, s.w, m, q)]:
    match first, names, owned:
        case (Just(u), AnObject(), Own(outside, word)):
            return marks_pinned(fuel, s, base, m, f, own, u, outside, word, known, stands, enough)
        case (Nothing(), NoObject(plain), NoOwn()):
            return nothing_done(
                s, base, f, m, Tt(), mark_pinned_if(fuel, s.w, m, q), otherwise(neither(is_null(q), is_tagged(q), plain), Refl()),
                stands,
            )


def and_right_false(a: Bool, b: Bool, e: Eq[b, False]) -> Eq[a and b, False]:
    match a:
        case True:
            return e
        case False:
            return Refl()


def node_link(
    s: Setting, base: Memory, g: Fn[Nat, Flags], m: Memory, stands: Stands[s, base, g, m], n: Nat, o: Nat, q: Ptr,
    apart: Eq[scratch_word(o), False], word: Eq[base.heap(n)(o), Link(q)],
) -> Eq[m.heap(n)(o), Link(q)]:
    """A word of a node that is no scratch word."""
    return word_now(s, base, g, m, stands, n, o, Link(q), and_right_false(s.k.is_node(n), scratch_word(o), apart), Refl(), word)


def then_next(fuel: Nat, w: World, m: Memory, n: Nat) -> Out[Unit]:
    return bind(load_ptr(m, At(n, 0), 32), lambda m: lambda p: mark_runtime_roots_loop2(fuel, w, m, p))


def marks_chain(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], own: Fn[Nat, Flags], p: Ptr, items: List[Maybe[Nat]],
    chain: Chain[s.k, base, own, p, items], known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + many(items) < fuel, True],
) -> Passed[s, base, f, lambda v: some_pinned(own, v, items), Unit, mark_runtime_roots_loop2(fuel, s.w, m, p)]:
    match fuel, p, items, chain:
        case (0, _, _, _):
            return absurd(none_left(room(s.k, s.active, f, s.every) + many(items), enough))
        case (_, Null(), Nil(), ChainEnd()):
            return nothing_done(s, base, f, m, Tt(), mark_runtime_roots_loop2(fuel, s.w, m, p), Refl(), stands)
        case (_, At(n, 0), Cons(first, rest), ChainNode(q, next_, has_object, has_next, names, owned, more)):
            return ends_as(
                s, base, f, lambda v: some_pinned(own, v, items), mark_runtime_roots_loop2(fuel, s.w, m, p),
                bind(mark_pinned_if(fuel, s.w, m, q), lambda m: lambda _: then_next(fuel - 1, s.w, m, n)),
                step(reads_ptr(m, At(n, 0), 0, q, node_link(s, base, f, m, stands, n, 0, q, Refl(), has_object)), Refl()),
                and_then(
                    s, base, f, lambda v: is_pinned(own, v, first), lambda v: some_pinned(own, v, rest),
                    mark_pinned_if(fuel, s.w, m, q), lambda m: lambda _: then_next(fuel - 1, s.w, m, n),
                    marks_pinned_if(
                        fuel, s, base, m, f, own, q, first, names, owned, known, stands,
                        head_fuel(room(s.k, s.active, f, s.every), many(items), fuel, enough),
                    ),
                    lambda m2: lambda _: lambda g: lambda stands2: lambda less: ends_as(
                        s, base, g, lambda v: some_pinned(own, v, rest), then_next(fuel - 1, s.w, m2, n),
                        mark_runtime_roots_loop2(fuel - 1, s.w, m2, next_),
                        step(
                            reads_ptr(m2, At(n, 0), 32, next_, node_link(s, base, g, m2, stands2, n, 32, next_, Refl(), has_next)),
                            Refl(),
                        ),
                        marks_chain(
                            fuel - 1, s, base, m2, g, own, next_, rest, more, known, stands2,
                            tail_fuel(
                                room(s.k, s.active, g, s.every), room(s.k, s.active, f, s.every), many(rest), fuel - 1, less, enough
                            ),
                        ),
                    ),
                ),
            )


# -- the subset's records ----------------------------------------------------

class Lost[w: World, k: Layout, m: Memory, q: Ptr, node: Ptr](Data):
    """The record does not describe a tracked object any more."""


@dataclass(frozen=True)
class NotTracked[w: World, k: Layout, m: Memory, q: Ptr, node: Ptr](Lost[w, k, m, q, node]):
    none: Eq[w.node_of(q), Null()]


@dataclass(frozen=True)
class Moved[w: World, k: Layout, m: Memory, q: Ptr, node: Ptr](Lost[w, k, m, q, node]):
    """The object has another node now."""
    now: Ptr
    found: Eq[w.node_of(q), now]
    some: Eq[is_null(now), False]
    other: Eq[same_ptr(now, node), False]


class Pairs[w: World, k: Layout, m: Memory, own: Fn[Nat, Flags], b: Nat, o: Nat, i: Nat, items: List[Maybe[Nat]]](Data):
    """The subset's records from index ``i`` on: a node and its object in each."""


@dataclass(frozen=True)
class NoPair[w: World, k: Layout, m: Memory, own: Fn[Nat, Flags], b: Nat, o: Nat, i: Nat](Pairs[w, k, m, own, b, o, i, Nil()]):
    pass


@dataclass(frozen=True)
class Pair_[w: World, k: Layout, m: Memory, own: Fn[Nat, Flags], b: Nat, o: Nat, i: Nat, u: Nat, rest: List[Maybe[Nat]]](
    Pairs[w, k, m, own, b, o, i, Cons(Just(u), rest)]
):
    tracked: Eq[k.tracked(u), True]
    apart: Eq[k.is_node(b), False]
    has_node: Eq[m.heap(b)(o + i * 16), Link(At(k.node(u), 0))]
    has_object: Eq[m.heap(b)(o + i * 16 + 8), Link(At(u, 0))]
    owner: Eq[m.heap(k.node(u))(0), Link(At(u, 0))]
    owned: Owned[k, m, own, Just(u)]
    more: Pairs[w, k, m, own, b, o, suc(i), rest]


@dataclass(frozen=True)
class Stale[w: World, k: Layout, m: Memory, own: Fn[Nat, Flags], b: Nat, o: Nat, i: Nat, rest: List[Maybe[Nat]]](
    Pairs[w, k, m, own, b, o, i, Cons(Nothing(), rest)]
):
    q: Ptr
    node: Ptr
    apart: Eq[k.is_node(b), False]
    has_node: Eq[m.heap(b)(o + i * 16), Link(node)]
    has_object: Eq[m.heap(b)(o + i * 16 + 8), Link(q)]
    lost: Lost[w, k, m, q, node]
    more: Pairs[w, k, m, own, b, o, suc(i), rest]


def node_at(k: Layout, first: Maybe[Nat]) -> Ptr:
    match first:
        case Nothing():
            return Null()
        case Just(u):
            return At(k.node(u), 0)


def checked(m: Memory, q: Ptr, node: Ptr, known_: Ptr) -> Out[Ptr]:
    """The end of ``subset_node``: the index gives ``node``, the record says ``known_``."""
    return bind(
        Done(m, True) if is_null(node) else Done(m, not same_ptr(node, known_)),
        lambda m: lambda lost: Done(m, Null()) if lost else bind(
            load_ptr(m, node, 0), lambda m: lambda x: Done(m, Null()) if not same_ptr(x, q) else Done(m, node)
        ),
    )


def with_node(w: World, m: Memory, q: Ptr, node: Ptr, now: Ptr, end: Out[Ptr], e: Eq[w.node_of(q), now], rest: Eq[
    checked(m, q, now, node), end
]) -> Eq[checked(m, q, w.node_of(q), node), end]:
    return trans(cong(lambda x: checked(m, q, x, node), e), rest)


def negated(b: Bool, e: Eq[b, False]) -> Eq[not b, True]:
    match e:
        case Refl():
            return Refl()


def positive(b: Bool, e: Eq[b, True]) -> Eq[not b, False]:
    match e:
        case Refl():
            return Refl()


def then_lost(m: Memory, q: Ptr, now: Ptr, node: Ptr, some: Eq[is_null(now), False], other: Eq[same_ptr(now, node), False]) -> Eq[
    checked(m, q, now, node), Done(m, Null())
]:
    return step(otherwise(some, Refl()), branch(negated(same_ptr(now, node), other), Refl()))


def late_read(m: Memory, q: Ptr, node: Ptr, record: Ptr, known_: Ptr, e: Eq[load_ptr(m, record, 0), Done(m, known_)]) -> Eq[
    bind(
        Done(m, True) if is_null(node) else bind(load_ptr(m, record, 0), lambda m: lambda x: Done(m, not same_ptr(node, x))),
        lambda m: lambda lost: Done(m, Null()) if lost else bind(
            load_ptr(m, node, 0), lambda m: lambda x: Done(m, Null()) if not same_ptr(x, q) else Done(m, node)
        ),
    ),
    checked(m, q, node, known_),
]:
    match look(is_null(node)):
        case Inl(yes):
            return step(branch(yes, Refl()), sym(step(branch(yes, Refl()), Refl())))
        case Inr(no):
            return step(otherwise(no, step(e, Refl())), sym(step(otherwise(no, Refl()), Refl())))


def Unwritten(k: Layout, base: Memory, m: Memory) -> Type:
    """A word that ``base`` holds is still there unless it is a scratch word of a node."""
    return Pi[Nat, lambda b: Pi[Nat, lambda o: Pi[Cell, lambda c: Fn[
        Eq[k.is_node(b) and scratch_word(o), False], Eq[is_gone(c), False], Eq[base.heap(b)(o), c], Eq[m.heap(b)(o), c]
    ]]]]


def reads_record(
    w: World, k: Layout, base: Memory, m: Memory, now: Unwritten(k, base, m), names: Pi[Nat, lambda x: Eq[m.globals(x), k.words(x)]],
    b: Nat, o: Nat, i: Nat, q: Ptr, node: Ptr, end: Out[Ptr], apart: Eq[k.is_node(b), False],
    pairs: Eq[k.words(2), Link(At(b, o))], has_node: Eq[base.heap(b)(o + i * 16), Link(node)],
    has_object: Eq[base.heap(b)(o + i * 16 + 8), Link(q)], rest: Eq[checked(m, q, w.node_of(q), node), end],
) -> Eq[subset_node(w, m, nonneg(i)), end]:
    return step(
        reads_ptr(m, Global(2), 0, At(b, o), trans(names(2), pairs)),
        step(
            reads_ptr(m, At(b, o + i * 16), 8, q, now(b)(o + i * 16 + 8)(Link(q))(
                plain_apart(k.is_node(b), scratch_word(o + i * 16 + 8), apart)
            )(Refl())(has_object)),
            trans(
                late_read(
                    m, q, w.node_of(q), At(b, o + i * 16), node,
                    reads_ptr(m, At(b, o + i * 16), 0, node, now(b)(o + i * 16)(Link(node))(
                        plain_apart(k.is_node(b), scratch_word(o + i * 16), apart)
                    )(Refl())(has_node)),
                ),
                rest,
            ),
        ),
    )


def finds_record(
    w: World, k: Layout, base: Memory, m: Memory, own: Fn[Nat, Flags], index: Indexed[w, k], now: Unwritten(k, base, m),
    names: Pi[Nat, lambda x: Eq[m.globals(x), k.words(x)]], b: Nat, o: Nat, i: Nat, first: Maybe[Nat], rest: List[Maybe[Nat]],
    pairs: Eq[k.words(2), Link(At(b, o))], records: Pairs[w, k, base, own, b, o, i, Cons(first, rest)],
) -> Eq[subset_node(w, m, nonneg(i)), Done(m, node_at(k, first))]:
    match first, records, index:
        case (Just(u), Pair_(tracked, apart, has_node, has_object, owner, owned, more), Index(find, _, _, _, _)):
            return reads_record(
                w, k, base, m, now, names, b, o, i, At(u, 0), At(k.node(u), 0), Done(m, node_at(k, first)), apart, pairs, has_node,
                has_object,
                with_node(
                    w, m, At(u, 0), At(k.node(u), 0), At(k.node(u), 0), Done(m, node_at(k, first)), find(u)(tracked),
                    otherwise(
                        positive(k.node(u) == k.node(u), nat_eq_refl(k.node(u))),
                        step(
                            reads_ptr(m, At(k.node(u), 0), 0, At(u, 0), now(k.node(u))(0)(Link(At(u, 0)))(
                                and_right_false(k.is_node(k.node(u)), scratch_word(0), Refl())
                            )(Refl())(owner)),
                            otherwise(positive(u == u, nat_eq_refl(u)), Refl()),
                        ),
                    ),
                ),
            )
        case (Nothing(), Stale(q, node, apart, has_node, has_object, lost, more), _):
            match lost:
                case NotTracked(none):
                    return reads_record(
                        w, k, base, m, now, names, b, o, i, q, node, Done(m, Null()), apart, pairs, has_node, has_object,
                        with_node(w, m, q, node, Null(), Done(m, Null()), none, Refl()),
                    )
                case Moved(moved, found, some, other):
                    return reads_record(
                        w, k, base, m, now, names, b, o, i, q, node, Done(m, Null()), apart, pairs, has_node, has_object,
                        with_node(w, m, q, node, moved, Done(m, Null()), found, then_lost(m, q, moved, node, some, other)),
                    )


def finds_pair(
    s: Setting, base: Memory, g: Fn[Nat, Flags], m: Memory, own: Fn[Nat, Flags], known: Known[s], stands: Stands[s, base, g, m],
    b: Nat, o: Nat, i: Nat, first: Maybe[Nat], rest: List[Maybe[Nat]], pairs: Eq[s.k.words(2), Link(At(b, o))],
    records: Pairs[s.w, s.k, base, own, b, o, i, Cons(first, rest)],
) -> Eq[subset_node(s.w, m, nonneg(i)), Done(m, node_at(s.k, first))]:
    match known:
        case Knows(index, _, _, _):
            return finds_record(
                s.w, s.k, base, m, own, index,
                lambda b2: lambda o2: lambda c: lambda apart: lambda some: lambda word: word_now(
                    s, base, g, m, stands, b2, o2, c, apart, some, word
                ),
                lambda x: global_now(s, base, g, m, stands, x, s.k.words(x), Refl()), b, o, i, first, rest, pairs, records,
            )


def mark_record(fuel: Nat, w: World, m: Memory, node: Ptr) -> Out[Unit]:
    return bind(load_ptr(m, node, 0), lambda m: lambda x: mark_pinned(fuel, w, m, x)) if not is_null(node) else Done(m, Tt())


def marks_record(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], own: Fn[Nat, Flags], b: Nat, o: Nat, i: Nat,
    first: Maybe[Nat], rest: List[Maybe[Nat]], records: Pairs[s.w, s.k, base, own, b, o, i, Cons(first, rest)], known: Known[s],
    stands: Stands[s, base, f, m], enough: Eq[room(s.k, s.active, f, s.every) < fuel, True],
) -> Passed[s, base, f, lambda v: is_pinned(own, v, first), Unit, mark_record(fuel, s.w, m, node_at(s.k, first))]:
    match first, records:
        case (Just(u), Pair_(tracked, apart, has_node, has_object, owner, Own(outside, word), more)):
            return ends_as(
                s, base, f, lambda v: is_pinned(own, v, first), mark_record(fuel, s.w, m, node_at(s.k, first)),
                mark_pinned(fuel, s.w, m, At(u, 0)),
                step(
                    reads_ptr(m, At(s.k.node(u), 0), 0, At(u, 0), node_link(
                        s, base, f, m, stands, s.k.node(u), 0, At(u, 0), Refl(), owner
                    )),
                    Refl(),
                ),
                marks_pinned(fuel, s, base, m, f, own, u, outside, word, known, stands, enough),
            )
        case (Nothing(), Stale(_, _, _, _, _, _, _)):
            return nothing_done(s, base, f, m, Tt(), Done(m, Tt()), Refl(), stands)


def rest_pairs[
    w: World, k: Layout, m: Memory, own: Fn[Nat, Flags], b: Nat, o: Nat, i: Nat, first: Maybe[Nat], rest: List[Maybe[Nat]]
](records: Pairs[w, k, m, own, b, o, i, Cons(first, rest)]) -> Pairs[w, k, m, own, b, o, suc(i), rest]:
    match records:
        case Pair_(_, _, _, _, _, _, more):
            return more
        case Stale(_, _, _, _, _, _, more):
            return more


def marks_pairs(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], own: Fn[Nat, Flags], b: Nat, o: Nat, i: Nat, n: Nat,
    items: List[Maybe[Nat]], pairs: Eq[s.k.words(2), Link(At(b, o))], records: Pairs[s.w, s.k, base, own, b, o, i, items],
    size: Eq[n, i + many(items)], known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + many(items) < fuel, True],
) -> Passed[s, base, f, lambda v: some_pinned(own, v, items), Unit, mark_runtime_roots_loop1(
    fuel, s.w, m, nonneg(n), nonneg(i)
)]:
    match fuel, items:
        case (0, _):
            return absurd(none_left(room(s.k, s.active, f, s.every) + many(items), enough))
        case (_, Nil()):
            return nothing_done(
                s, base, f, m, Tt(), mark_runtime_roots_loop1(fuel, s.w, m, nonneg(n), nonneg(i)),
                otherwise(past_array(i, n, size), Refl()), stands,
            )
        case (_, Cons(first, rest)):
            return ends_as(
                s, base, f, lambda v: some_pinned(own, v, items), mark_runtime_roots_loop1(fuel, s.w, m, nonneg(n), nonneg(i)),
                bind(
                    mark_record(fuel, s.w, m, node_at(s.k, first)),
                    lambda m: lambda _: mark_runtime_roots_loop1(fuel - 1, s.w, m, nonneg(n), nonneg(suc(i))),
                ),
                branch(
                    inside_array(i, n, many(rest), size),
                    step(finds_pair(s, base, f, m, own, known, stands, b, o, i, first, rest, pairs, records), Refl()),
                ),
                and_then(
                    s, base, f, lambda v: is_pinned(own, v, first), lambda v: some_pinned(own, v, rest),
                    mark_record(fuel, s.w, m, node_at(s.k, first)),
                    lambda m: lambda _: mark_runtime_roots_loop1(fuel - 1, s.w, m, nonneg(n), nonneg(suc(i))),
                    marks_record(
                        fuel, s, base, m, f, own, b, o, i, first, rest, records, known, stands,
                        head_fuel(room(s.k, s.active, f, s.every), many(items), fuel, enough),
                    ),
                    lambda m2: lambda _: lambda g: lambda stands2: lambda less: marks_pairs(
                        fuel - 1, s, base, m2, g, own, b, o, suc(i), n, rest, pairs, rest_pairs(records),
                        next_size(i, n, many(rest), size), known, stands2,
                        tail_fuel(
                            room(s.k, s.active, g, s.every), room(s.k, s.active, f, s.every), many(rest), fuel - 1, less, enough
                        ),
                    ),
                ),
            )
