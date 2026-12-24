"""How the memory of compiled code shows the heap that the model talks about.

``Shown`` says it for one moment between two operations of the generated code:

* the first word of an object is its count, or a link while it waits for its end;
* an object has a descriptor, which is static, and its slots name the objects that
  the edges of the model come from;
* the pools hold dead objects. Each has one owner, its pool, and names nothing.

``open`` marks the objects whose slots may not be read: those in the pools and
those that a program has taken but not filled yet. No slot names one of them.
``home`` is the pool of a kept object, so no object is in two.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, both, nat_eq_refl, nat_eq_true
from pcc.proof.collection import Edge, First, Later, Member, Ref, clash, look
from pcc.proof.collector_counted_heap import Bare, Kid, Kids, Line, NoMore, all_dropped, drop, drop_edges, dropped, kids_of, turned
from pcc.proof.collector_counted_memory import Address, Number, Word
from pcc.proof.collector_counted_slot_loop import Counts, Holding, Marked, NoSlots, Row, eight_more
from pcc.proof.collector_counted_words import takes_word, word_cell
from pcc.proof.heap_safety import Heap, Sound, and_false_left, and_false_right, only, remove, surviving
from pcc.proof.memory import At, Cell, Count, Link, Memory, State, Zero
from pcc.proof.prelude import Cons, Empty, Eq, Inl, Inr, List, Nil, Refl, absurd, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible, linear, nonneg, suc


# -- the references of one object --------------------------------------------

def named(edges: List[Edge], b: Nat) -> List[Nat]:
    """What ``b`` names, in the order of the edges."""
    match edges:
        case Nil():
            return Nil()
        case Cons(Ref(s, t), rest):
            return Cons(t, named(rest, b)) if s == b else named(rest, b)


def cut(items: List[Nat], c: Nat) -> List[Nat]:
    match items:
        case Nil():
            return Nil()
        case Cons(x, rest):
            return rest if x == c else Cons(x, cut(rest, c))


def named_more(hit: Bool, t: Nat, x: Nat, rest: List[Nat], m: Member[x, rest]) -> Member[x, Cons(t, rest) if hit else rest]:
    match hit:
        case True:
            return Later(m)
        case False:
            return m


def named_first(t: Nat, rest: List[Nat], hit: Bool, yes: Eq[hit, True]) -> Member[t, Cons(t, rest) if hit else rest]:
    match yes:
        case Refl():
            return First()


def is_named(edges: List[Edge], b: Nat, x: Nat, m: Member[Ref(b, x), edges]) -> Member[x, named(edges, b)]:
    match edges, m:
        case (Cons(_, rest), First()):
            return named_first(x, named(rest, b), b == b, nat_eq_refl(b))
        case (Cons(Ref(s, t), rest), Later(below)):
            return named_more(s == b, t, x, named(rest, b), is_named(rest, b, x, below))


def from_named(hit: Bool, t: Nat, x: Nat, rest: List[Nat], m: Member[x, Cons(t, rest) if hit else rest], goal: Type, here: Fn[
    Eq[hit, True], Eq[t, x], goal
], there: Fn[Member[x, rest], goal]) -> goal:
    match hit, m:
        case (True, First()):
            return here(Refl())(Refl())
        case (True, Later(below)):
            return there(below)
        case (False, _):
            return there(m)


def first_edge(s: Nat, t: Nat, b: Nat, x: Nat, rest: List[Edge], source: Eq[s == b, True], target: Eq[t, x]) -> Member[Ref(b, x), Cons(Ref(s, t), rest)]:
    match nat_eq_true(s, b, source), target:
        case (Refl(), Refl()):
            return First()


def has_edge(edges: List[Edge], b: Nat, x: Nat, m: Member[x, named(edges, b)]) -> Member[Ref(b, x), edges]:
    match edges:
        case Nil():
            return impossible(m)
        case Cons(Ref(s, t), rest):
            return from_named(
                s == b, t, x, named(rest, b), m, Member[Ref(b, x), edges], lambda yes: lambda same: first_edge(s, t, b, x, rest, yes, same),
                lambda below: Later(has_edge(rest, b, x, below)),
            )


def not_source(s: Nat, v: Nat, b: Nat, is_v: Eq[s == v, True], apart: Eq[v == b, False]) -> Eq[s == b, False]:
    match nat_eq_true(s, v, is_v):
        case Refl():
            return apart


def named_apart(edges: List[Edge], v: Nat, c: Nat, b: Nat, apart: Eq[v == b, False]) -> Eq[named(remove(edges, v, c), b), named(edges, b)]:
    """A slot of one object is no slot of another."""
    match edges:
        case Nil():
            return Refl()
        case Cons(Ref(s, t), rest):
            match look(s == v and t == c):
                case Inl(yes):
                    return trans(
                        cong(lambda hit: named(rest if hit else Cons(Ref(s, t), remove(rest, v, c)), b), yes),
                        sym(cong(lambda hit: Cons(t, named(rest, b)) if hit else named(rest, b), not_source(s, v, b, band_left(s == v, t == c, yes), apart))),
                    )
                case Inr(no):
                    return trans(
                        cong(lambda hit: named(rest if hit else Cons(Ref(s, t), remove(rest, v, c)), b), no),
                        cong(lambda items: Cons(t, items) if s == b else items, named_apart(rest, v, c, b, apart)),
                    )


def named_cut(edges: List[Edge], b: Nat, c: Nat) -> Eq[named(remove(edges, b, c), b), cut(named(edges, b), c)]:
    match edges:
        case Nil():
            return Refl()
        case Cons(Ref(s, t), rest):
            match look(s == b), look(t == c):
                case (Inl(ours), Inl(here)):
                    return trans(
                        cong(lambda hit: named(rest if hit else Cons(Ref(s, t), remove(rest, b, c)), b), both(ours, here)), sym(trans(
                            cong(lambda hit: cut(Cons(t, named(rest, b)) if hit else named(rest, b), c), ours),
                            cong(lambda hit: named(rest, b) if hit else Cons(t, cut(named(rest, b), c)), here),
                        ))
                    )
                case (Inl(ours), Inr(no)):
                    return trans(
                        cong(lambda hit: named(rest if hit else Cons(Ref(s, t), remove(rest, b, c)), b), and_false_right(s == b, t == c, no)), trans(
                            cong(lambda hit: Cons(t, named(remove(rest, b, c), b)) if hit else named(remove(rest, b, c), b), ours), trans(
                                cong(lambda items: Cons(t, items), named_cut(rest, b, c)), sym(trans(
                                    cong(lambda hit: cut(Cons(t, named(rest, b)) if hit else named(rest, b), c), ours),
                                    cong(lambda hit: named(rest, b) if hit else Cons(t, cut(named(rest, b), c)), no),
                                ))
                            )
                        )
                    )
                case (Inr(other), _):
                    return trans(
                        cong(lambda hit: named(rest if hit else Cons(Ref(s, t), remove(rest, b, c)), b), and_false_left(s == b, t == c, other)), trans(
                            cong(lambda hit: Cons(t, named(remove(rest, b, c), b)) if hit else named(remove(rest, b, c), b), other), trans(
                                named_cut(rest, b, c), sym(cong(lambda hit: cut(Cons(t, named(rest, b)) if hit else named(rest, b), c), other))
                            )
                        )
                    )


def named_left(edges: List[Edge], v: Nat, b: Nat, apart: Eq[v == b, False]) -> Eq[named(surviving(only(v), edges), b), named(edges, b)]:
    """What another object names stays when ``v`` goes."""
    match edges:
        case Nil():
            return Refl()
        case Cons(Ref(s, t), rest):
            match look(v == s):
                case Inl(yes):
                    match nat_eq_true(v, s, yes):
                        case Refl():
                            return trans(
                                cong(lambda hit: named(surviving(only(v), rest) if hit else Cons(Ref(s, t), surviving(only(v), rest)), b), yes),
                                trans(named_left(rest, v, b, apart), sym(cong(lambda hit: Cons(t, named(rest, b)) if hit else named(rest, b), apart))),
                            )
                case Inr(no):
                    return trans(
                        cong(lambda hit: named(surviving(only(v), rest) if hit else Cons(Ref(s, t), surviving(only(v), rest)), b), no),
                        cong(lambda items: Cons(t, items) if s == b else items, named_left(rest, v, b, apart)),
                    )


def member_of(x: Nat, a: List[Nat], b: List[Nat], same: Eq[a, b], m: Member[x, a]) -> Member[x, b]:
    match same:
        case Refl():
            return m


def kids_named(a: List[Edge], e: List[Edge], b: Nat, items: List[Nat], same: Eq[named(a, b), named(e, b)], kids: Kids[a, b, items]) -> Kids[e, b, items]:
    """What an object names is all that its slots depend on."""
    match items, kids:
        case (Nil(), NoMore(none)):
            return NoMore(lambda t: lambda m: none(t)(has_edge(a, b, t, member_of(t, named(e, b), named(a, b), sym(same), is_named(e, b, t, m)))))
        case (Cons(c, rest), Kid(edge, more)):
            return Kid(
                has_edge(e, b, c, member_of(c, named(a, b), named(e, b), same, is_named(a, b, c, edge))),
                kids_named(remove(a, b, c), remove(e, b, c), b, rest, trans(named_cut(a, b, c), trans(
                    cong(lambda items: cut(items, c), same), sym(named_cut(e, b, c))
                )), more),
            )


def drop_named(last: Bool, a: Heap, v: Nat, c: Nat, b: Nat, apart: Eq[v == b, False]) -> Eq[named(drop(last, a, v, c).edges, b), named(a.edges, b)]:
    return trans(cong(lambda edges: named(edges, b), sym(drop_edges(last, a, v, c))), named_apart(a.edges, v, c, b, apart))


def all_dropped_named(a: Heap, v: Nat, items: List[Nat], b: Nat, apart: Eq[v == b, False]) -> Eq[
    named(all_dropped(a, v, items).edges, b), named(a.edges, b)
]:
    match items:
        case Nil():
            return Refl()
        case Cons(c, rest):
            return trans(all_dropped_named(dropped(a, v, c), v, rest, b, apart), drop_named(a.counts(c) == 1, a, v, c, b, apart))


# -- an object ---------------------------------------------------------------

def SameBlock(m: Memory, k: Memory, b: Nat) -> Type:
    """Nothing in the block differs but the count."""
    return Pi[Nat, lambda o: Fn[Eq[o == 0, False], Eq[k.heap(b)(o), m.heap(b)(o)]]]


def Room(m: Memory, b: Nat, words: Nat) -> Type:
    """The fixed words of an object hold words."""
    return Pi[Nat, lambda j: Fn[Eq[j < words, True], Eq[takes_word(m.heap(b)(32 + j * 8)), True]]]


def flagged(c: Cell) -> Bool:
    match c:
        case State(_):
            return True
        case Zero():
            return True
        case _:
            return False


def slot_count(each: Bool, fixed: Nat, elements: Nat) -> Nat:
    return fixed + elements if each else fixed


def once(each: Bool) -> Nat:
    return 1 if each else 0


class Formed[m: Memory, live: Fn[Nat, Bool], edges: List[Edge], pools: Nat, b: Nat](Data):
    """Block ``b`` is an object whose slots name what the edges say."""


@dataclass(frozen=True)
class Form[m: Memory, live: Fn[Nat, Bool], edges: List[Edge], pools: Nat, b: Nat](Formed[m, live, edges, pools, b]):
    """``d`` is the block of the descriptor. The object has ``words`` fixed words and then elements of ``stride`` bytes.

    The word of its size is a number if there are slots in its elements. An object that was in a pool has the link in it still.
    """
    d: Nat
    words: Nat
    stride: Nat
    start: Nat
    fixed: Nat
    each: Bool
    elements: Nat
    items: List[Nat]
    typed: Eq[m.heap(b)(16), Link(At(d, 0))]
    static: Eq[live(d), False]
    apart: Eq[d == pools, False]
    prefix: Eq[m.heap(d)(8), Count(nonneg(32 + words * 8))]
    width: Eq[m.heap(d)(16), Count(nonneg(stride))]
    first: Eq[m.heap(d)(24), Count(nonneg(start))]
    many: Eq[m.heap(d)(32), Count(nonneg(fixed))]
    element: Eq[m.heap(d)(40), Count(nonneg(once(each)))]
    size: Fn[Eq[each, True], Eq[m.heap(b)(24), Count(nonneg(elements))]]
    sized: Eq[takes_word(m.heap(b)(24)), True]
    flags: Eq[flagged(m.heap(b)(12)), True]
    room: Room(m, b, words)
    high: Eq[32 <= start, True]
    row: Row[m, b, start, slot_count(each, fixed, elements), items]
    kids: Kids[edges, b, items]


def not_count(o: Nat, high: Eq[32 <= o, True]) -> Eq[o == 0, False]:
    match o:
        case 0:
            return impossible(high)
        case _:
            return Refl()


def row_moves(m: Memory, k: Memory, b: Nat, at: Nat, n: Nat, items: List[Nat], same: SameBlock(m, k, b), high: Eq[32 <= at, True], row: Row[
    m, b, at, n, items
]) -> Row[k, b, at, n, items]:
    match n, items, row:
        case (0, Nil(), NoSlots()):
            return NoSlots()
        case (_, _, Marked(number, word, mark, more)):
            return Marked(number, trans(same(at)(not_count(at, high)), word), mark, row_moves(
                m, k, b, at + 8, n - 1, items, same, eight_more(at, high), more
            ))
        case (_, Cons(c, rest), Holding(word, more)):
            return Holding(trans(same(at)(not_count(at, high)), word), row_moves(m, k, b, at + 8, n - 1, rest, same, eight_more(at, high), more))


def far_word(j: Nat) -> Eq[32 <= 32 + j * 8, True]:
    return linear()


def room_moves(m: Memory, k: Memory, b: Nat, words: Nat, same: SameBlock(m, k, b), room: Room(m, b, words)) -> Room(k, b, words):
    return lambda j: lambda inside: trans(cong(lambda c: takes_word(c), same(32 + j * 8)(not_count(32 + j * 8, far_word(j)))), room(j)(inside))


def form_moves(
    m: Memory, k: Memory, live: Fn[Nat, Bool], then: Fn[Nat, Bool], edges: List[Edge], after: List[Edge], pools: Nat, b: Nat,
    same: SameBlock(m, k, b), tables: Pi[Nat, lambda d: Fn[Eq[live(d), False], Eq[d == pools, False], SameBlock(m, k, d)]],
    dead: Pi[Nat, lambda d: Fn[Eq[live(d), False], Eq[then(d), False]]], names: Eq[named(edges, b), named(after, b)],
    form: Formed[m, live, edges, pools, b],
) -> Formed[k, then, after, pools, b]:
    """An object stays what it is when its block, its descriptor and what it names do."""
    match form:
        case Form(
            d, words, stride, start, fixed, each, elements, items, typed, static, apart, prefix, width, first, many, element, size, sized, flags, room, high,
            row, kids,
        ):
            return Form(
                d, words, stride, start, fixed, each, elements, items, trans(same(16)(Refl()), typed), dead(d)(static), apart,
                trans(tables(d)(static)(apart)(8)(Refl()), prefix), trans(tables(d)(static)(apart)(16)(Refl()), width),
                trans(tables(d)(static)(apart)(24)(Refl()), first), trans(tables(d)(static)(apart)(32)(Refl()), many),
                trans(tables(d)(static)(apart)(40)(Refl()), element), lambda has: trans(same(24)(Refl()), size(has)),
                trans(cong(lambda c: takes_word(c), same(24)(Refl())), sized),
                trans(cong(lambda c: flagged(c), same(12)(Refl())), flags), room_moves(m, k, b, words, same, room), high,
                row_moves(m, k, b, start, slot_count(each, fixed, elements), items, same, high, row), kids_named(edges, after, b, items, names, kids),
            )


# -- the pools ---------------------------------------------------------------

class Shelf[m: Memory, live: Fn[Nat, Bool], open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, k: Nat, head: Word, items: List[Nat]](Data):
    """The dead objects with ``k`` fixed words that the code keeps, linked by the words of their sizes."""


@dataclass(frozen=True)
class NoneKept[m: Memory, live: Fn[Nat, Bool], open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, k: Nat](
    Shelf[m, live, open, home, empty, k, Number(nonneg(0)), Nil()]
):
    pass


@dataclass(frozen=True)
class Keeps[m: Memory, live: Fn[Nat, Bool], open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, k: Nat, p: Nat, rest: List[Nat]](
    Shelf[m, live, open, home, empty, k, Address(At(p, 0)), Cons(p, rest)]
):
    alive: Eq[live(p), True]
    aside: Eq[open(p), True]
    place: Eq[home(p), k]
    typed: Eq[m.heap(p)(16), Link(At(empty, 0))]
    flags: Eq[flagged(m.heap(p)(12)), True]
    room: Room(m, p, k)
    next: Word
    word: Eq[m.heap(p)(24), word_cell(next)]
    more: Shelf[m, live, open, home, empty, k, next, rest]


class Stays[
    m: Memory, k: Memory, live: Fn[Nat, Bool], then: Fn[Nat, Bool], open: Fn[Nat, Bool], opened: Fn[Nat, Bool], home: Fn[Nat, Nat],
    moved: Fn[Nat, Nat], p: Nat,
](Data):
    """A kept object is where it was."""


@dataclass(frozen=True)
class StaysHere[
    m: Memory, k: Memory, live: Fn[Nat, Bool], then: Fn[Nat, Bool], open: Fn[Nat, Bool], opened: Fn[Nat, Bool], home: Fn[Nat, Nat],
    moved: Fn[Nat, Nat], p: Nat,
](Stays[m, k, live, then, open, opened, home, moved, p]):
    block: SameBlock(m, k, p)
    alive: Eq[then(p), live(p)]
    aside: Eq[opened(p), open(p)]
    place: Eq[moved(p), home(p)]


def shelf_moves(
    m: Memory, k: Memory, live: Fn[Nat, Bool], then: Fn[Nat, Bool], open: Fn[Nat, Bool], opened: Fn[Nat, Bool], home: Fn[Nat, Nat],
    moved: Fn[Nat, Nat], empty: Nat, i: Nat, head: Word, items: List[Nat],
    stays: Pi[Nat, lambda p: Fn[
        Member[p, items], Eq[live(p), True], Eq[open(p), True], Eq[home(p), i], Stays[m, k, live, then, open, opened, home, moved, p],
    ]],
    shelf: Shelf[m, live, open, home, empty, i, head, items],
) -> Shelf[k, then, opened, moved, empty, i, head, items]:
    match items, shelf:
        case (Nil(), NoneKept()):
            return NoneKept()
        case (Cons(p, rest), Keeps(alive, aside, place, typed, flags, room, next, word, more)):
            match stays(p)(First())(alive)(aside)(place):
                case StaysHere(block, still, away, there):
                    return Keeps(
                        trans(still, alive), trans(away, aside), trans(there, place), trans(block(16)(Refl()), typed),
                        trans(cong(lambda c: flagged(c), block(12)(Refl())), flags), room_moves(m, k, p, i, block, room), next,
                        trans(block(24)(Refl()), word),
                        shelf_moves(
                            m, k, live, then, open, opened, home, moved, empty, i, next, rest, lambda q: lambda t: stays(q)(Later(t)), more
                        ),
                    )


def Closed(edges: List[Edge], items: List[Nat]) -> Type:
    """The objects of a pool name nothing."""
    return Pi[Nat, lambda p: Fn[Member[p, items], Eq[named(edges, p), Nil()]]]


class Pool[a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, k: Nat](Data):
    pass


@dataclass(frozen=True)
class OnePool[a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, k: Nat](Pool[a, m, open, home, empty, pools, k]):
    """The two words of a pool: its first object, and for how many more it has space."""
    head: Word
    space: Nat
    items: List[Nat]
    top: Eq[m.heap(pools)(k * 16), word_cell(head)]
    left: Eq[m.heap(pools)(k * 16 + 8), Count(nonneg(space))]
    shelf: Shelf[m, a.live, open, home, empty, k, head, items]
    line: Line[a, items]
    closed: Closed(a.edges, items)


# -- one moment of the program -----------------------------------------------

class Showing[a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, hidden: List[Nat]](Data):
    """Memory ``m`` shows heap ``a``. The counts of the ``hidden`` objects are in use for a list."""


@dataclass(frozen=True)
class Shown[a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, hidden: List[Nat]](
    Showing[a, m, open, home, empty, pools, hidden]
):
    good: Sound[a]
    bare: Bare(a)
    counts: Counts(a, m, hidden)
    forms: Pi[Nat, lambda b: Fn[Eq[a.live(b), True], Eq[open(b), False], Formed[m, a.live, a.edges, pools, b]]]
    settled: Pi[Nat, lambda s: Pi[Nat, lambda t: Fn[Member[Ref(s, t), a.edges], Eq[open(t), False]]]]
    no_object: Eq[a.live(empty), False]
    no_pool: Eq[a.live(pools), False]
    pooled: Pi[Nat, lambda k: Fn[Eq[k <= 16, True], Pool[a, m, open, home, empty, pools, k]]]
