"""Why the size-change check on recursive calls rules out endless recursion.

A call relates each parameter of the caller to each argument: 2 if the argument
is smaller, 1 if it is equal and 0 if nothing is known. ``terminates`` accepts
a list of calls together with every path made of them, if each path from a
function to itself makes some argument smaller when it is repeated. ``no_endless_run``
then says that every state of the program is accessible: no run of calls from
it goes on for ever.

The proof files the states of a run in a tree. Below a state there is one place
for each path, and a later state goes to the place of a path that leads to it.
Along a branch the places of one path hold states that this path relates, which
is well founded, so a branch cannot grow for ever, and neither can the tree.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import (
    And, Both, Cons, Dec, Empty, Eq, Exists, Inl, Inr, Just, List, Maybe, Nil, No, Nothing, Or, Pair, Refl, Tt, Unit, Yes, absurd, cong, sym, trans,
)
from pcc.proof.runtime import Data, Fn, Nat, Pi, Type, impossible, suc


class Acc[A: Type, Less: Fn[A, A, Type], x: A](Data):
    """No descent from ``x`` goes on for ever."""


@dataclass(frozen=True)
class Below[A: Type, Less: Fn[A, A, Type], x: A](Acc[A, Less, x]):
    each: Pi[A, lambda y: Fn[Less(y)(x), Acc[A, Less, y]]]


def below[A: Type, Less: Fn[A, A, Type], x: A](a: Acc[A, Less, x], y: A, less: Less(y)(x)) -> Acc[A, Less, y]:
    match a:
        case Below(each):
            return each(y)(less)


# -- the tables of a call ----------------------------------------------------


def join(r: Nat, s: Nat) -> Nat:
    """What two calls in a row say when the first says ``r`` and the second ``s``."""
    match r, s:
        case (0, _):
            return 0
        case (_, 0):
            return 0
        case (1, _):
            return s
        case (_, _):
            return r


def best(r: Nat, s: Nat) -> Nat:
    match r, s:
        case (0, _):
            return s
        case (_, 0):
            return r
        case (1, _):
            return s
        case (_, _):
            return r


def at(row: List[Nat], i: Nat) -> Nat:
    match row, i:
        case (Nil(), _):
            return 0
        case (Cons(r, _), 0):
            return r
        case (Cons(_, rest), _):
            return at(rest, i - 1)


def row_at(rows: List[List[Nat]], i: Nat) -> List[Nat]:
    match rows, i:
        case (Nil(), _):
            return Nil()
        case (Cons(r, _), 0):
            return r
        case (Cons(_, rest), _):
            return row_at(rest, i - 1)


def after_step(r: Nat, row: List[Nat]) -> List[Nat]:
    match row:
        case Nil():
            return Nil()
        case Cons(s, rest):
            return Cons(join(r, s), after_step(r, rest))


def best_row(a: List[Nat], b: List[Nat]) -> List[Nat]:
    match a, b:
        case (Nil(), _):
            return b
        case (_, Nil()):
            return a
        case (Cons(r, more), Cons(s, rest)):
            return Cons(best(r, s), best_row(more, rest))


def through(row: List[Nat], rows: List[List[Nat]]) -> List[Nat]:
    match row, rows:
        case (Cons(r, more), Cons(next_, rest)):
            return best_row(after_step(r, next_), through(more, rest))
        case (_, _):
            return Nil()


def compose(first_: List[List[Nat]], second: List[List[Nat]]) -> List[List[Nat]]:
    match first_:
        case Nil():
            return Nil()
        case Cons(row, rest):
            return Cons(through(row, second), compose(rest, second))


# -- what a table says about values ------------------------------------------


type Order[V: Type] = Fn[V, V, Type]
type Trans[V: Type, Less: Fn[V, V, Type]] = Pi[V, lambda u: Pi[V, lambda v: Pi[V, lambda w: Fn[Less(u)(v), Less(v)(w), Less(u)(w)]]]]


def Arc[V: Type](Less: Fn[V, V, Type], r: Nat, new: V, old: V) -> Type:
    match r:
        case 0:
            return Unit
        case 1:
            return Eq[new, old]
        case _:
            return Less(new)(old)


def equal_left[V: Type](Less: Fn[V, V, Type], r: Nat, u: V, v: V, w: V, e: Eq[u, v], a: Arc(Less, r, v, w)) -> Arc(Less, r, u, w):
    match e:
        case Refl():
            return a


def less_equal[V: Type](Less: Fn[V, V, Type], u: V, v: V, w: V, a: Less(u)(v), e: Eq[v, w]) -> Less(u)(w):
    match e:
        case Refl():
            return a


def arc_join[V: Type](Less: Fn[V, V, Type], then: Trans[V, Less], r: Nat, s: Nat, old: V, mid: V, new: V, a: Arc(Less, r, mid, old), b: Arc(
    Less, s, new, mid
)) -> Arc(Less, join(r, s), new, old):
    match r, s:
        case (0, _):
            return Tt()
        case (_, 0):
            return Tt()
        case (1, 1):
            return equal_left(Less, 1, new, mid, old, b, a)
        case (1, _):
            return less_equal(Less, new, mid, old, b, a)
        case (_, 1):
            return equal_left(Less, r, new, mid, old, b, a)
        case (_, _):
            return then(new)(mid)(old)(b)(a)


def arc_best[V: Type](Less: Fn[V, V, Type], r: Nat, s: Nat, new: V, old: V, a: Arc(Less, r, new, old), b: Arc(Less, s, new, old)) -> Arc(
    Less, best(r, s), new, old
):
    match r, s:
        case (0, _):
            return b
        case (_, 0):
            return a
        case (1, _):
            return b
        case (_, _):
            return a


def arc_after[V: Type](
    Less: Fn[V, V, Type], then: Trans[V, Less], r: Nat, row: List[Nat], old: V, mid: V, new: Fn[Nat, V], a: Arc(Less, r, mid, old),
    b: Pi[Nat, lambda j: Arc(Less, at(row, j), new(j), mid)], j: Nat,
) -> Arc(Less, at(after_step(r, row), j), new(j), old):
    match row, j:
        case (Nil(), _):
            return Tt()
        case (Cons(s, _), 0):
            return arc_join(Less, then, r, s, old, mid, new(0), a, b(0))
        case (Cons(_, rest), _):
            return arc_after(Less, then, r, rest, old, mid, lambda k: new(suc(k)), a, lambda k: b(suc(k)), j - 1)


def arc_best_row[V: Type](
    Less: Fn[V, V, Type], one: List[Nat], two: List[Nat], old: V, new: Fn[Nat, V], a: Pi[Nat, lambda j: Arc(Less, at(one, j), new(j), old)],
    b: Pi[Nat, lambda j: Arc(Less, at(two, j), new(j), old)], j: Nat,
) -> Arc(Less, at(best_row(one, two), j), new(j), old):
    match one, two, j:
        case (Nil(), _, _):
            return b(j)
        case (_, Nil(), _):
            return a(j)
        case (Cons(r, _), Cons(s, _), 0):
            return arc_best(Less, r, s, new(0), old, a(0), b(0))
        case (Cons(_, more), Cons(_, rest), _):
            return arc_best_row(Less, more, rest, old, lambda k: new(suc(k)), lambda k: a(suc(k)), lambda k: b(suc(k)), j - 1)


def arc_through[V: Type](
    Less: Fn[V, V, Type], then: Trans[V, Less], row: List[Nat], rows: List[List[Nat]], old: V, mid: Fn[Nat, V], new: Fn[Nat, V],
    a: Pi[Nat, lambda k: Arc(Less, at(row, k), mid(k), old)],
    b: Pi[Nat, lambda k: Pi[Nat, lambda j: Arc(Less, at(row_at(rows, k), j), new(j), mid(k))]], j: Nat,
) -> Arc(Less, at(through(row, rows), j), new(j), old):
    match row, rows:
        case (Cons(r, more), Cons(next_, rest)):
            return arc_best_row(
                Less, after_step(r, next_), through(more, rest), old, new, lambda k: arc_after(Less, then, r, next_, old, mid(0), new, a(0), b(0), k),
                lambda k: arc_through(Less, then, more, rest, old, lambda i: mid(suc(i)), new, lambda i: a(suc(i)), lambda i: b(suc(i)), k), j,
            )
        case (Nil(), _):
            return Tt()
        case (_, Nil()):
            return Tt()


def arc_compose[V: Type](
    Less: Fn[V, V, Type], then: Trans[V, Less], one: List[List[Nat]], two: List[List[Nat]], old: Fn[Nat, V], mid: Fn[Nat, V], new: Fn[Nat, V],
    a: Pi[Nat, lambda i: Pi[Nat, lambda k: Arc(Less, at(row_at(one, i), k), mid(k), old(i))]],
    b: Pi[Nat, lambda k: Pi[Nat, lambda j: Arc(Less, at(row_at(two, k), j), new(j), mid(k))]], i: Nat, j: Nat,
) -> Arc(Less, at(row_at(compose(one, two), i), j), new(j), old(i)):
    match one, i:
        case (Nil(), _):
            return Tt()
        case (Cons(row, _), 0):
            return arc_through(Less, then, row, two, old(0), mid, new, a(0), b, j)
        case (Cons(_, rest), _):
            return arc_compose(Less, then, rest, two, lambda k: old(suc(k)), mid, new, lambda k: a(suc(k)), b, i - 1, j)


# -- calls and paths ---------------------------------------------------------


class Path(Data):
    pass


@dataclass(frozen=True)
class Call(Path):
    caller: Nat
    callee: Nat
    rows: List[List[Nat]]


class State[V: Type](Data):
    """A function about to run, with its arguments."""


@dataclass(frozen=True)
class Running[V: Type](State[V]):
    function: Nat
    args: Fn[Nat, V]


class Goes[V: Type, Less: Fn[V, V, Type], p: Path, new: State[V], old: State[V]](Data):
    """``p`` leads from ``old`` to ``new``."""


@dataclass(frozen=True)
class GoesBy[V: Type, Less: Fn[V, V, Type], p: Path, new: State[V], old: State[V]](Goes[V, Less, p, new, old]):
    leaves: Eq[old.function, p.caller]
    enters: Eq[new.function, p.callee]
    arcs: Pi[Nat, lambda i: Pi[Nat, lambda j: Arc(Less, at(row_at(p.rows, i), j), new.args(j), old.args(i))]]


def both_ways(p: Path, q: Path) -> Path:
    return Call(p.caller, q.callee, compose(p.rows, q.rows))


def goes_on[V: Type](Less: Fn[V, V, Type], then: Trans[V, Less], p: Path, q: Path, old: State[V], mid: State[V], new: State[V], one: Goes[
    V, Less, p, mid, old
], two: Goes[V, Less, q, new, mid]) -> Goes[V, Less, both_ways(p, q), new, old]:
    match one, two:
        case (GoesBy(leaves, _, a), GoesBy(_, enters, b)):
            return GoesBy(leaves, enters, lambda i: lambda j: arc_compose(Less, then, p.rows, q.rows, old.args, mid.args, new.args, a, b, i, j))


class In[p: Path, paths: List[Path]](Data):
    pass


@dataclass(frozen=True)
class First[p: Path, rest: List[Path]](In[p, Cons(p, rest)]):
    pass


@dataclass(frozen=True)
class Later[p: Path, q: Path, rest: List[Path]](In[p, Cons(q, rest)]):
    where: In[p, rest]


class Led[V: Type, Less: Fn[V, V, Type], paths: List[Path], new: State[V], old: State[V]](Data):
    """Some path of the list leads from ``old`` to ``new``."""


@dataclass(frozen=True)
class LedBy[V: Type, Less: Fn[V, V, Type], paths: List[Path], new: State[V], old: State[V]](Led[V, Less, paths, new, old]):
    path: Path
    listed: In[path, paths]
    goes: Goes[V, Less, path, new, old]


type Closed[calls: List[Path], paths: List[Path]] = Pi[Path, lambda p: Fn[In[p, paths], Pi[Path, lambda q: Fn[
    In[q, calls], Eq[p.callee, q.caller], In[both_ways(p, q), paths]
]]]]


type Listed[calls: List[Path], paths: List[Path]] = Pi[Path, lambda c: Fn[In[c, calls], In[c, paths]]]


def led_there[V: Type, Less: Fn[V, V, Type], calls: List[Path], paths: List[Path]](
    listed: Listed[calls, paths], new: State[V], old: State[V], led: Led[V, Less, calls, new, old],
) -> Led[V, Less, paths, new, old]:
    match led:
        case LedBy(c, i, goes):
            return LedBy(c, listed(c)(i), goes)


def led_on[V: Type, Less: Fn[V, V, Type], calls: List[Path], paths: List[Path]](
    then: Trans[V, Less], closed: Closed[calls, paths], old: State[V], mid: State[V], new: State[V], one: Led[V, Less, paths, mid, old],
    two: Led[V, Less, calls, new, mid],
) -> Led[V, Less, paths, new, old]:
    match one, two:
        case (LedBy(p, i, GoesBy(leaves, enters, a)), LedBy(q, j, GoesBy(leaves1, enters1, b))):
            return LedBy(both_ways(p, q), closed(p)(i)(q)(j)(trans(sym(enters), leaves1)), goes_on(
                Less, then, p, q, old, mid, new, GoesBy(leaves, enters, a), GoesBy(leaves1, enters1, b)
            ))


# -- the last state on each path of a branch ---------------------------------


class Marks[V: Type, paths: List[Path]](Data):
    pass


@dataclass(frozen=True)
class NoMarks[V: Type](Marks[V, Nil()]):
    pass


@dataclass(frozen=True)
class Mark[V: Type, p: Path, rest: List[Path]](Marks[V, Cons(p, rest)]):
    last: Maybe[State[V]]
    others: Marks[V, rest]


def mark[V: Type](paths: List[Path], marks: Marks[V, paths], p: Path, i: In[p, paths], x: State[V]) -> Marks[V, paths]:
    match paths, marks, i:
        case (Cons(_, _), Mark(_, others), First()):
            return Mark(Just(x), others)
        case (Cons(_, rest), Mark(last, others), Later(where)):
            return Mark(last, mark(rest, others, p, where, x))


def Follows[V: Type](Less: Fn[V, V, Type], p: Path, new: State[V], last: Maybe[State[V]]) -> Type:
    match last:
        case Nothing():
            return Unit
        case Just(old):
            return Goes[V, Less, p, new, old]


def Under[V: Type](Less: Fn[V, V, Type], paths: List[Path], marks: Marks[V, paths], x: State[V]) -> Type:
    """``x`` follows the last state of every path."""
    match paths, marks:
        case (Nil(), _):
            return Unit
        case (Cons(p, rest), Mark(last, others)):
            return And[Follows(Less, p, x, last), Under(Less, rest, others, x)]


def under_mark[V: Type](
    Less: Fn[V, V, Type], paths: List[Path], marks: Marks[V, paths], x: State[V], under: Under(Less, paths, marks, x), p: Path, i: In[p, paths],
    n: State[V], goes: Goes[V, Less, p, x, n],
) -> Under(Less, paths, mark(paths, marks, p, i, n), x):
    match paths, marks, i, under:
        case (Cons(_, _), Mark(_, _), First(), Both(_, more)):
            return Both(goes, more)
        case (Cons(_, rest), Mark(_, others), Later(where), Both(here, more)):
            return Both(here, under_mark(Less, rest, others, x, more, p, where, n, goes))


class Moves[V: Type, Less: Fn[V, V, Type], paths: List[Path], new: Marks[V, paths], old: Marks[V, paths]](Data):
    """One path has a later last state."""


@dataclass(frozen=True)
class MovesHere[V: Type, Less: Fn[V, V, Type], p: Path, rest: List[Path], x: State[V], last: Maybe[State[V]], others: Marks[V, rest]](
    Moves[V, Less, Cons(p, rest), Mark(Just(x), others), Mark(last, others)]
):
    follows: Follows(Less, p, x, last)


@dataclass(frozen=True)
class MovesLater[V: Type, Less: Fn[V, V, Type], p: Path, rest: List[Path], last: Maybe[State[V]], new: Marks[V, rest], old: Marks[V, rest]](
    Moves[V, Less, Cons(p, rest), Mark(last, new), Mark(last, old)]
):
    where: Moves[V, Less, rest, new, old]


def mark_moves[V: Type](
    Less: Fn[V, V, Type], paths: List[Path], marks: Marks[V, paths], x: State[V], under: Under(Less, paths, marks, x), p: Path, i: In[p, paths],
) -> Moves[V, Less, paths, mark(paths, marks, p, i, x), marks]:
    match paths, marks, i, under:
        case (Cons(_, _), Mark(_, _), First(), Both(here, _)):
            return MovesHere(here)
        case (Cons(_, rest), Mark(_, others), Later(where), Both(_, more)):
            return MovesLater(mark_moves(Less, rest, others, x, more, p, where))


class LastMoves[V: Type, Less: Fn[V, V, Type], p: Path, new: Maybe[State[V]], old: Maybe[State[V]]](Data):
    pass


@dataclass(frozen=True)
class IsLast[V: Type, Less: Fn[V, V, Type], p: Path, x: State[V], old: Maybe[State[V]]](LastMoves[V, Less, p, Just(x), old]):
    follows: Follows(Less, p, x, old)


type Founded[V: Type, Less: Fn[V, V, Type], p: Path] = Pi[State[V], lambda x: Acc[State[V], Goes[V, Less, p], x]]


def just_moved[V: Type](Less: Fn[V, V, Type], p: Path, x: State[V], a: Acc[State[V], Goes[V, Less, p], x], new: Maybe[State[V]], moves: LastMoves[
    V, Less, p, new, Just(x)
]) -> Acc[Maybe[State[V]], LastMoves[V, Less, p], new]:
    match a, new, moves:
        case (Below(each), Just(y), IsLast(goes)):
            return just_ends(Less, p, y, each(y)(goes))


def just_ends[V: Type](Less: Fn[V, V, Type], p: Path, x: State[V], a: Acc[State[V], Goes[V, Less, p], x]) -> Acc[
    Maybe[State[V]], LastMoves[V, Less, p], Just(x)
]:
    return Below(lambda new: lambda moves: just_moved(Less, p, x, a, new, moves))


def none_moved[V: Type](Less: Fn[V, V, Type], p: Path, founded: Founded[V, Less, p], new: Maybe[State[V]], moves: LastMoves[V, Less, p, new, Nothing()]) -> Acc[
    Maybe[State[V]], LastMoves[V, Less, p], new
]:
    match new, moves:
        case (Just(y), IsLast(_)):
            return just_ends(Less, p, y, founded(y))


def last_ends[V: Type](Less: Fn[V, V, Type], p: Path, founded: Founded[V, Less, p], last: Maybe[State[V]]) -> Acc[
    Maybe[State[V]], LastMoves[V, Less, p], last
]:
    match last:
        case Nothing():
            return Below(lambda new: lambda moves: none_moved(Less, p, founded, new, moves))
        case Just(x):
            return just_ends(Less, p, x, founded(x))


def mark_moved[V: Type](
    Less: Fn[V, V, Type], p: Path, rest: List[Path], last: Maybe[State[V]], others: Marks[V, rest], a: Acc[Maybe[State[V]], LastMoves[V, Less, p], last],
    b: Acc[Marks[V, rest], Moves[V, Less, rest], others], new: Marks[V, Cons(p, rest)], moves: Moves[V, Less, Cons(p, rest), new, Mark(last, others)],
) -> Acc[Marks[V, Cons(p, rest)], Moves[V, Less, Cons(p, rest)], new]:
    match a, b, new, moves:
        case (Below(each), _, Mark(Just(x), _), MovesHere(follows)):
            return mark_ends(Less, p, rest, Just(x), others, each(Just(x))(IsLast(follows)), b)
        case (_, Below(each), Mark(_, more), MovesLater(where)):
            return mark_ends(Less, p, rest, last, more, a, each(more)(where))


def mark_ends[V: Type](
    Less: Fn[V, V, Type], p: Path, rest: List[Path], last: Maybe[State[V]], others: Marks[V, rest], a: Acc[Maybe[State[V]], LastMoves[V, Less, p], last],
    b: Acc[Marks[V, rest], Moves[V, Less, rest], others],
) -> Acc[Marks[V, Cons(p, rest)], Moves[V, Less, Cons(p, rest)], Mark(last, others)]:
    return Below(lambda new: lambda moves: mark_moved(Less, p, rest, last, others, a, b, new, moves))


type AllFounded[V: Type, Less: Fn[V, V, Type], paths: List[Path]] = Pi[Path, lambda p: Fn[In[p, paths], Founded[V, Less, p]]]


def none_there[V: Type](Less: Fn[V, V, Type], new: Marks[V, Nil()], old: Marks[V, Nil()], moves: Moves[V, Less, Nil(), new, old]) -> Acc[
    Marks[V, Nil()], Moves[V, Less, Nil()], new
]:
    return impossible(moves)


def marks_end[V: Type](Less: Fn[V, V, Type], paths: List[Path], founded: AllFounded[V, Less, paths], marks: Marks[V, paths]) -> Acc[
    Marks[V, paths], Moves[V, Less, paths], marks
]:
    match paths, marks:
        case (Nil(), _):
            return Below(lambda new: lambda moves: none_there(Less, new, marks, moves))
        case (Cons(p, rest), Mark(last, others)):
            return mark_ends(Less, p, rest, last, others, last_ends(Less, p, founded(p)(First()), last), marks_end(
                Less, rest, lambda q: lambda i: founded(q)(Later(i)), others
            ))


# -- the tree ----------------------------------------------------------------


type Among[some: List[Path], paths: List[Path]] = Pi[Path, lambda p: Fn[In[p, some], In[p, paths]]]


class Tree[V: Type, paths: List[Path], marks: Marks[V, paths]](Data):
    pass


class Places[V: Type, paths: List[Path], marks: Marks[V, paths], n: State[V], some: List[Path], up: Among[some, paths]](Data):
    pass


@dataclass(frozen=True)
class Free[V: Type, paths: List[Path], marks: Marks[V, paths]](Tree[V, paths, marks]):
    pass


@dataclass(frozen=True)
class Node[V: Type, paths: List[Path], marks: Marks[V, paths]](Tree[V, paths, marks]):
    state: State[V]
    places: Places[V, paths, marks, state, paths, lambda p: lambda i: i]


@dataclass(frozen=True)
class NoPlace[V: Type, paths: List[Path], marks: Marks[V, paths], n: State[V], up: Among[Nil(), paths]](Places[V, paths, marks, n, Nil(), up]):
    pass


@dataclass(frozen=True)
class Place[V: Type, paths: List[Path], marks: Marks[V, paths], n: State[V], p: Path, rest: List[Path], up: Among[Cons(p, rest), paths]](
    Places[V, paths, marks, n, Cons(p, rest), up]
):
    tree: Tree[V, paths, mark(paths, marks, p, up(p)(First()), n)]
    others: Places[V, paths, marks, n, rest, lambda q: lambda i: up(q)(Later(i))]


def all_free[V: Type](paths: List[Path], marks: Marks[V, paths], n: State[V], some: List[Path], up: Among[some, paths]) -> Places[
    V, paths, marks, n, some, up
]:
    match some:
        case Nil():
            return NoPlace()
        case Cons(_, rest):
            return Place(Free(), all_free(paths, marks, n, rest, lambda q: lambda i: up(q)(Later(i))))


def Lands[V: Type](Less: Fn[V, V, Type], paths: List[Path], marks: Marks[V, paths], new: Tree[V, paths, marks], old: Tree[V, paths, marks]) -> Type:
    """One state more is filed."""
    match old:
        case Free():
            return Exists[State[V], lambda x: And[
                Eq[new, Node(x, all_free(paths, marks, x, paths, lambda p: lambda i: i))], Under(Less, paths, marks, x)
            ]]
        case Node(n, places):
            return Exists[Places[V, paths, marks, n, paths, lambda p: lambda i: i], lambda more: And[
                Eq[new, Node(n, more)], LandsIn(Less, paths, marks, n, paths, lambda p: lambda i: i, more, places)
            ]]


def LandsIn[V: Type](
    Less: Fn[V, V, Type], paths: List[Path], marks: Marks[V, paths], n: State[V], some: List[Path], up: Among[some, paths],
    new: Places[V, paths, marks, n, some, up], old: Places[V, paths, marks, n, some, up],
) -> Type:
    match some, old:
        case (Nil(), _):
            return Empty
        case (Cons(p, rest), Place(tree, others)):
            return Or[
                Exists[Tree[V, paths, mark(paths, marks, p, up(p)(First()), n)], lambda tree1: And[
                    Eq[new, Place(tree1, others)], Lands(Less, paths, mark(paths, marks, p, up(p)(First()), n), tree1, tree)
                ]],
                Exists[Places[V, paths, marks, n, rest, lambda q: lambda i: up(q)(Later(i))], lambda others1: And[
                    Eq[new, Place(tree, others1)], LandsIn(Less, paths, marks, n, rest, lambda q: lambda i: up(q)(Later(i)), others1, others)
                ]],
            ]


type TreeEnds[V: Type, Less: Fn[V, V, Type], paths: List[Path], marks: Marks[V, paths], t: Tree[V, paths, marks]] = Acc[
    Tree[V, paths, marks], lambda new: lambda old: Lands(Less, paths, marks, new, old), t
]
type PlacesEnd[
    V: Type, Less: Fn[V, V, Type], paths: List[Path], marks: Marks[V, paths], n: State[V], some: List[Path], up: Among[some, paths],
    t: Places[V, paths, marks, n, some, up],
] = Acc[Places[V, paths, marks, n, some, up], lambda new: lambda old: LandsIn(Less, paths, marks, n, some, up, new, old), t]
type MarksEnd[V: Type, Less: Fn[V, V, Type], paths: List[Path], marks: Marks[V, paths]] = Acc[Marks[V, paths], Moves[V, Less, paths], marks]


def none_filed[V: Type](
    Less: Fn[V, V, Type], paths: List[Path], marks: Marks[V, paths], n: State[V], up: Among[Nil(), paths], new: Places[V, paths, marks, n, Nil(), up],
    lands: LandsIn(Less, paths, marks, n, Nil(), up, new, NoPlace()),
) -> PlacesEnd[V, Less, paths, marks, n, Nil(), up, new]:
    return impossible(lands)


def place_filed[V: Type](
    Less: Fn[V, V, Type], paths: List[Path], marks: Marks[V, paths], n: State[V], p: Path, rest: List[Path], up: Among[Cons(p, rest), paths],
    tree: Tree[V, paths, mark(paths, marks, p, up(p)(First()), n)], others: Places[V, paths, marks, n, rest, lambda q: lambda i: up(q)(Later(i))],
    a: TreeEnds[V, Less, paths, mark(paths, marks, p, up(p)(First()), n), tree],
    b: PlacesEnd[V, Less, paths, marks, n, rest, lambda q: lambda i: up(q)(Later(i)), others], new: Places[V, paths, marks, n, Cons(p, rest), up],
    lands: LandsIn(Less, paths, marks, n, Cons(p, rest), up, new, Place(tree, others)),
) -> PlacesEnd[V, Less, paths, marks, n, Cons(p, rest), up, new]:
    match a, b, new, lands:
        case (Below(each), _, _, Inl(Pair(tree1, Both(Refl(), here)))):
            return place_ends(Less, paths, marks, n, p, rest, up, tree1, others, each(tree1)(here), b)
        case (_, Below(each), _, Inr(Pair(others1, Both(Refl(), where)))):
            return place_ends(Less, paths, marks, n, p, rest, up, tree, others1, a, each(others1)(where))


def place_ends[V: Type](
    Less: Fn[V, V, Type], paths: List[Path], marks: Marks[V, paths], n: State[V], p: Path, rest: List[Path], up: Among[Cons(p, rest), paths],
    tree: Tree[V, paths, mark(paths, marks, p, up(p)(First()), n)], others: Places[V, paths, marks, n, rest, lambda q: lambda i: up(q)(Later(i))],
    a: TreeEnds[V, Less, paths, mark(paths, marks, p, up(p)(First()), n), tree],
    b: PlacesEnd[V, Less, paths, marks, n, rest, lambda q: lambda i: up(q)(Later(i)), others],
) -> PlacesEnd[V, Less, paths, marks, n, Cons(p, rest), up, Place(tree, others)]:
    return Below(lambda new: lambda lands: place_filed(Less, paths, marks, n, p, rest, up, tree, others, a, b, new, lands))


def node_filed[V: Type](
    Less: Fn[V, V, Type], paths: List[Path], marks: Marks[V, paths], n: State[V], places: Places[V, paths, marks, n, paths, lambda p: lambda i: i],
    a: PlacesEnd[V, Less, paths, marks, n, paths, lambda p: lambda i: i, places], new: Tree[V, paths, marks],
    lands: Lands(Less, paths, marks, new, Node(n, places)),
) -> TreeEnds[V, Less, paths, marks, new]:
    match a, lands:
        case (Below(each), Pair(places1, Both(Refl(), where))):
            return node_ends(Less, paths, marks, n, places1, each(places1)(where))


def node_ends[V: Type](
    Less: Fn[V, V, Type], paths: List[Path], marks: Marks[V, paths], n: State[V], places: Places[V, paths, marks, n, paths, lambda p: lambda i: i],
    a: PlacesEnd[V, Less, paths, marks, n, paths, lambda p: lambda i: i, places],
) -> TreeEnds[V, Less, paths, marks, Node(n, places)]:
    return Below(lambda new: lambda lands: node_filed(Less, paths, marks, n, places, a, new, lands))


def all_free_end[V: Type](
    Less: Fn[V, V, Type], paths: List[Path], marks: Marks[V, paths], a: MarksEnd[V, Less, paths, marks], n: State[V], under: Under(Less, paths, marks, n),
    some: List[Path], up: Among[some, paths],
) -> PlacesEnd[V, Less, paths, marks, n, some, up, all_free(paths, marks, n, some, up)]:
    match a, some:
        case (_, Nil()):
            return Below(lambda new: lambda lands: none_filed(Less, paths, marks, n, up, new, lands))
        case (Below(each), Cons(p, rest)):
            return place_ends(
                Less, paths, marks, n, p, rest, up, Free(), all_free(paths, marks, n, rest, lambda q: lambda i: up(q)(Later(i))), free_ends(
                    Less, paths, mark(paths, marks, p, up(p)(First()), n),
                    each(mark(paths, marks, p, up(p)(First()), n))(mark_moves(Less, paths, marks, n, under, p, up(p)(First()))),
                ), all_free_end(Less, paths, marks, a, n, under, rest, lambda q: lambda i: up(q)(Later(i)))
            )


def free_filed[V: Type](
    Less: Fn[V, V, Type], paths: List[Path], marks: Marks[V, paths], a: MarksEnd[V, Less, paths, marks], new: Tree[V, paths, marks],
    lands: Lands(Less, paths, marks, new, Free()),
) -> TreeEnds[V, Less, paths, marks, new]:
    match lands:
        case Pair(x, Both(Refl(), under)):
            return node_ends(
                Less, paths, marks, x, all_free(paths, marks, x, paths, lambda p: lambda i: i),
                all_free_end(Less, paths, marks, a, x, under, paths, lambda p: lambda i: i),
            )


def free_ends[V: Type](Less: Fn[V, V, Type], paths: List[Path], marks: Marks[V, paths], a: MarksEnd[V, Less, paths, marks]) -> TreeEnds[
    V, Less, paths, marks, Free()
]:
    return Below(lambda new: lambda lands: free_filed(Less, paths, marks, a, new, lands))


# -- filing a state ----------------------------------------------------------


def Known[V: Type](Less: Fn[V, V, Type], paths: List[Path], marks: Marks[V, paths], t: Tree[V, paths, marks], x: State[V]) -> Type:
    """A path leads to ``x`` from every state in the tree."""
    match t:
        case Free():
            return Unit
        case Node(n, places):
            return And[Led[V, Less, paths, x, n], KnownIn(Less, paths, marks, n, paths, lambda p: lambda i: i, places, x)]


def KnownIn[V: Type](
    Less: Fn[V, V, Type], paths: List[Path], marks: Marks[V, paths], n: State[V], some: List[Path], up: Among[some, paths],
    t: Places[V, paths, marks, n, some, up], x: State[V],
) -> Type:
    match some, t:
        case (Nil(), _):
            return Unit
        case (Cons(p, rest), Place(tree, others)):
            return And[Known(Less, paths, mark(paths, marks, p, up(p)(First()), n), tree, x), KnownIn(
                Less, paths, marks, n, rest, lambda q: lambda i: up(q)(Later(i)), others, x
            )]


def known_next[V: Type](
    Less: Fn[V, V, Type], then: Trans[V, Less], calls: List[Path], paths: List[Path], closed: Closed[calls, paths], marks: Marks[V, paths], t: Tree[V, paths, marks], x: State[V],
    y: State[V], led: Led[V, Less, calls, y, x], known: Known(Less, paths, marks, t, x),
) -> Known(Less, paths, marks, t, y):
    match t, known:
        case (Free(), _):
            return Tt()
        case (Node(n, places), Both(here, more)):
            return Both(led_on(then, closed, n, x, y, here, led), known_next_in(
                Less, then, calls, paths, closed, marks, n, paths, lambda p: lambda i: i, places, x, y, led, more
            ))


def known_next_in[V: Type](
    Less: Fn[V, V, Type], then: Trans[V, Less], calls: List[Path], paths: List[Path], closed: Closed[calls, paths], marks: Marks[V, paths], n: State[V], some: List[Path],
    up: Among[some, paths], t: Places[V, paths, marks, n, some, up], x: State[V], y: State[V], led: Led[V, Less, calls, y, x],
    known: KnownIn(Less, paths, marks, n, some, up, t, x),
) -> KnownIn(Less, paths, marks, n, some, up, t, y):
    match some, t, known:
        case (Nil(), _, _):
            return Tt()
        case (Cons(p, rest), Place(tree, others), Both(here, more)):
            return Both(known_next(Less, then, calls, paths, closed, mark(paths, marks, p, up(p)(First()), n), tree, x, y, led, here), known_next_in(
                Less, then, calls, paths, closed, marks, n, rest, lambda q: lambda i: up(q)(Later(i)), others, x, y, led, more
            ))


def known_free[V: Type](
    Less: Fn[V, V, Type], paths: List[Path], marks: Marks[V, paths], n: State[V], some: List[Path], up: Among[some, paths], y: State[V],
) -> KnownIn(Less, paths, marks, n, some, up, all_free(paths, marks, n, some, up), y):
    match some:
        case Nil():
            return Tt()
        case Cons(_, rest):
            return Both(Tt(), known_free(Less, paths, marks, n, rest, lambda q: lambda i: up(q)(Later(i)), y))


class Filed[V: Type, Less: Fn[V, V, Type], calls: List[Path], paths: List[Path], marks: Marks[V, paths], t: Tree[V, paths, marks], x: State[V]](Data):
    pass


@dataclass(frozen=True)
class IsFiled[V: Type, Less: Fn[V, V, Type], calls: List[Path], paths: List[Path], marks: Marks[V, paths], t: Tree[V, paths, marks], x: State[V]](
    Filed[V, Less, calls, paths, marks, t, x]
):
    new: Tree[V, paths, marks]
    lands: Lands(Less, paths, marks, new, t)
    known: Pi[State[V], lambda y: Fn[Led[V, Less, calls, y, x], Known(Less, paths, marks, new, y)]]


class FiledIn[
    V: Type, Less: Fn[V, V, Type], calls: List[Path], paths: List[Path], marks: Marks[V, paths], n: State[V], some: List[Path], up: Among[some, paths],
    t: Places[V, paths, marks, n, some, up], x: State[V],
](Data):
    pass


@dataclass(frozen=True)
class IsFiledIn[
    V: Type, Less: Fn[V, V, Type], calls: List[Path], paths: List[Path], marks: Marks[V, paths], n: State[V], some: List[Path], up: Among[some, paths],
    t: Places[V, paths, marks, n, some, up], x: State[V],
](FiledIn[V, Less, calls, paths, marks, n, some, up, t, x]):
    new: Places[V, paths, marks, n, some, up]
    lands: LandsIn(Less, paths, marks, n, some, up, new, t)
    known: Pi[State[V], lambda y: Fn[Led[V, Less, calls, y, x], KnownIn(Less, paths, marks, n, some, up, new, y)]]


def file[V: Type](
    Less: Fn[V, V, Type], then: Trans[V, Less], calls: List[Path], paths: List[Path], closed: Closed[calls, paths], listed: Listed[calls, paths], marks: Marks[V, paths], t: Tree[V, paths, marks], x: State[V],
    under: Under(Less, paths, marks, x), known: Known(Less, paths, marks, t, x),
) -> Filed[V, Less, calls, paths, marks, t, x]:
    match t, known:
        case (Free(), _):
            return IsFiled(Node(x, all_free(paths, marks, x, paths, lambda p: lambda i: i)), Pair(x, Both(Refl(), under)), lambda y: lambda led: Both(
                led_there(listed, y, x, led), known_free(Less, paths, marks, x, paths, lambda p: lambda i: i, y)
            ))
        case (Node(n, places), Both(LedBy(p, i, goes), more)):
            match file_in(Less, then, calls, paths, closed, listed, marks, n, paths, lambda q: lambda j: j, places, x, under, more, p, i, goes):
                case IsFiledIn(new, lands, next_):
                    return IsFiled(Node(n, new), Pair(new, Both(Refl(), lands)), lambda y: lambda led: Both(
                        led_on(then, closed, n, x, y, LedBy(p, i, goes), led), next_(y)(led)
                    ))


def file_in[V: Type](
    Less: Fn[V, V, Type], then: Trans[V, Less], calls: List[Path], paths: List[Path], closed: Closed[calls, paths], listed: Listed[calls, paths], marks: Marks[V, paths], n: State[V], some: List[Path],
    up: Among[some, paths], t: Places[V, paths, marks, n, some, up], x: State[V], under: Under(Less, paths, marks, x),
    known: KnownIn(Less, paths, marks, n, some, up, t, x), p: Path, i: In[p, some], goes: Goes[V, Less, p, x, n],
) -> FiledIn[V, Less, calls, paths, marks, n, some, up, t, x]:
    match some, i, t, known:
        case (Cons(_, rest), First(), Place(tree, others), Both(here, more)):
            match file(
                Less, then, calls, paths, closed, listed, mark(paths, marks, p, up(p)(First()), n), tree, x,
                under_mark(Less, paths, marks, x, under, p, up(p)(First()), n, goes), here,
            ):
                case IsFiled(new, lands, next_):
                    return IsFiledIn(Place(new, others), Inl(Pair(new, Both(Refl(), lands))), lambda y: lambda led: Both(next_(y)(led), known_next_in(
                        Less, then, calls, paths, closed, marks, n, rest, lambda q: lambda j: up(q)(Later(j)), others, x, y, led, more
                    )))
        case (Cons(q, rest), Later(where), Place(tree, others), Both(here, more)):
            match file_in(Less, then, calls, paths, closed, listed, marks, n, rest, lambda r: lambda j: up(r)(Later(j)), others, x, under, more, p, where, goes):
                case IsFiledIn(new, lands, next_):
                    return IsFiledIn(Place(tree, new), Inr(Pair(new, Both(Refl(), lands))), lambda y: lambda led: Both(known_next(
                        Less, then, calls, paths, closed, mark(paths, marks, q, up(q)(First()), n), tree, x, y, led, here
                    ), next_(y)(led)))


# -- no run is endless -------------------------------------------------------


def run_ends[V: Type](
    Less: Fn[V, V, Type], then: Trans[V, Less], calls: List[Path], paths: List[Path], closed: Closed[calls, paths], listed: Listed[calls, paths], marks: Marks[V, paths], t: Tree[V, paths, marks],
    a: TreeEnds[V, Less, paths, marks, t], all_: Pi[State[V], lambda x: Under(Less, paths, marks, x)], x: State[V], known: Known(Less, paths, marks, t, x),
) -> Acc[State[V], Led[V, Less, calls], x]:
    match a, file(Less, then, calls, paths, closed, listed, marks, t, x, all_(x), known):
        case (Below(each), IsFiled(new, lands, next_)):
            return Below(lambda y: lambda led: run_ends(Less, then, calls, paths, closed, listed, marks, new, each(new)(lands), all_, y, next_(y)(led)))


def no_marks[V: Type](paths: List[Path]) -> Marks[V, paths]:
    match paths:
        case Nil():
            return NoMarks()
        case Cons(_, rest):
            return Mark(Nothing(), no_marks(rest))


def under_none[V: Type](Less: Fn[V, V, Type], paths: List[Path], x: State[V]) -> Under(Less, paths, no_marks(paths), x):
    match paths:
        case Nil():
            return Tt()
        case Cons(_, rest):
            return Both(Tt(), under_none(Less, rest, x))


def paths_end[V: Type](
    Less: Fn[V, V, Type], then: Trans[V, Less], calls: List[Path], paths: List[Path], closed: Closed[calls, paths], listed: Listed[calls, paths], founded: AllFounded[V, Less, paths], x: State[V],
) -> Acc[State[V], Led[V, Less, calls], x]:
    return run_ends(Less, then, calls, paths, closed, listed, no_marks(paths), Free(), free_ends(
        Less, paths, no_marks(paths), marks_end(Less, paths, founded, no_marks(paths))
    ), lambda y: under_none(Less, paths, y), x, Tt())


# -- a path that makes an argument smaller when it is repeated ---------------


class Strict[r: Nat](Data):
    pass


@dataclass(frozen=True)
class IsStrict[k: Nat](Strict[suc(suc(k))]):
    pass


def strict_less[V: Type](Less: Fn[V, V, Type], r: Nat, new: V, old: V, strict: Strict[r], a: Arc(Less, r, new, old)) -> Less(new)(old):
    match strict:
        case IsStrict():
            return a


def repeated(rows: List[List[Nat]], again: List[List[Nat]], times: Nat) -> List[List[Nat]]:
    match times:
        case 0:
            return rows
        case _:
            return repeated(compose(rows, again), again, times - 1)


def unroll[V: Type](
    Less: Fn[V, V, Type], then: Trans[V, Less], p: Path, times: Nat, rows: List[List[Nat]], x: State[V], y: State[V],
    goes: Goes[V, Less, Call(p.caller, p.callee, rows), y, x],
    rest: Pi[State[V], lambda z: Fn[Goes[V, Less, Call(p.caller, p.callee, repeated(rows, p.rows, times)), z, x], Acc[State[V], Goes[V, Less, p], z]]],
) -> Acc[State[V], Goes[V, Less, p], y]:
    match times:
        case 0:
            return rest(y)(goes)
        case _:
            return Below(lambda z: lambda on: unroll(Less, then, p, times - 1, compose(rows, p.rows), x, z, goes_on(
                Less, then, Call(p.caller, p.callee, rows), p, x, y, z, goes, on
            ), rest))


def made_smaller[V: Type](Less: Fn[V, V, Type], p: Path, i: Nat, strict: Strict[at(row_at(p.rows, i), i)], x: State[V], z: State[V], goes: Goes[
    V, Less, p, z, x
]) -> Less(z.args(i))(x.args(i)):
    match goes:
        case GoesBy(_, _, arcs):
            return strict_less(Less, at(row_at(p.rows, i), i), z.args(i), x.args(i), strict, arcs(i)(i))


def shrinking[V: Type](
    Less: Fn[V, V, Type], then: Trans[V, Less], p: Path, times: Nat, i: Nat, strict: Strict[at(row_at(repeated(p.rows, p.rows, times), i), i)], x: State[V],
    a: Acc[V, Less, x.args(i)],
) -> Acc[State[V], Goes[V, Less, p], x]:
    match a:
        case Below(each):
            return Below(lambda y: lambda goes: unroll(Less, then, p, times, p.rows, x, y, goes, lambda z: lambda far: shrinking(
                Less, then, p, times, i, strict, z,
                each(z.args(i))(made_smaller(Less, Call(p.caller, p.callee, repeated(p.rows, p.rows, times)), i, strict, x, z, far)),
            )))


class Rests[p: Path](Data):
    """Why ``p`` cannot be followed for ever."""


@dataclass(frozen=True)
class Leaves[p: Path](Rests[p]):
    elsewhere: Fn[Eq[p.caller, p.callee], Empty]


@dataclass(frozen=True)
class Shrinks[p: Path](Rests[p]):
    times: Nat
    argument: Nat
    strict: Strict[at(row_at(repeated(p.rows, p.rows, times), argument), argument)]


def no_return[V: Type](Less: Fn[V, V, Type], p: Path, elsewhere: Fn[Eq[p.caller, p.callee], Empty], x: State[V], y: State[V], z: State[V], one: Goes[
    V, Less, p, y, x
], two: Goes[V, Less, p, z, y]) -> Empty:
    match one, two:
        case (GoesBy(_, enters, _), GoesBy(leaves, _, _)):
            return elsewhere(trans(sym(leaves), enters))


def path_rests[V: Type](
    Less: Fn[V, V, Type], then: Trans[V, Less], founded: Pi[V, lambda v: Acc[V, Less, v]], p: Path, rests: Rests[p], x: State[V],
) -> Acc[State[V], Goes[V, Less, p], x]:
    match rests:
        case Leaves(elsewhere):
            return Below(lambda y: lambda one: Below(lambda z: lambda two: absurd(no_return(Less, p, elsewhere, x, y, z, one, two))))
        case Shrinks(times, i, strict):
            return shrinking(Less, then, p, times, i, strict, x, founded(x.args(i)))


# -- the check itself --------------------------------------------------------


def suc_apart(n: Nat, m: Nat, apart: Fn[Eq[n, m], Empty], e: Eq[suc(n), suc(m)]) -> Empty:
    match e:
        case Refl():
            return apart(Refl())


def zero_apart(m: Nat, e: Eq[0, suc(m)]) -> Empty:
    return impossible(e)


def apart_zero(m: Nat, e: Eq[suc(m), 0]) -> Empty:
    return impossible(e)


def same_number(n: Nat, m: Nat) -> Dec[Eq[n, m]]:
    match n, m:
        case (0, 0):
            return Yes(Refl())
        case (0, _):
            return No(lambda e: zero_apart(m - 1, e))
        case (_, 0):
            return No(lambda e: apart_zero(n - 1, e))
        case (_, _):
            match same_number(n - 1, m - 1):
                case Yes(e):
                    return Yes(cong(suc, e))
                case No(apart):
                    return No(lambda e: suc_apart(n - 1, m - 1, apart, e))


def same_row(a: List[Nat], b: List[Nat]) -> Maybe[Eq[a, b]]:
    match a, b:
        case (Nil(), Nil()):
            return Just(Refl())
        case (Cons(r, more), Cons(s, rest)):
            match same_number(r, s):
                case Yes(Refl()):
                    match same_row(more, rest):
                        case Just(Refl()):
                            return Just(Refl())
                        case Nothing():
                            return Nothing()
                case No(_):
                    return Nothing()
        case (_, _):
            return Nothing()


def same_rows(a: List[List[Nat]], b: List[List[Nat]]) -> Maybe[Eq[a, b]]:
    match a, b:
        case (Nil(), Nil()):
            return Just(Refl())
        case (Cons(r, more), Cons(s, rest)):
            match same_row(r, s):
                case Just(Refl()):
                    match same_rows(more, rest):
                        case Just(Refl()):
                            return Just(Refl())
                        case Nothing():
                            return Nothing()
                case Nothing():
                    return Nothing()
        case (_, _):
            return Nothing()


def same_path(p: Path, q: Path) -> Maybe[Eq[p, q]]:
    match p, q:
        case (Call(a, b, rows), Call(c, d, rows1)):
            match same_number(a, c):
                case Yes(Refl()):
                    match same_number(b, d):
                        case Yes(Refl()):
                            match same_rows(rows, rows1):
                                case Just(Refl()):
                                    return Just(Refl())
                                case Nothing():
                                    return Nothing()
                        case No(_):
                            return Nothing()
                case No(_):
                    return Nothing()


def find(p: Path, paths: List[Path]) -> Maybe[In[p, paths]]:
    match paths:
        case Nil():
            return Nothing()
        case Cons(q, rest):
            match same_path(p, q):
                case Just(Refl()):
                    return Just(First())
                case Nothing():
                    match find(p, rest):
                        case Just(where):
                            return Just(Later(where))
                        case Nothing():
                            return Nothing()


class Every[P: Fn[Path, Type], paths: List[Path]](Data):
    pass


@dataclass(frozen=True)
class NoMore[P: Fn[Path, Type]](Every[P, Nil()]):
    pass


@dataclass(frozen=True)
class OneMore[P: Fn[Path, Type], p: Path, rest: List[Path]](Every[P, Cons(p, rest)]):
    holds: P(p)
    others: Every[P, rest]


def every[P: Fn[Path, Type]](check: Pi[Path, lambda p: Maybe[P(p)]], paths: List[Path]) -> Maybe[Every[P, paths]]:
    match paths:
        case Nil():
            return Just(NoMore())
        case Cons(p, rest):
            match check(p):
                case Just(holds):
                    match every(check, rest):
                        case Just(others):
                            return Just(OneMore(holds, others))
                        case Nothing():
                            return Nothing()
                case Nothing():
                    return Nothing()


def holds_at[P: Fn[Path, Type], paths: List[Path]](p: Path, i: In[p, paths], all_: Every[P, paths]) -> P(p):
    match i, all_:
        case (First(), OneMore(holds, _)):
            return holds
        case (Later(where), OneMore(_, others)):
            return holds_at(p, where, others)


type Continues[paths: List[Path], p: Path, q: Path] = Fn[Eq[p.callee, q.caller], In[both_ways(p, q), paths]]


def not_there(paths: List[Path], p: Path, q: Path, apart: Fn[Eq[p.callee, q.caller], Empty], e: Eq[p.callee, q.caller]) -> In[both_ways(p, q), paths]:
    return absurd(apart(e))


def continues(paths: List[Path], p: Path, q: Path) -> Maybe[Continues[paths, p, q]]:
    match same_number(p.callee, q.caller):
        case No(apart):
            return Just(lambda e: not_there(paths, p, q, apart, e))
        case Yes(_):
            match find(both_ways(p, q), paths):
                case Just(where):
                    return Just(lambda _: where)
                case Nothing():
                    return Nothing()


def strict_entry(r: Nat) -> Maybe[Strict[r]]:
    match r:
        case 0:
            return Nothing()
        case 1:
            return Nothing()
        case _:
            return Just(IsStrict())


type StrictAt[rows: List[List[Nat]]] = Exists[Nat, lambda i: Strict[at(row_at(rows, i), i)]]


def find_strict(rows: List[List[Nat]], width: Nat) -> Maybe[StrictAt[rows]]:
    match width:
        case 0:
            return Nothing()
        case _:
            match strict_entry(at(row_at(rows, width - 1), width - 1)):
                case Just(strict):
                    return Just(Pair(width - 1, strict))
                case Nothing():
                    return find_strict(rows, width - 1)


type StrictLater[rows: List[List[Nat]], again: List[List[Nat]]] = Exists[Nat, lambda times: StrictAt[repeated(rows, again, times)]]


def find_repeat(rows: List[List[Nat]], again: List[List[Nat]], width: Nat, tries: Nat) -> Maybe[StrictLater[rows, again]]:
    match find_strict(rows, width):
        case Just(found):
            return Just(Pair(0, found))
        case Nothing():
            match tries:
                case 0:
                    return Nothing()
                case _:
                    match find_repeat(compose(rows, again), again, width, tries - 1):
                        case Just(Pair(times, found)):
                            return Just(Pair(suc(times), found))
                        case Nothing():
                            return Nothing()


def rests(width: Nat, p: Path) -> Maybe[Rests[p]]:
    match same_number(p.caller, p.callee):
        case No(apart):
            return Just(Leaves(apart))
        case Yes(_):
            match find_repeat(p.rows, p.rows, width, width):
                case Just(Pair(times, Pair(i, strict))):
                    return Just(Shrinks(times, i, strict))
                case Nothing():
                    return Nothing()


class Terminates[calls: List[Path]](Data):
    """The calls, with every path that ends in one of them, pass the size-change check."""


@dataclass(frozen=True)
class IsClosed[calls: List[Path]](Terminates[calls]):
    paths: List[Path]
    listed: Every[lambda c: In[c, paths], calls]
    closed: Every[lambda p: Every[lambda c: Continues[paths, p, c], calls], paths]
    rests: Every[lambda p: Rests[p], paths]


def terminates(width: Nat, calls: List[Path], paths: List[Path]) -> Maybe[Terminates[calls]]:
    match every(lambda c: find(c, paths), calls):
        case Just(listed):
            match every(lambda p: rests(width, p), paths):
                case Just(rest):
                    match every(lambda p: every(lambda c: continues(paths, p, c), calls), paths):
                        case Just(closed):
                            return Just(IsClosed(paths, listed, closed, rest))
                        case Nothing():
                            return Nothing()
                case Nothing():
                    return Nothing()
        case Nothing():
            return Nothing()


def no_endless_run[V: Type](
    Less: Fn[V, V, Type], then: Trans[V, Less], founded: Pi[V, lambda v: Acc[V, Less, v]], calls: List[Path], ok: Terminates[calls], x: State[V],
) -> Acc[State[V], Led[V, Less, calls], x]:
    """If the calls pass the check, no run of them goes on for ever, whatever the values are."""
    match ok:
        case IsClosed(paths, listed, closed, rest):
            return paths_end(
                Less, then, calls, paths, lambda p: lambda i: lambda c: lambda j: holds_at(c, j, holds_at(p, i, closed)),
                lambda c: lambda i: holds_at(c, i, listed), lambda p: lambda i: lambda y: path_rests(Less, then, founded, p, holds_at(p, i, rest), y), x,
            )
