"""The loops of ``_collect`` that flag, hold and rearm the members of a batch."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collector_batch import at, inside_array, length, next_size, past_array
from pcc.proof.collector_disposal_source import collect_flag_loop1, collect_hold_loop1, collect_rearm_loop1
from pcc.proof.collector_ground import Apart, Ground, Keeps, Kept, Parted, node_is_node, recounted, restated, touched
from pcc.proof.collector_refinement import (
    and_false, branch, look, otherwise, reads_count, reads_flags, reads_ptr, step, stores_count, stores_state, true_is_false,
)
from pcc.proof.collector_select import unmarked
from pcc.proof.collector_verdict import at_other, at_same
from pcc.proof.memory import (
    At, Bits, Cell, Count, Done, Flags, Link, Memory, Null, Out, Ptr, State, World, bind, flags_or, is_null, load_i32, load_i64, load_ptr, put, retain, store,
)
from pcc.proof.prelude import Cons, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Refl, Tt, Unit, absurd, cong, subst, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, nonneg, suc


class Spread[s: Ground, array: Nat, start: Nat, i: Nat, items: List[Maybe[Nat]]](Data):
    """The array of nodes from index ``i`` on, in the memory at the start."""


@dataclass(frozen=True)
class SpreadEnd[s: Ground, array: Nat, start: Nat, i: Nat](Spread[s, array, start, i, Nil()]):
    pass


@dataclass(frozen=True)
class SpreadObject[s: Ground, array: Nat, start: Nat, i: Nat, u: Nat, rest: List[Maybe[Nat]]](
    Spread[s, array, start, i, Cons(Just(u), rest)]
):
    known: Eq[s.k.tracked(u), True]
    word: Eq[s.base.heap(array)(start + i * 8), Link(At(s.k.node(u), 0))]
    owner: Eq[s.base.heap(s.k.node(u))(0), Link(At(u, 0))]
    more: Spread[s, array, start, suc(i), rest]


@dataclass(frozen=True)
class SpreadBlank[s: Ground, array: Nat, start: Nat, i: Nat, rest: List[Maybe[Nat]]](
    Spread[s, array, start, i, Cons(Nothing(), rest)]
):
    word: Eq[s.base.heap(array)(start + i * 8), Link(Null())]
    more: Spread[s, array, start, suc(i), rest]


@dataclass(frozen=True)
class SpreadGone[s: Ground, array: Nat, start: Nat, i: Nat, rest: List[Maybe[Nat]]](
    Spread[s, array, start, i, Cons(Nothing(), rest)]
):
    """A node whose object is gone."""
    n: Nat
    word: Eq[s.base.heap(array)(start + i * 8), Link(At(n, 0))]
    empty: Eq[s.base.heap(n)(0), Link(Null())]
    free: Eq[touched(s, n, 0), False]
    more: Spread[s, array, start, suc(i), rest]


class Went[s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], out: Out[Unit]](Data):
    """``out`` is a normal end with these flags and counts."""


@dataclass(frozen=True)
class Goes[s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], out: Out[Unit]](Went[s, g, counts, out]):
    after: Memory
    ended: Eq[out, Done(after, Tt())]
    kept: Kept[s, g, counts, after]


def goes_first(
    s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], out: Out[Unit], rest: Out[Unit], runs: Eq[out, rest],
    more: Went[s, g, counts, rest],
) -> Went[s, g, counts, out]:
    match runs:
        case Refl():
            return more


def both_false(a: Bool, b: Bool, p: Eq[a, False], q: Eq[b, False]) -> Eq[a or b, False]:
    match p, q:
        case (Refl(), Refl()):
            return Refl()


def left_false(a: Bool, b: Bool, p: Eq[a, False]) -> Eq[a and b, False]:
    match p:
        case Refl():
            return Refl()


def no_spot(s: Ground, b: Nat, o: Nat, apart: Parted[s], node: Eq[s.k.is_node(b), True]) -> Eq[s.spot(b)(o), False]:
    match look(s.spot(b)(o)), apart:
        case (Inr(no), _):
            return no
        case (Inl(yes), Apart(_, _, _, clean, _)):
            return absurd(true_is_false(s.k.is_node(b), node, clean(b)(o)(yes)))


def node_free(s: Ground, b: Nat, apart: Parted[s], node: Eq[s.k.is_node(b), True]) -> Eq[touched(s, b, 0), False]:
    """The first word of a node names its object and stays."""
    match apart:
        case Apart(_, _, nodes, _, _):
            return both_false(
                s.k.is_node(b) and 0 == 16, (s.thing(b) and 0 == 0) or s.spot(b)(0), and_false(s.k.is_node(b)),
                both_false(
                    s.thing(b) and 0 == 0, s.spot(b)(0), left_false(s.thing(b), 0 == 0, nodes(b)(node)),
                    no_spot(s, b, 0, apart, node),
                ),
            )


def index_of(s: Ground, apart: Parted[s], u: Nat, t: Eq[s.k.tracked(u), True]) -> Eq[s.k.is_node(s.k.node(u)), True]:
    match apart:
        case Apart(index, _, _, _, _):
            return node_is_node(index, u, t)


def link_now(
    s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, b: Nat, o: Nat, q: Cell, kept: Kept[s, g, counts, m],
    free: Eq[touched(s, b, o), False], word: Eq[s.base.heap(b)(o), q],
) -> Eq[m.heap(b)(o), q]:
    match kept:
        case Keeps(_, _, same, _, _, _):
            return trans(same(b)(o)(free), word)


def state_now(
    s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, u: Nat, kept: Kept[s, g, counts, m], t: Eq[s.k.tracked(u), True],
) -> Eq[m.heap(s.k.node(u))(16), State(g(u))]:
    match kept:
        case Keeps(states, _, _, _, _, _):
            return states(u)(t)


def count_now(
    s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, u: Nat, kept: Kept[s, g, counts, m], t: Eq[s.thing(u), True],
) -> Eq[m.heap(u)(0), Count(nonneg(counts(u)))]:
    match kept:
        case Keeps(_, counted, _, _, _, _):
            return counted(u)(t)


# -- one state word changes for each member ----------------------------------

def over(change: Fn[Flags, Flags], g: Fn[Nat, Flags], items: List[Maybe[Nat]]) -> Fn[Nat, Flags]:
    match items:
        case Nil():
            return g
        case Cons(Nothing(), rest):
            return over(change, g, rest)
        case Cons(Just(u), rest):
            return over(change, at(u, change(g(u)), g), rest)


def armed(f: Flags) -> Flags:
    """The bit that lets weak references to the object be cleared."""
    return flags_or(f, Bits(False, False, False, False, True, False, False))


def rearmed(f: Flags) -> Flags:
    return armed(f) if unmarked(f) else f


def names_object(m: Memory, n: Nat, q: Ptr, owner: Eq[load_ptr(m, At(n, 0), 0), Done(m, q)]) -> Eq[
    bind(load_ptr(m, At(n, 0), 0), lambda m: lambda t: Done(m, not is_null(t))), Done(m, not is_null(q))
]:
    """The source's test that a node still has its object."""
    return step(owner, Refl())


def tests_gone(m: Memory, n: Nat, owner: Eq[load_ptr(m, At(n, 0), 0), Done(m, Null())]) -> Eq[
    bind(load_ptr(m, At(n, 0), 0), lambda m: lambda o: bind(
        bind(load_i32(m, At(n, 0), 16), lambda m: lambda t: Done(m, unmarked(t))) if not is_null(o) else Done(m, False),
        lambda m: lambda t: Done(m, t),
    )),
    Done(m, False),
]:
    return step(owner, Refl())


def arms(m: Memory, n: Nat, f: Flags, state: Eq[m.heap(n)(16), State(f)]) -> Eq[
    bind(load_i32(m, At(n, 0), 16), lambda m: lambda t: bind(
        store(m, At(n, 0), 16, State(armed(t))), lambda m: lambda _: Done(m, Tt())
    )),
    Done(put(m, At(n, 0), 16, State(armed(f))), Tt()),
]:
    return step(reads_flags(m, At(n, 0), 16, f, state), step(stores_state(m, At(n, 0), 16, f, armed(f), state), Refl()))


def flags_batch(
    s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, array: Nat, start: Nat, i: Nat, n: Nat, items: List[Maybe[Nat]],
    spare: Nat, apart: Parted[s], desk: Pi[Nat, lambda o: Eq[touched(s, array, o), False]], cells: Spread[s, array, start, i, items],
    kept: Kept[s, g, counts, m], size: Eq[n, i + length(items)],
) -> Went[
    s, over(lambda f: armed(f), g, items), counts,
    collect_flag_loop1(spare + suc(length(items)), s.w, m, nonneg(n), At(array, start), nonneg(i)),
]:
    """Every member's weak references may be cleared."""
    match items, cells:
        case (Nil(), SpreadEnd()):
            return Goes(m, otherwise(past_array(i, n, size), Refl()), kept)
        case (Cons(Nothing(), rest), SpreadBlank(word, more)):
            return goes_first(
                s, over(lambda f: armed(f), g, rest), counts,
                collect_flag_loop1(spare + suc(length(Cons(Nothing(), rest))), s.w, m, nonneg(n), At(array, start), nonneg(i)),
                collect_flag_loop1(spare + suc(length(rest)), s.w, m, nonneg(n), At(array, start), nonneg(suc(i))),
                branch(inside_array(i, n, length(rest), size), step(
                    reads_ptr(m, At(array, start + i * 8), 0, Null(), link_now(s, g, counts, m, array, start + i * 8, Link(Null()), kept, desk(start + i * 8), word)), Refl(),
                )),
                flags_batch(
                    s, g, counts, m, array, start, suc(i), n, rest, spare, apart, desk, more, kept, next_size(i, n, length(rest), size),
                ),
            )
        case (Cons(Nothing(), rest), SpreadGone(b, word, empty, free, more)):
            return goes_first(
                s, over(lambda f: armed(f), g, rest), counts,
                collect_flag_loop1(spare + suc(length(Cons(Nothing(), rest))), s.w, m, nonneg(n), At(array, start), nonneg(i)),
                collect_flag_loop1(spare + suc(length(rest)), s.w, m, nonneg(n), At(array, start), nonneg(suc(i))),
                branch(inside_array(i, n, length(rest), size), step(
                    reads_ptr(m, At(array, start + i * 8), 0, At(b, 0), link_now(s, g, counts, m, array, start + i * 8, Link(At(b, 0)), kept, desk(start + i * 8), word)),
                    step(names_object(
                        m, b, Null(), reads_ptr(m, At(b, 0), 0, Null(), link_now(s, g, counts, m, b, 0, Link(Null()), kept, free, empty)),
                    ), Refl()),
                )),
                flags_batch(
                    s, g, counts, m, array, start, suc(i), n, rest, spare, apart, desk, more, kept, next_size(i, n, length(rest), size),
                ),
            )
        case (Cons(Just(u), rest), SpreadObject(known, word, owner, more)):
            return goes_first(
                s, over(lambda f: armed(f), at(u, armed(g(u)), g), rest), counts,
                collect_flag_loop1(spare + suc(length(Cons(Just(u), rest))), s.w, m, nonneg(n), At(array, start), nonneg(i)),
                collect_flag_loop1(spare + suc(length(rest)), s.w, put(m, At(s.k.node(u), 0), 16, State(armed(g(u)))), nonneg(n), At(array, start), nonneg(suc(i))),
                branch(inside_array(i, n, length(rest), size), step(
                    reads_ptr(m, At(array, start + i * 8), 0, At(s.k.node(u), 0), link_now(s, g, counts, m, array, start + i * 8, Link(At(s.k.node(u), 0)), kept, desk(start + i * 8), word)),
                    step(names_object(m, s.k.node(u), At(u, 0), reads_ptr(m, At(s.k.node(u), 0), 0, At(u, 0), link_now(
                        s, g, counts, m, s.k.node(u), 0, Link(At(u, 0)), kept, node_free(s, s.k.node(u), apart, index_of(s, apart, u, known)), owner,
                    ))), step(
                        arms(m, s.k.node(u), g(u), state_now(s, g, counts, m, u, kept, known)), Refl(),
                    )),
                )),
                flags_batch(
                    s, at(u, armed(g(u)), g), counts, put(m, At(s.k.node(u), 0), 16, State(armed(g(u)))), array, start, suc(i), n, rest, spare, apart, desk, more,
                    restated(s, g, counts, m, u, armed(g(u)), apart, kept, known), next_size(i, n, length(rest), size),
                ),
            )


def tests_node(
    m: Memory, n: Nat, u: Nat, f: Flags, owner: Eq[load_ptr(m, At(n, 0), 0), Done(m, At(u, 0))], state: Eq[m.heap(n)(16), State(f)],
) -> Eq[
    bind(load_ptr(m, At(n, 0), 0), lambda m: lambda o: bind(
        bind(load_i32(m, At(n, 0), 16), lambda m: lambda t: Done(m, unmarked(t))) if not is_null(o) else Done(m, False),
        lambda m: lambda t: Done(m, t),
    )),
    Done(m, unmarked(f)),
]:
    return step(owner, step(step(reads_flags(m, At(n, 0), 16, f, state), Refl()), Refl()))


def has_already(u: Nat, v: Nat, f: Flags, g: Fn[Nat, Flags], e: Eq[g(u), f]) -> Eq[g(v), at(u, f, g)(v)]:
    match look(v == u):
        case Inl(same):
            return trans(trans(cong(lambda x: g(x), nat_eq_true(v, u, same)), e), sym(at_same(u, f, g, v, same)))
        case Inr(other):
            return sym(at_other(u, f, g, v, other))


def kept_at(
    s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, u: Nat, f: Flags, kept: Kept[s, g, counts, m], e: Eq[g(u), f],
) -> Kept[s, at(u, f, g), counts, m]:
    """Naming the flags that a node has already."""
    match kept:
        case Keeps(states, counted, same, names, next, empty):
            return Keeps(
                lambda v: lambda t: trans(states(v)(t), cong(lambda x: State(x), has_already(u, v, f, g, e))),
                counted, same, names, next, empty,
            )


def unchanged_kept(
    s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, u: Nat, kept: Kept[s, g, counts, m], no: Eq[unmarked(g(u)), False],
) -> Kept[s, at(u, rearmed(g(u)), g), counts, m]:
    return kept_at(s, g, counts, m, u, rearmed(g(u)), kept, sym(otherwise(no, Refl())))


def rearmed_kept(
    s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, u: Nat, apart: Parted[s], kept: Kept[s, g, counts, m],
    known: Eq[s.k.tracked(u), True], yes: Eq[unmarked(g(u)), True],
) -> Kept[s, at(u, rearmed(g(u)), g), counts, put(m, At(s.k.node(u), 0), 16, State(armed(g(u))))]:
    return subst(
        lambda f: Kept[s, at(u, f, g), counts, put(m, At(s.k.node(u), 0), 16, State(armed(g(u))))],
        sym(branch(yes, Refl())), restated(s, g, counts, m, u, armed(g(u)), apart, kept, known),
    )


def rearms_batch(
    s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, array: Nat, start: Nat, i: Nat, n: Nat, items: List[Maybe[Nat]],
    spare: Nat, apart: Parted[s], desk: Pi[Nat, lambda o: Eq[touched(s, array, o), False]], cells: Spread[s, array, start, i, items],
    kept: Kept[s, g, counts, m], size: Eq[n, i + length(items)],
) -> Went[
    s, over(lambda f: rearmed(f), g, items), counts,
    collect_rearm_loop1(spare + suc(length(items)), s.w, m, nonneg(n), At(array, start), nonneg(i)),
]:
    """Only the members that the second verdict left unmarked."""
    match items, cells:
        case (Nil(), SpreadEnd()):
            return Goes(m, otherwise(past_array(i, n, size), Refl()), kept)
        case (Cons(Nothing(), rest), SpreadBlank(word, more)):
            return goes_first(
                s, over(lambda f: rearmed(f), g, rest), counts,
                collect_rearm_loop1(spare + suc(length(Cons(Nothing(), rest))), s.w, m, nonneg(n), At(array, start), nonneg(i)),
                collect_rearm_loop1(spare + suc(length(rest)), s.w, m, nonneg(n), At(array, start), nonneg(suc(i))),
                branch(inside_array(i, n, length(rest), size), step(
                    reads_ptr(m, At(array, start + i * 8), 0, Null(), link_now(s, g, counts, m, array, start + i * 8, Link(Null()), kept, desk(start + i * 8), word)), Refl(),
                )),
                rearms_batch(
                    s, g, counts, m, array, start, suc(i), n, rest, spare, apart, desk, more, kept, next_size(i, n, length(rest), size),
                ),
            )
        case (Cons(Nothing(), rest), SpreadGone(b, word, empty, free, more)):
            return goes_first(
                s, over(lambda f: rearmed(f), g, rest), counts,
                collect_rearm_loop1(spare + suc(length(Cons(Nothing(), rest))), s.w, m, nonneg(n), At(array, start), nonneg(i)),
                collect_rearm_loop1(spare + suc(length(rest)), s.w, m, nonneg(n), At(array, start), nonneg(suc(i))),
                branch(inside_array(i, n, length(rest), size), step(
                    reads_ptr(m, At(array, start + i * 8), 0, At(b, 0), link_now(s, g, counts, m, array, start + i * 8, Link(At(b, 0)), kept, desk(start + i * 8), word)),
                    step(tests_gone(
                        m, b, reads_ptr(m, At(b, 0), 0, Null(), link_now(s, g, counts, m, b, 0, Link(Null()), kept, free, empty)),
                    ), Refl()),
                )),
                rearms_batch(
                    s, g, counts, m, array, start, suc(i), n, rest, spare, apart, desk, more, kept, next_size(i, n, length(rest), size),
                ),
            )
        case (Cons(Just(u), rest), SpreadObject(known, word, owner, more)):
            match look(unmarked(g(u))):
                case Inl(yes):
                    return goes_first(
                        s, over(lambda f: rearmed(f), at(u, rearmed(g(u)), g), rest), counts,
                        collect_rearm_loop1(spare + suc(length(Cons(Just(u), rest))), s.w, m, nonneg(n), At(array, start), nonneg(i)),
                        collect_rearm_loop1(spare + suc(length(rest)), s.w, put(m, At(s.k.node(u), 0), 16, State(armed(g(u)))), nonneg(n), At(array, start), nonneg(suc(i))),
                        branch(inside_array(i, n, length(rest), size), step(
                            reads_ptr(m, At(array, start + i * 8), 0, At(s.k.node(u), 0), link_now(s, g, counts, m, array, start + i * 8, Link(At(s.k.node(u), 0)), kept, desk(start + i * 8), word)),
                            step(tests_node(
                                m, s.k.node(u), u, g(u), reads_ptr(m, At(s.k.node(u), 0), 0, At(u, 0), link_now(
                                    s, g, counts, m, s.k.node(u), 0, Link(At(u, 0)), kept, node_free(s, s.k.node(u), apart, index_of(s, apart, u, known)), owner,
                                )),
                                state_now(s, g, counts, m, u, kept, known),
                            ), step(branch(yes, arms(m, s.k.node(u), g(u), state_now(s, g, counts, m, u, kept, known))), Refl())),
                        )),
                        rearms_batch(
                            s, at(u, rearmed(g(u)), g), counts, put(m, At(s.k.node(u), 0), 16, State(armed(g(u)))), array, start, suc(i), n, rest, spare, apart, desk, more,
                            rearmed_kept(s, g, counts, m, u, apart, kept, known, yes),
                            next_size(i, n, length(rest), size),
                        ),
                    )
                case Inr(no):
                    return goes_first(
                        s, over(lambda f: rearmed(f), at(u, rearmed(g(u)), g), rest), counts,
                        collect_rearm_loop1(spare + suc(length(Cons(Just(u), rest))), s.w, m, nonneg(n), At(array, start), nonneg(i)),
                        collect_rearm_loop1(spare + suc(length(rest)), s.w, m, nonneg(n), At(array, start), nonneg(suc(i))),
                        branch(inside_array(i, n, length(rest), size), step(
                            reads_ptr(m, At(array, start + i * 8), 0, At(s.k.node(u), 0), link_now(s, g, counts, m, array, start + i * 8, Link(At(s.k.node(u), 0)), kept, desk(start + i * 8), word)),
                            step(tests_node(
                                m, s.k.node(u), u, g(u), reads_ptr(m, At(s.k.node(u), 0), 0, At(u, 0), link_now(
                                    s, g, counts, m, s.k.node(u), 0, Link(At(u, 0)), kept, node_free(s, s.k.node(u), apart, index_of(s, apart, u, known)), owner,
                                )),
                                state_now(s, g, counts, m, u, kept, known),
                            ), step(otherwise(no, Refl()), Refl())),
                        )),
                        rearms_batch(
                            s, at(u, rearmed(g(u)), g), counts, m, array, start, suc(i), n, rest, spare, apart, desk, more,
                            unchanged_kept(s, g, counts, m, u, kept, no),
                            next_size(i, n, length(rest), size),
                        ),
                    )


# -- the members are held while finalizers run -------------------------------

def held(f: Flags) -> Flags:
    return flags_or(f, Bits(False, False, False, False, False, True, False))


def asks(w: World, code: Int, p: Ptr) -> Int:
    """Whether a finalizer has to run, given the answer so far."""
    return nonneg(1) if code == nonneg(0) and (w.pending(0)(p) or w.pending(1)(p)) else code


def asked(w: World, code: Int, items: List[Maybe[Nat]]) -> Int:
    match items:
        case Nil():
            return code
        case Cons(Nothing(), rest):
            return asked(w, code, rest)
        case Cons(Just(u), rest):
            return asked(w, asks(w, code, At(u, 0)), rest)


def raised(counts: Fn[Nat, Nat], items: List[Maybe[Nat]]) -> Fn[Nat, Nat]:
    match items:
        case Nil():
            return counts
        case Cons(Nothing(), rest):
            return raised(counts, rest)
        case Cons(Just(u), rest):
            return raised(at(u, suc(counts(u)), counts), rest)


class Answered[s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], code: Int, out: Out[Int]](Data):
    """``out`` is a normal end with these flags, these counts and this answer."""


@dataclass(frozen=True)
class Answers[s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], code: Int, out: Out[Int]](Answered[s, g, counts, code, out]):
    after: Memory
    ended: Eq[out, Done(after, code)]
    kept: Kept[s, g, counts, after]


def answers_first(
    s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], code: Int, out: Out[Int], rest: Out[Int], runs: Eq[out, rest],
    more: Answered[s, g, counts, code, rest],
) -> Answered[s, g, counts, code, out]:
    match runs:
        case Refl():
            return more


def ask_code(w: World, m: Memory, code: Int, p: Ptr) -> Out[Int]:
    """What the source does to its answer, given one object."""
    return bind(
        bind(
            Done(m, True) if not ((nonneg(1) if w.pending(0)(p) else nonneg(0)) == nonneg(0))
            else Done(m, not ((nonneg(1) if w.pending(1)(p) else nonneg(0)) == nonneg(0))),
            lambda m: lambda t: Done(m, t),
        ) if code == nonneg(0) else Done(m, False),
        lambda m: lambda t: bind(
            bind(Done(m, nonneg(1)), lambda m: lambda c: Done(m, c)) if t else Done(m, code), lambda m: lambda c: Done(m, c)
        ),
    )


def asks_code(m: Memory, code: Int, zero: Bool, one: Bool, two: Bool) -> Eq[
    bind(
        bind(
            Done(m, True) if not ((nonneg(1) if one else nonneg(0)) == nonneg(0))
            else Done(m, not ((nonneg(1) if two else nonneg(0)) == nonneg(0))),
            lambda m: lambda t: Done(m, t),
        ) if zero else Done(m, False),
        lambda m: lambda t: bind(
            bind(Done(m, nonneg(1)), lambda m: lambda c: Done(m, c)) if t else Done(m, code), lambda m: lambda c: Done(m, c)
        ),
    ),
    Done(m, nonneg(1) if zero and (one or two) else code),
]:
    match zero, one, two:
        case (False, _, _):
            return Refl()
        case (True, True, _):
            return Refl()
        case (True, False, True):
            return Refl()
        case (True, False, False):
            return Refl()


def hold(w: World, m: Memory, n: Nat, code: Int) -> Out[Int]:
    """The body of the loop for a node that has its object."""
    return bind(load_ptr(m, At(n, 0), 0), lambda m: lambda t: bind(Done(m, t), lambda m: lambda obj: bind(
        retain(m, obj), lambda m: lambda _: bind(load_i32(m, At(n, 0), 16), lambda m: lambda f: bind(
            store(m, At(n, 0), 16, State(held(f))), lambda m: lambda _: ask_code(w, m, code, obj)
        ))
    )))


def retains(m: Memory, u: Nat, c: Nat, e: Eq[m.heap(u)(0), Count(nonneg(c))]) -> Eq[
    retain(m, At(u, 0)), Done(put(m, At(u, 0), 0, Count(nonneg(suc(c)))), Tt())
]:
    return step(reads_count(m, At(u, 0), 0, nonneg(c), e), stores_count(m, At(u, 0), 0, nonneg(c), nonneg(suc(c)), e))


def holds(
    w: World, m: Memory, n: Nat, u: Nat, c: Nat, f: Flags, code: Int, owner: Eq[load_ptr(m, At(n, 0), 0), Done(m, At(u, 0))],
    counted: Eq[m.heap(u)(0), Count(nonneg(c))],
    state: Eq[put(m, At(u, 0), 0, Count(nonneg(suc(c)))).heap(n)(16), State(f)],
) -> Eq[
    hold(w, m, n, code),
    Done(
        put(put(m, At(u, 0), 0, Count(nonneg(suc(c)))), At(n, 0), 16, State(held(f))), asks(w, code, At(u, 0)),
    ),
]:
    return step(owner, step(retains(m, u, c, counted), step(
        reads_flags(put(m, At(u, 0), 0, Count(nonneg(suc(c)))), At(n, 0), 16, f, state), step(
            stores_state(put(m, At(u, 0), 0, Count(nonneg(suc(c)))), At(n, 0), 16, f, held(f), state),
            asks_code(
                put(put(m, At(u, 0), 0, Count(nonneg(suc(c)))), At(n, 0), 16, State(held(f))), code, code == nonneg(0),
                w.pending(0)(At(u, 0)), w.pending(1)(At(u, 0)),
            ),
        ),
    )))


def thing_of(s: Ground, apart: Parted[s], u: Nat, t: Eq[s.k.tracked(u), True]) -> Eq[s.thing(u), True]:
    match apart:
        case Apart(_, things, _, _, _):
            return things(u)(t)


def own_now(
    s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, u: Nat, apart: Parted[s], kept: Kept[s, g, counts, m],
    known: Eq[s.k.tracked(u), True], owner: Eq[s.base.heap(s.k.node(u))(0), Link(At(u, 0))],
) -> Eq[load_ptr(m, At(s.k.node(u), 0), 0), Done(m, At(u, 0))]:
    return reads_ptr(m, At(s.k.node(u), 0), 0, At(u, 0), link_now(
        s, g, counts, m, s.k.node(u), 0, Link(At(u, 0)), kept, node_free(s, s.k.node(u), apart, index_of(s, apart, u, known)), owner,
    ))


def holds_batch(
    s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, array: Nat, start: Nat, i: Nat, n: Nat, code: Int,
    items: List[Maybe[Nat]], spare: Nat, apart: Parted[s], desk: Pi[Nat, lambda o: Eq[touched(s, array, o), False]],
    cells: Spread[s, array, start, i, items], kept: Kept[s, g, counts, m], size: Eq[n, i + length(items)],
) -> Answered[
    s, over(lambda f: held(f), g, items), raised(counts, items), asked(s.w, code, items),
    collect_hold_loop1(spare + suc(length(items)), s.w, m, nonneg(n), At(array, start), code, nonneg(i)),
]:
    """Every member gets the hold bit and one more count."""
    match items, cells:
        case (Nil(), SpreadEnd()):
            return Answers(m, otherwise(past_array(i, n, size), Refl()), kept)
        case (Cons(Nothing(), rest), SpreadBlank(word, more)):
            return answers_first(
                s, over(lambda f: held(f), g, rest), raised(counts, rest), asked(s.w, code, rest),
                collect_hold_loop1(spare + suc(length(Cons(Nothing(), rest))), s.w, m, nonneg(n), At(array, start), code, nonneg(i)),
                collect_hold_loop1(spare + suc(length(rest)), s.w, m, nonneg(n), At(array, start), code, nonneg(suc(i))),
                branch(inside_array(i, n, length(rest), size), step(
                    reads_ptr(m, At(array, start + i * 8), 0, Null(), link_now(s, g, counts, m, array, start + i * 8, Link(Null()), kept, desk(start + i * 8), word)), Refl(),
                )),
                holds_batch(
                    s, g, counts, m, array, start, suc(i), n, code, rest, spare, apart, desk, more, kept,
                    next_size(i, n, length(rest), size),
                ),
            )
        case (Cons(Nothing(), rest), SpreadGone(b, word, empty, free, more)):
            return answers_first(
                s, over(lambda f: held(f), g, rest), raised(counts, rest), asked(s.w, code, rest),
                collect_hold_loop1(spare + suc(length(Cons(Nothing(), rest))), s.w, m, nonneg(n), At(array, start), code, nonneg(i)),
                collect_hold_loop1(spare + suc(length(rest)), s.w, m, nonneg(n), At(array, start), code, nonneg(suc(i))),
                branch(inside_array(i, n, length(rest), size), step(
                    reads_ptr(m, At(array, start + i * 8), 0, At(b, 0), link_now(s, g, counts, m, array, start + i * 8, Link(At(b, 0)), kept, desk(start + i * 8), word)),
                    step(names_object(m, b, Null(), reads_ptr(m, At(b, 0), 0, Null(), link_now(s, g, counts, m, b, 0, Link(Null()), kept, free, empty))), Refl()),
                )),
                holds_batch(
                    s, g, counts, m, array, start, suc(i), n, code, rest, spare, apart, desk, more, kept,
                    next_size(i, n, length(rest), size),
                ),
            )
        case (Cons(Just(u), rest), SpreadObject(known, word, owner, more)):
            return answers_first(
                s, over(lambda f: held(f), at(u, held(g(u)), g), rest), raised(at(u, suc(counts(u)), counts), rest),
                asked(s.w, asks(s.w, code, At(u, 0)), rest),
                collect_hold_loop1(spare + suc(length(Cons(Just(u), rest))), s.w, m, nonneg(n), At(array, start), code, nonneg(i)),
                collect_hold_loop1(spare + suc(length(rest)), s.w, put(put(m, At(u, 0), 0, Count(nonneg(suc(counts(u))))), At(s.k.node(u), 0), 16, State(held(g(u)))), nonneg(n), At(array, start), asks(s.w, code, At(u, 0)), nonneg(suc(i))),
                branch(inside_array(i, n, length(rest), size), step(
                    reads_ptr(m, At(array, start + i * 8), 0, At(s.k.node(u), 0), link_now(s, g, counts, m, array, start + i * 8, Link(At(s.k.node(u), 0)), kept, desk(start + i * 8), word)),
                    step(names_object(m, s.k.node(u), At(u, 0), own_now(s, g, counts, m, u, apart, kept, known, owner)), step(
                        holds(
                            s.w, m, s.k.node(u), u, counts(u), g(u), code, own_now(s, g, counts, m, u, apart, kept, known, owner),
                            count_now(s, g, counts, m, u, kept, thing_of(s, apart, u, known)),
                            state_now(
                                s, g, at(u, suc(counts(u)), counts), put(m, At(u, 0), 0, Count(nonneg(suc(counts(u))))), u,
                                recounted(s, g, counts, m, u, suc(counts(u)), apart, kept, thing_of(s, apart, u, known)), known,
                            ),
                        ),
                        Refl(),
                    )),
                )),
                holds_batch(
                    s, at(u, held(g(u)), g), at(u, suc(counts(u)), counts),
                    put(put(m, At(u, 0), 0, Count(nonneg(suc(counts(u))))), At(s.k.node(u), 0), 16, State(held(g(u)))),
                    array, start, suc(i), n, asks(s.w, code, At(u, 0)), rest, spare, apart, desk, more,
                    restated(
                        s, g, at(u, suc(counts(u)), counts), put(m, At(u, 0), 0, Count(nonneg(suc(counts(u))))), u, held(g(u)), apart,
                        recounted(s, g, counts, m, u, suc(counts(u)), apart, kept, thing_of(s, apart, u, known)), known,
                    ),
                    next_size(i, n, length(rest), size),
                ),
            )
