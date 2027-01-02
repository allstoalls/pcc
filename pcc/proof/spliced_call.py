"""A call that is replaced by the body of what it calls does the same.

ir/optimization/inline.py puts the instructions of a function in the place of a
call of it. Every name of the body gets a new one, each parameter becomes what
the call passes, and what a return gives becomes the result of the call: a PHI
of all returns (``joined``), or for a body of one block the value itself under
its own name (``outer``).

The program before has two frames, one for the caller and one for the call, and
each has its own names (``two``). The program after has one (``spliced``, run by
``one``). An instruction reads names and may give one a value; which value, and
which way it goes, the world says (``tells``, ``goes``), and the world knows
only what was read so far. So nothing is assumed of what an instruction does to
memory. ``same_call``: after any number of steps both are at the same
instruction, and every instruction until then read the same values.

What has to be true of the names is ``Renames``, for the caller and for the
body, and ``Frame`` between them. It is the SSA form of both functions, with
names for the body that the caller does not have.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_of_eq, nat_eq_refl, nat_eq_true
from pcc.proof.collection import clash, or_left, or_right
from pcc.proof.loops import known
from pcc.proof.prelude import And, Both, Empty, Eq, Inl, Inr, Or, Refl, absurd, cong, cong2, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Implicit, Nat, Pi, Type, impossible, rewrite
from pcc.proof.slot_values import Has, Held, Nothing, among


# -- the programs -----------------------------------------------------------------------

class Item(Data):
    """An instruction."""


@dataclass(frozen=True)
class Does(Item):
    """Any instruction but the next three. What it reads decides what it gives and where it goes."""
    reads: list[Nat]
    gives: Held


@dataclass(frozen=True)
class Goes(Item):
    """A branch without a condition."""


@dataclass(frozen=True)
class Stops(Item):
    """A return."""
    value: Held


@dataclass(frozen=True)
class Calls(Item):
    """The call that is replaced."""


class Moves(Data):
    """What the PHIs take on one way, all at once."""


@dataclass(frozen=True)
class Stay(Moves):
    pass


@dataclass(frozen=True)
class Put(Moves):
    name: Nat
    source: Nat
    rest: Moves


class Program[Q: Type](Data):
    """Positions are of any type ``Q``, and ways out of one are counted."""


@dataclass(frozen=True)
class Code[Q: Type](Program[Q]):
    item: Fn[Q, Item]
    next: Fn[Q, Nat, Q]
    moves: Fn[Q, Nat, Moves]


class Call[Q: Type, P: Type](Data):
    """How the caller calls."""


@dataclass(frozen=True)
class Site[Q: Type, P: Type](Call[Q, P]):
    """The caller's name for each parameter, its name for the result, and where both functions go on."""
    passes: Fn[Nat, Held]
    result: Held
    entry: P
    after: Q


# -- runs -----------------------------------------------------------------------------------

def chosen(here: Bool, new: Nat, old: Nat) -> Nat:
    match here:
        case True:
            return new
        case False:
            return old


def write(gives: Held, value: Nat, holds: Fn[Nat, Nat]) -> Fn[Nat, Nat]:
    match gives:
        case Nothing():
            return holds
        case Has(name):
            return lambda other: chosen(other == name, value, holds(other))


def taken(moves: Moves, holds: Fn[Nat, Nat], other: Nat) -> Nat:
    match moves:
        case Stay():
            return holds(other)
        case Put(name, source, rest):
            return chosen(other == name, holds(source), taken(rest, holds, other))


def values(names: list[Nat], holds: Fn[Nat, Nat]) -> list[Nat]:
    match names:
        case []:
            return []
        case [name, *rest]:
            return [holds(name), *values(rest, holds)]


class Run[Q: Type](Data):
    """Where a function is, what its names hold, and what every instruction read so far."""


@dataclass(frozen=True)
class State[Q: Type](Run[Q]):
    at: Q
    holds: Fn[Nat, Nat]
    seen: list[list[Nat]]


def acted[Q: Type](f: Program[Q], tells: Fn[list[list[Nat]], Nat], goes: Fn[list[list[Nat]], Nat], s: Run[Q], item: Item) -> Run[Q]:
    match item:
        case Does(reads, gives):
            seen: list[list[Nat]] = [values(reads, s.holds), *s.seen]
            way: Nat = goes(seen)
            given: Fn[Nat, Nat] = write(gives, tells(seen), s.holds)
            return State(f.next(s.at)(way), lambda other: taken(f.moves(s.at)(way), given, other), seen)
        case Goes():
            return State(f.next(s.at)(0), lambda other: taken(f.moves(s.at)(0), s.holds, other), s.seen)
        case Stops(_):
            return s
        case Calls():
            return s


def one[Q: Type](f: Program[Q], tells: Fn[list[list[Nat]], Nat], goes: Fn[list[list[Nat]], Nat], s: Run[Q], steps: Nat) -> Run[Q]:
    """A program with one frame after some steps."""
    match steps:
        case 0:
            return s
        case _:
            before: Run[Q] = one(f, tells, goes, s, steps - 1)
            return acted(f, tells, goes, before, f.item(before.at))


class Frames[Q: Type, P: Type](Data):
    """Where the program with a call is."""


@dataclass(frozen=True)
class Outside[Q: Type, P: Type](Frames[Q, P]):
    caller: Run[Q]


@dataclass(frozen=True)
class Inside[Q: Type, P: Type](Frames[Q, P]):
    callee: Run[P]
    waiting: Fn[Nat, Nat]


def passed(held: Held, stale: Nat, holds: Fn[Nat, Nat]) -> Nat:
    match held:
        case Nothing():
            return stale
        case Has(name):
            return holds(name)


def returned(result: Held, value: Held, inner: Fn[Nat, Nat], holds: Fn[Nat, Nat]) -> Fn[Nat, Nat]:
    match value:
        case Nothing():
            return holds
        case Has(name):
            return write(result, inner(name), holds)


def entered[Q: Type, P: Type](f: Program[Q], call: Call[Q, P], stale: Fn[Nat, Nat], tells: Fn[list[list[Nat]], Nat], goes: Fn[list[list[Nat]], Nat],
                              s: Run[Q], item: Item) -> Frames[Q, P]:
    """A step of the caller. The names of a call that have no value yet hold anything, ``stale``."""
    match item:
        case Calls():
            return Inside(State(call.entry, lambda name: passed(call.passes(name), stale(name), s.holds), s.seen), s.holds)
        case _:
            return Outside(acted(f, tells, goes, s, item))


def inside[Q: Type, P: Type](g: Program[P], call: Call[Q, P], tells: Fn[list[list[Nat]], Nat], goes: Fn[list[list[Nat]], Nat],
                             s: Run[P], waiting: Fn[Nat, Nat], item: Item) -> Frames[Q, P]:
    match item:
        case Stops(value):
            return Outside(State(call.after, returned(call.result, value, s.holds, waiting), s.seen))
        case _:
            return Inside(acted(g, tells, goes, s, item), waiting)


def further[Q: Type, P: Type](f: Program[Q], g: Program[P], call: Call[Q, P], stale: Fn[Nat, Nat], tells: Fn[list[list[Nat]], Nat], goes: Fn[list[list[Nat]], Nat],
                              frames: Frames[Q, P]) -> Frames[Q, P]:
    match frames:
        case Outside(s):
            return entered(f, call, stale, tells, goes, s, f.item(s.at))
        case Inside(s, waiting):
            return inside(g, call, tells, goes, s, waiting, g.item(s.at))


def two[Q: Type, P: Type](f: Program[Q], g: Program[P], call: Call[Q, P], stale: Fn[Nat, Nat], tells: Fn[list[list[Nat]], Nat], goes: Fn[list[list[Nat]], Nat],
                          s: Run[Q], steps: Nat) -> Frames[Q, P]:
    """The program with the call after some steps."""
    match steps:
        case 0:
            return Outside(s)
        case _:
            return further(f, g, call, stale, tells, goes, two(f, g, call, stale, tells, goes, s, steps - 1))


# -- the program after --------------------------------------------------------------------------

def renamed_all(names: list[Nat], new: Fn[Nat, Nat]) -> list[Nat]:
    match names:
        case []:
            return []
        case [name, *rest]:
            return [new(name), *renamed_all(rest, new)]


def renamed_held(held: Held, new: Fn[Nat, Nat]) -> Held:
    match held:
        case Nothing():
            return Nothing()
        case Has(name):
            return Has(new(name))


def renamed_moves(moves: Moves, new: Fn[Nat, Nat]) -> Moves:
    match moves:
        case Stay():
            return Stay()
        case Put(name, source, rest):
            return Put(new(name), new(source), renamed_moves(rest, new))


def outer_item(item: Item, outer: Fn[Nat, Nat]) -> Item:
    match item:
        case Does(reads, gives):
            return Does(renamed_all(reads, outer), renamed_held(gives, outer))
        case Goes():
            return Goes()
        case Stops(value):
            return Stops(renamed_held(value, outer))
        case Calls():
            return Goes()


def inner_item(item: Item, inner: Fn[Nat, Nat]) -> Item:
    match item:
        case Does(reads, gives):
            return Does(renamed_all(reads, inner), renamed_held(gives, inner))
        case Goes():
            return Goes()
        case Stops(_):
            return Goes()
        case Calls():
            return Calls()


def outer_next[Q: Type, P: Type](item: Item, entry: P, next: Q) -> Or[Q, P]:
    match item:
        case Calls():
            return Inr(entry)
        case _:
            return Inl(next)


def inner_next[Q: Type, P: Type](item: Item, after: Q, next: P) -> Or[Q, P]:
    match item:
        case Stops(_):
            return Inl(after)
        case _:
            return Inr(next)


def outer_moves(item: Item, outer: Fn[Nat, Nat], moves: Moves) -> Moves:
    match item:
        case Calls():
            return Stay()
        case _:
            return renamed_moves(moves, outer)


def joins(joined: Bool, result: Held, value: Held, inner: Fn[Nat, Nat]) -> Moves:
    """The entry of the new PHI for a return, if there is one."""
    match joined, result, value:
        case True, Has(name), Has(source):
            return Put(name, inner(source), Stay())
        case _, _, _:
            return Stay()


def inner_moves(joined: Bool, item: Item, result: Held, inner: Fn[Nat, Nat], moves: Moves) -> Moves:
    match item:
        case Stops(value):
            return joins(joined, result, value, inner)
        case _:
            return renamed_moves(moves, inner)


def item_at[Q: Type, P: Type](f: Program[Q], g: Program[P], outer: Fn[Nat, Nat], inner: Fn[Nat, Nat], n: Or[Q, P]) -> Item:
    match n:
        case Inl(q):
            return outer_item(f.item(q), outer)
        case Inr(p):
            return inner_item(g.item(p), inner)


def next_at[Q: Type, P: Type](f: Program[Q], g: Program[P], call: Call[Q, P], n: Or[Q, P], way: Nat) -> Or[Q, P]:
    match n:
        case Inl(q):
            return outer_next(f.item(q), call.entry, f.next(q)(way))
        case Inr(p):
            return inner_next(g.item(p), call.after, g.next(p)(way))


def moves_at[Q: Type, P: Type](f: Program[Q], g: Program[P], call: Call[Q, P], joined: Bool, outer: Fn[Nat, Nat], inner: Fn[Nat, Nat], n: Or[Q, P], way: Nat) -> Moves:
    match n:
        case Inl(q):
            return outer_moves(f.item(q), outer, f.moves(q)(way))
        case Inr(p):
            return inner_moves(joined, g.item(p), call.result, inner, g.moves(p)(way))


def spliced[Q: Type, P: Type](f: Program[Q], g: Program[P], call: Call[Q, P], joined: Bool, outer: Fn[Nat, Nat], inner: Fn[Nat, Nat]) -> Program[Or[Q, P]]:
    return Code(lambda n: item_at(f, g, outer, inner, n), lambda n: lambda way: next_at(f, g, call, n, way),
                lambda n: lambda way: moves_at(f, g, call, joined, outer, inner, n, way))


# -- what has to be true of the names -------------------------------------------------------------

def optional(held: Held) -> list[Nat]:
    match held:
        case Nothing():
            return []
        case Has(name):
            return [name]


def read_by(item: Item) -> list[Nat]:
    match item:
        case Does(reads, _):
            return reads
        case Stops(value):
            return optional(value)
        case _:
            return []


def given_by(item: Item) -> list[Nat]:
    match item:
        case Does(_, gives):
            return optional(gives)
        case _:
            return []


def targets(moves: Moves) -> list[Nat]:
    match moves:
        case Stay():
            return []
        case Put(name, _, rest):
            return [name, *targets(rest)]


def sources(moves: Moves) -> list[Nat]:
    match moves:
        case Stay():
            return []
        case Put(_, source, rest):
            return [source, *sources(rest)]


class Renames[Q: Type, f: Program[Q], new: Fn[Nat, Nat], held: Fn[Q, Nat, Bool]](Data):
    """The names of a function may be replaced by ``new``.

    ``held(q)(n)`` says that ``n`` has its value wherever a run is at ``q``, which in SSA form is where
    the instruction of ``n`` dominates ``q``. Then ``n`` was given it on the way, and an instruction or a
    PHI that gives another name a value does not give it to what stands for ``n``. A position with the
    call that is replaced leads to itself."""


@dataclass(frozen=True)
class InOrder[Q: Type, f: Program[Q], new: Fn[Nat, Nat], held: Fn[Q, Nat, Bool]](Renames[Q, f, new, held]):
    reads_held: Pi[Q, lambda q: Pi[Nat, lambda n: Fn[Eq[among(n, read_by(f.item(q))), True], Eq[held(q)(n), True]]]]
    sources_held: Pi[Q, lambda q: Pi[Nat, lambda way: Pi[Nat, lambda n: Fn[
        Eq[among(n, sources(f.moves(q)(way))), True], Eq[held(q)(n) or among(n, given_by(f.item(q))), True]]]]]
    given: Pi[Q, lambda q: Pi[Nat, lambda way: Pi[Nat, lambda n: Fn[
        Eq[held(f.next(q)(way))(n), True], Eq[(held(q)(n) or among(n, given_by(f.item(q)))) or among(n, targets(f.moves(q)(way))), True]]]]]
    gives_apart: Pi[Q, lambda q: Pi[Nat, lambda n: Pi[Nat, lambda y: Fn[
        Eq[held(q)(n), True], Eq[among(y, given_by(f.item(q))), True], Eq[new(n) == new(y), False]]]]]
    joins_apart: Pi[Q, lambda q: Pi[Nat, lambda way: Pi[Nat, lambda n: Pi[Nat, lambda y: Fn[
        Eq[held(f.next(q)(way))(n), True], Eq[among(y, targets(f.moves(q)(way))), True], Eq[new(n) == new(y), True], Eq[n == y, True]]]]]]


def Like(new: Fn[Nat, Nat], known_names: Fn[Nat, Bool], holds: Fn[Nat, Nat], merged: Fn[Nat, Nat]) -> Type:
    """Each known name has its value under its new name."""
    return Pi[Nat, lambda n: Fn[Eq[known_names(n), True], Eq[merged(new(n)), holds(n)]]]


# -- small things about yes and no ------------------------------------------------------------------

def untrue(e: Eq[False, True]) -> Empty:
    return impossible(e)


def only_left(a: Bool, yes: Eq[a or False, True]) -> Eq[a, True]:
    match a:
        case True:
            return Refl()
        case False:
            return impossible(yes)


def turned(n: Nat, y: Nat, no: Eq[n == y, False]) -> Eq[y == n, False]:
    match known(y == n):
        case Inl(e):
            return absurd(clash(n == y, nat_eq_of_eq(n, y, sym(nat_eq_true(y, n, e))), no))
        case Inr(e):
            return e


def without(a: Bool, y: Nat, n: Nat, rest: Bool, no: Eq[n == y, False], yes: Eq[a or (y == n or rest), True]) -> Eq[a or rest, True]:
    return trans(sym(cong(lambda b: a or (b or rest), turned(n, y, no))), yes)


def differs(n: Nat, y: Nat, new: Fn[Nat, Nat], no: Eq[n == y, False], other: Fn[Eq[new(n) == new(y), True], Eq[n == y, True]]) -> Eq[new(n) == new(y), False]:
    match known(new(n) == new(y)):
        case Inl(e):
            return absurd(clash(n == y, other(e), no))
        case Inr(e):
            return e


# -- one step of either function -------------------------------------------------------------------

def values_same(names: list[Nat], new: Fn[Nat, Nat], known_names: Fn[Nat, Bool], holds: Fn[Nat, Nat], merged: Fn[Nat, Nat], like: Like(new, known_names, holds, merged),
                all_known: Pi[Nat, lambda n: Fn[Eq[among(n, names), True], Eq[known_names(n), True]]]) -> Eq[values(renamed_all(names, new), merged), values(names, holds)]:
    match names:
        case []:
            return Refl()
        case [name, *rest]:
            return cong2(lambda x: lambda more: [x, *more],
                         like(name)(all_known(name)(or_left(name == name, among(name, rest), nat_eq_refl(name)))),
                         values_same(rest, new, known_names, holds, merged, like, lambda n: lambda there: all_known(n)(or_right(name == n, among(n, rest), there))))


def written_same(y: Nat, value: Nat, new: Fn[Nat, Nat], known_names: Fn[Nat, Bool], holds: Fn[Nat, Nat], merged: Fn[Nat, Nat], like: Like(new, known_names, holds, merged),
                 other: Pi[Nat, lambda n: Pi[Nat, lambda z: Fn[Eq[known_names(n), True], Eq[among(z, [y]), True], Eq[new(n) == new(z), False]]]],
                 n: Nat, yes: Eq[known_names(n) or among(n, [y]), True], here: Bool, at: Eq[n == y, here]) -> Eq[
    chosen(new(n) == new(y), value, merged(new(n))), chosen(here, value, holds(n)),
]:
    match here:
        case True:
            alike: Eq[new(n) == new(y), True] = nat_eq_of_eq(new(n), new(y), cong(lambda x: new(x), nat_eq_true(n, y, at)))
            return rewrite(alike, Refl())
        case False:
            there = only_left(known_names(n), without(known_names(n), y, n, False, at, yes))
            return rewrite(other(n)(y)(there)(or_left(y == y, False, nat_eq_refl(y))), like(n)(there))


def write_same(gives: Held, value: Nat, new: Fn[Nat, Nat], known_names: Fn[Nat, Bool], holds: Fn[Nat, Nat], merged: Fn[Nat, Nat], like: Like(new, known_names, holds, merged),
               other: Pi[Nat, lambda n: Pi[Nat, lambda y: Fn[Eq[known_names(n), True], Eq[among(y, optional(gives)), True], Eq[new(n) == new(y), False]]]]) -> Like(
    new, lambda n: known_names(n) or among(n, optional(gives)), write(gives, value, holds), write(renamed_held(gives, new), value, merged)):
    match gives:
        case Nothing():
            return lambda n: lambda yes: like(n)(only_left(known_names(n), yes))
        case Has(y):
            return lambda n: lambda yes: written_same(y, value, new, known_names, holds, merged, like, other, n, yes, n == y, Refl())


def taken_same(moves: Moves, new: Fn[Nat, Nat], known_names: Fn[Nat, Bool], holds: Fn[Nat, Nat], merged: Fn[Nat, Nat], like: Like(new, known_names, holds, merged), n: Nat,
               from_known: Pi[Nat, lambda x: Fn[Eq[among(x, sources(moves)), True], Eq[known_names(x), True]]],
               other: Pi[Nat, lambda y: Fn[Eq[among(y, targets(moves)), True], Eq[new(n) == new(y), True], Eq[n == y, True]]],
               there: Eq[known_names(n) or among(n, targets(moves)), True]) -> Eq[taken(renamed_moves(moves, new), merged, new(n)), taken(moves, holds, n)]:
    match moves:
        case Stay():
            return like(n)(only_left(known_names(n), there))
        case Put(y, source, rest):
            return put_same(y, source, rest, new, known_names, holds, merged, like, n, from_known, other, there, n == y, Refl())


def put_same(y: Nat, source: Nat, rest: Moves, new: Fn[Nat, Nat], known_names: Fn[Nat, Bool], holds: Fn[Nat, Nat], merged: Fn[Nat, Nat], like: Like(new, known_names, holds, merged), n: Nat,
             from_known: Pi[Nat, lambda x: Fn[Eq[among(x, [source, *sources(rest)]), True], Eq[known_names(x), True]]],
             other: Pi[Nat, lambda z: Fn[Eq[among(z, [y, *targets(rest)]), True], Eq[new(n) == new(z), True], Eq[n == z, True]]],
             there: Eq[known_names(n) or among(n, [y, *targets(rest)]), True], here: Bool, at: Eq[n == y, here]) -> Eq[
    chosen(new(n) == new(y), merged(new(source)), taken(renamed_moves(rest, new), merged, new(n))), chosen(here, holds(source), taken(rest, holds, n)),
]:
    match here:
        case True:
            alike: Eq[new(n) == new(y), True] = nat_eq_of_eq(new(n), new(y), cong(lambda x: new(x), nat_eq_true(n, y, at)))
            return rewrite(alike, like(source)(from_known(source)(or_left(source == source, among(source, sources(rest)), nat_eq_refl(source)))))
        case False:
            apart: Eq[new(n) == new(y), False] = differs(n, y, new, at, other(y)(or_left(y == y, among(y, targets(rest)), nat_eq_refl(y))))
            return rewrite(apart, taken_same(
                rest, new, known_names, holds, merged, like, n, lambda x: lambda e: from_known(x)(or_right(source == x, among(x, sources(rest)), e)),
                lambda z: lambda e: other(z)(or_right(y == z, among(z, targets(rest)), e)), without(known_names(n), y, n, among(n, targets(rest)), at, there)))


def frame_written(gives: Held, value: Nat, inner: Fn[Nat, Nat], merged: Fn[Nat, Nat], place: Nat,
                  other: Pi[Nat, lambda y: Fn[Eq[among(y, optional(gives)), True], Eq[place == inner(y), False]]]) -> Eq[
    write(renamed_held(gives, inner), value, merged)(place), merged(place),
]:
    """An instruction of the body writes to none of the caller's names."""
    match gives:
        case Nothing():
            return Refl()
        case Has(y):
            return rewrite(other(y)(or_left(y == y, False, nat_eq_refl(y))), Refl())


def frame_taken(moves: Moves, inner: Fn[Nat, Nat], merged: Fn[Nat, Nat], place: Nat,
                other: Pi[Nat, lambda y: Fn[Eq[among(y, targets(moves)), True], Eq[place == inner(y), False]]]) -> Eq[
    taken(renamed_moves(moves, inner), merged, place), merged(place),
]:
    match moves:
        case Stay():
            return Refl()
        case Put(y, _, rest):
            return rewrite(other(y)(or_left(y == y, among(y, targets(rest)), nat_eq_refl(y))),
                           frame_taken(rest, inner, merged, place, lambda z: lambda e: other(z)(or_right(y == z, among(z, targets(rest)), e))))


# -- between the caller and the body --------------------------------------------------------------------

class Passes[argument: Held, place: Nat, outer: Fn[Nat, Nat], known_names: Fn[Nat, Bool]](Data):
    """A parameter stands for what the call passes."""


@dataclass(frozen=True)
class PassedAs[name: Nat, place: Nat, outer: Fn[Nat, Nat], known_names: Fn[Nat, Bool]](Passes[Has(name), place, outer, known_names]):
    there: Eq[known_names(name), True]
    own: Eq[outer(name), place]


def brings(value: Held, result: Held, n: Nat) -> Bool:
    match value:
        case Nothing():
            return False
        case Has(_):
            return among(n, optional(result))


class Result[joined: Bool, place: Nat, r: Nat, outer: Fn[Nat, Nat], kept: Fn[Nat, Bool]](Data):
    """The result of the call is a new PHI under its own name, or it is the returned value."""


@dataclass(frozen=True)
class ByPhi[place: Nat, r: Nat, outer: Fn[Nat, Nat], kept: Fn[Nat, Bool]](Result[True, place, r, outer, kept]):
    own: Eq[outer(r), r]
    others: Pi[Nat, lambda n: Fn[Eq[kept(n), True], Eq[outer(n) == r, False]]]


@dataclass(frozen=True)
class AsItself[place: Nat, r: Nat, outer: Fn[Nat, Nat], kept: Fn[Nat, Bool]](Result[False, place, r, outer, kept]):
    own: Eq[outer(r), place]


class Frame[Q: Type, P: Type, f: Program[Q], g: Program[P], call: Call[Q, P], joined: Bool, outer: Fn[Nat, Nat], inner: Fn[Nat, Nat],
            held: Fn[Q, Nat, Bool], have: Fn[P, Nat, Bool], kept: Fn[Nat, Bool]](Data):
    """``kept`` are the names of the caller that have a value at the call and that it reads later. The body
    writes to none of the places that stand for them."""


@dataclass(frozen=True)
class Apart[Q: Type, P: Type, f: Program[Q], g: Program[P], call: Call[Q, P], joined: Bool, outer: Fn[Nat, Nat], inner: Fn[Nat, Nat],
            held: Fn[Q, Nat, Bool], have: Fn[P, Nat, Bool], kept: Fn[Nat, Bool]](Frame[Q, P, f, g, call, joined, outer, inner, held, have, kept]):
    parameters: Pi[Q, lambda q: Pi[Nat, lambda x: Fn[Eq[f.item(q), Calls()], Eq[have(call.entry)(x), True], Passes[call.passes(x), inner(x), outer, held(q)]]]]
    at_call: Pi[Q, lambda q: Pi[Nat, lambda n: Fn[Eq[f.item(q), Calls()], Eq[kept(n), True], Eq[held(q)(n), True]]]]
    gives_apart: Pi[P, lambda p: Pi[Nat, lambda n: Pi[Nat, lambda y: Fn[
        Eq[kept(n), True], Eq[among(y, given_by(g.item(p))), True], Eq[outer(n) == inner(y), False]]]]]
    joins_apart: Pi[P, lambda p: Pi[Nat, lambda way: Pi[Nat, lambda n: Pi[Nat, lambda y: Fn[
        Eq[kept(n), True], Eq[among(y, targets(g.moves(p)(way))), True], Eq[outer(n) == inner(y), False]]]]]]
    afterwards: Pi[P, lambda p: Pi[Held, lambda value: Pi[Nat, lambda n: Fn[
        Eq[g.item(p), Stops(value)], Eq[held(call.after)(n), True], Eq[kept(n) or brings(value, call.result, n), True]]]]]
    results: Pi[P, lambda p: Pi[Nat, lambda v: Pi[Nat, lambda r: Fn[
        Eq[g.item(p), Stops(Has(v))], Eq[call.result, Has(r)], Result[joined, inner(v), r, outer, kept]]]]]


class Alike[Q: Type, P: Type, outer: Fn[Nat, Nat], inner: Fn[Nat, Nat], held: Fn[Q, Nat, Bool], have: Fn[P, Nat, Bool], kept: Fn[Nat, Bool],
            before: Frames[Q, P], after: Run[Or[Q, P]]](Data):
    """Both programs are at the same instruction, and every instruction until then read the same values."""


@dataclass(frozen=True)
class InCaller[Q: Type, P: Type, outer: Fn[Nat, Nat], inner: Fn[Nat, Nat], held: Fn[Q, Nat, Bool], have: Fn[P, Nat, Bool], kept: Fn[Nat, Bool],
               q: Q, holds: Fn[Nat, Nat], merged: Fn[Nat, Nat], seen: list[list[Nat]]](
        Alike[Q, P, outer, inner, held, have, kept, Outside(State(q, holds, seen)), State(Inl(q), merged, seen)]):
    like: Like(outer, held(q), holds, merged)


@dataclass(frozen=True)
class InBody[Q: Type, P: Type, outer: Fn[Nat, Nat], inner: Fn[Nat, Nat], held: Fn[Q, Nat, Bool], have: Fn[P, Nat, Bool], kept: Fn[Nat, Bool],
             p: P, local: Fn[Nat, Nat], holds: Fn[Nat, Nat], merged: Fn[Nat, Nat], seen: list[list[Nat]]](
        Alike[Q, P, outer, inner, held, have, kept, Inside(State(p, local, seen), holds), State(Inr(p), merged, seen)]):
    like: Like(inner, have(p), local, merged)
    waiting: Like(outer, kept, holds, merged)


# -- a step of both programs ------------------------------------------------------------------------------

def step_like[Q: Type](f: Program[Q], new: Fn[Nat, Nat], held: Fn[Q, Nat, Bool], ok: Renames[Q, f, new, held], q: Q, holds: Fn[Nat, Nat], merged: Fn[Nat, Nat],
                       like: Like(new, held(q), holds, merged), gives: Held, at: Eq[given_by(f.item(q)), optional(gives)], value: Nat, way: Nat) -> Like(
    new, held(f.next(q)(way)), lambda n: taken(f.moves(q)(way), write(gives, value, holds), n),
    lambda n: taken(renamed_moves(f.moves(q)(way), new), write(renamed_held(gives, new), value, merged), n)):
    """An instruction and the PHIs behind it give the same values to the same names."""
    now: Fn[Nat, Bool] = lambda n: held(q)(n) or among(n, optional(gives))
    written: Like(new, now, write(gives, value, holds), write(renamed_held(gives, new), value, merged)) = write_same(
        gives, value, new, held(q), holds, merged, like,
        lambda n: lambda y: lambda there: lambda e: ok.gives_apart(q)(n)(y)(there)(trans(cong(lambda names: among(y, names), at), e)))
    return lambda n: lambda there: taken_same(
        f.moves(q)(way), new, now, write(gives, value, holds), write(renamed_held(gives, new), value, merged), written, n,
        lambda x: lambda e: trans(sym(cong(lambda names: held(q)(x) or among(x, names), at)), ok.sources_held(q)(way)(x)(e)),
        lambda y: lambda e: lambda same: ok.joins_apart(q)(way)(n)(y)(there)(e)(same),
        trans(sym(cong(lambda names: (held(q)(n) or among(n, names)) or among(n, targets(f.moves(q)(way))), at)), ok.given(q)(way)(n)(there)))


def passed_same(argument: Held, place: Nat, outer: Fn[Nat, Nat], known_names: Fn[Nat, Bool], holds: Fn[Nat, Nat], merged: Fn[Nat, Nat], stale: Nat,
                like: Like(outer, known_names, holds, merged), passes: Passes[argument, place, outer, known_names]) -> Eq[merged(place), passed(argument, stale, holds)]:
    match argument:
        case Nothing():
            return impossible(passes)
        case Has(name):
            match passes:
                case PassedAs(there, own):
                    return trans(sym(cong(lambda z: merged(z), own)), like(name)(there))


def caller_step[Q: Type, P: Type](f: Program[Q], g: Program[P], call: Call[Q, P], joined: Bool, outer: Fn[Nat, Nat], inner: Fn[Nat, Nat],
                                  held: Fn[Q, Nat, Bool], have: Fn[P, Nat, Bool], kept: Fn[Nat, Bool],
                                  ok: Renames[Q, f, outer, held], frame: Frame[Q, P, f, g, call, joined, outer, inner, held, have, kept],
                                  stale: Fn[Nat, Nat], tells: Fn[list[list[Nat]], Nat], goes: Fn[list[list[Nat]], Nat],
                                  q: Q, holds: Fn[Nat, Nat], merged: Fn[Nat, Nat], seen: list[list[Nat]], like: Like(outer, held(q), holds, merged),
                                  item: Item, at: Eq[f.item(q), item]) -> Alike[
    Q, P, outer, inner, held, have, kept, entered(f, call, stale, tells, goes, State(q, holds, seen), item),
    acted(spliced(f, g, call, joined, outer, inner), tells, goes, State(Inl(q), merged, seen), outer_item(item, outer)),
]:
    match item:
        case Does(reads, gives):
            same_reads = values_same(reads, outer, held(q), holds, merged, like,
                                     lambda n: lambda e: ok.reads_held(q)(n)(trans(cong(lambda i: among(n, read_by(i)), at), e)))
            return rewrite(at, rewrite(same_reads, InCaller(step_like(
                f, outer, held, ok, q, holds, merged, like, gives, cong(lambda i: given_by(i), at),
                tells([values(reads, holds), *seen]), goes([values(reads, holds), *seen])))))
        case Goes():
            return rewrite(at, InCaller(step_like(f, outer, held, ok, q, holds, merged, like, Nothing(), cong(lambda i: given_by(i), at), 0, 0)))
        case Stops(_):
            return InCaller(like)
        case Calls():
            return rewrite(at, InBody(
                lambda x: lambda e: passed_same(call.passes(x), inner(x), outer, held(q), holds, merged, stale(x), like, frame.parameters(q)(x)(at)(e)),
                lambda n: lambda e: like(n)(frame.at_call(q)(n)(at)(e))))


def waiting_still(moves: Moves, gives: Held, value: Nat, inner: Fn[Nat, Nat], outer: Fn[Nat, Nat], kept: Fn[Nat, Bool], holds: Fn[Nat, Nat], merged: Fn[Nat, Nat],
                  waiting: Like(outer, kept, holds, merged),
                  written: Pi[Nat, lambda n: Pi[Nat, lambda y: Fn[Eq[kept(n), True], Eq[among(y, optional(gives)), True], Eq[outer(n) == inner(y), False]]]],
                  joined_to: Pi[Nat, lambda n: Pi[Nat, lambda y: Fn[Eq[kept(n), True], Eq[among(y, targets(moves)), True], Eq[outer(n) == inner(y), False]]]]) -> Like(
    outer, kept, holds, lambda n: taken(renamed_moves(moves, inner), write(renamed_held(gives, inner), value, merged), n)):
    """What the caller keeps is where it was after a step of the body."""
    return lambda n: lambda e: trans(
        frame_taken(moves, inner, write(renamed_held(gives, inner), value, merged), outer(n), lambda y: joined_to(n)(y)(e)),
        trans(frame_written(gives, value, inner, merged, outer(n), lambda y: written(n)(y)(e)), waiting(n)(e)))


def named_result(r: Nat, n: Nat, kept: Bool, no: Eq[n == r, False], e: Eq[kept or among(n, [r]), True]) -> Eq[kept, True]:
    return only_left(kept, without(kept, r, n, False, no, e))


def result_same(joined: Bool, r: Nat, v: Nat, n: Nat, outer: Fn[Nat, Nat], inner: Fn[Nat, Nat], kept: Fn[Nat, Bool], local: Fn[Nat, Nat], holds: Fn[Nat, Nat], merged: Fn[Nat, Nat],
                there: Eq[merged(inner(v)), local(v)], waiting: Like(outer, kept, holds, merged), result: Result[joined, inner(v), r, outer, kept],
                e: Eq[kept(n) or among(n, [r]), True], here: Bool, at: Eq[n == r, here]) -> Eq[
    taken(joins(joined, Has(r), Has(v), inner), merged, outer(n)), chosen(here, local(v), holds(n)),
]:
    match here, joined:
        case True, True:
            match result:
                case ByPhi(own, _):
                    is_r: Eq[outer(n) == r, True] = nat_eq_of_eq(outer(n), r, trans(cong(lambda x: outer(x), nat_eq_true(n, r, at)), own))
                    return rewrite(is_r, there)
        case True, False:
            match result:
                case AsItself(own):
                    return trans(cong(lambda x: merged(outer(x)), nat_eq_true(n, r, at)), trans(cong(lambda x: merged(x), own), there))
        case False, True:
            match result:
                case ByPhi(_, others):
                    stays = named_result(r, n, kept(n), at, e)
                    return rewrite(others(n)(stays), waiting(n)(stays))
        case False, False:
            return waiting(n)(named_result(r, n, kept(n), at, e))


def nothing_joined(joined: Bool, result: Held, inner: Fn[Nat, Nat], merged: Fn[Nat, Nat], place: Nat) -> Eq[taken(joins(joined, result, Nothing(), inner), merged, place), merged(place)]:
    match joined, result:
        case True, Has(_):
            return Refl()
        case True, Nothing():
            return Refl()
        case False, _:
            return Refl()


def nowhere_joined(joined: Bool, value: Held, inner: Fn[Nat, Nat], merged: Fn[Nat, Nat], place: Nat) -> Eq[taken(joins(joined, Nothing(), value, inner), merged, place), merged(place)]:
    match joined:
        case True:
            return Refl()
        case False:
            return Refl()


def body_returns[Q: Type, P: Type](f: Program[Q], g: Program[P], call: Call[Q, P], joined: Bool, outer: Fn[Nat, Nat], inner: Fn[Nat, Nat],
                                   held: Fn[Q, Nat, Bool], have: Fn[P, Nat, Bool], kept: Fn[Nat, Bool],
                                   frame: Frame[Q, P, f, g, call, joined, outer, inner, held, have, kept],
                                   p: P, local: Fn[Nat, Nat], holds: Fn[Nat, Nat], merged: Fn[Nat, Nat], waiting: Like(outer, kept, holds, merged),
                                   value: Held, at: Eq[g.item(p), Stops(value)], there: Pi[Nat, lambda v: Fn[Eq[value, Has(v)], Eq[merged(inner(v)), local(v)]]],
                                   result: Held, is_result: Eq[call.result, result]) -> Like(
    outer, held(call.after), returned(result, value, local, holds), lambda n: taken(joins(joined, result, value, inner), merged, n)):
    match value, result:
        case Nothing(), _:
            return lambda n: lambda e: trans(nothing_joined(joined, result, inner, merged, outer(n)),
                                             waiting(n)(only_left(kept(n), frame.afterwards(p)(Nothing())(n)(at)(e))))
        case Has(v), Nothing():
            return lambda n: lambda e: trans(nowhere_joined(joined, Has(v), inner, merged, outer(n)), waiting(n)(only_left(
                kept(n), trans(sym(cong(lambda r: kept(n) or brings(Has(v), r, n), is_result)), frame.afterwards(p)(Has(v))(n)(at)(e)))))
        case Has(v), Has(r):
            return lambda n: lambda e: result_same(
                joined, r, v, n, outer, inner, kept, local, holds, merged, there(v)(Refl()), waiting, frame.results(p)(v)(r)(at)(is_result),
                trans(sym(cong(lambda s: kept(n) or brings(Has(v), s, n), is_result)), frame.afterwards(p)(Has(v))(n)(at)(e)), n == r, Refl())


def body_step[Q: Type, P: Type](f: Program[Q], g: Program[P], call: Call[Q, P], joined: Bool, outer: Fn[Nat, Nat], inner: Fn[Nat, Nat],
                                held: Fn[Q, Nat, Bool], have: Fn[P, Nat, Bool], kept: Fn[Nat, Bool],
                                ok: Renames[P, g, inner, have], frame: Frame[Q, P, f, g, call, joined, outer, inner, held, have, kept],
                                tells: Fn[list[list[Nat]], Nat], goes: Fn[list[list[Nat]], Nat],
                                p: P, local: Fn[Nat, Nat], holds: Fn[Nat, Nat], merged: Fn[Nat, Nat], seen: list[list[Nat]],
                                like: Like(inner, have(p), local, merged), waiting: Like(outer, kept, holds, merged), item: Item, at: Eq[g.item(p), item]) -> Alike[
    Q, P, outer, inner, held, have, kept, inside(g, call, tells, goes, State(p, local, seen), holds, item),
    acted(spliced(f, g, call, joined, outer, inner), tells, goes, State(Inr(p), merged, seen), inner_item(item, inner)),
]:
    match item:
        case Does(reads, gives):
            same_reads = values_same(reads, inner, have(p), local, merged, like,
                                     lambda n: lambda e: ok.reads_held(p)(n)(trans(cong(lambda i: among(n, read_by(i)), at), e)))
            now: list[list[Nat]] = [values(reads, local), *seen]
            return rewrite(at, rewrite(same_reads, InBody(
                step_like(g, inner, have, ok, p, local, merged, like, gives, cong(lambda i: given_by(i), at), tells(now), goes(now)),
                waiting_still(g.moves(p)(goes(now)), gives, tells(now), inner, outer, kept, holds, merged, waiting,
                              lambda n: lambda y: lambda k: lambda e: frame.gives_apart(p)(n)(y)(k)(trans(cong(lambda i: among(y, given_by(i)), at), e)),
                              frame.joins_apart(p)(goes(now))))))
        case Goes():
            return rewrite(at, InBody(
                step_like(g, inner, have, ok, p, local, merged, like, Nothing(), cong(lambda i: given_by(i), at), 0, 0),
                waiting_still(g.moves(p)(0), Nothing(), 0, inner, outer, kept, holds, merged, waiting,
                              lambda n: lambda y: lambda k: lambda e: absurd(untrue(e)), frame.joins_apart(p)(0))))
        case Calls():
            return InBody(like, waiting)
        case Stops(value):
            return rewrite(at, InCaller(body_returns(
                f, g, call, joined, outer, inner, held, have, kept, frame, p, local, holds, merged, waiting, value, at,
                lambda v: lambda is_v: like(v)(ok.reads_held(p)(v)(trans(cong(lambda i: among(v, read_by(i)), at),
                    trans(cong(lambda w: among(v, optional(w)), is_v), or_left(v == v, False, nat_eq_refl(v)))))),
                call.result, Refl())))


def either_step[Q: Type, P: Type](f: Program[Q], g: Program[P], call: Call[Q, P], joined: Bool, outer: Fn[Nat, Nat], inner: Fn[Nat, Nat],
                                  held: Fn[Q, Nat, Bool], have: Fn[P, Nat, Bool], kept: Fn[Nat, Bool],
                                  caller: Renames[Q, f, outer, held], body: Renames[P, g, inner, have], frame: Frame[Q, P, f, g, call, joined, outer, inner, held, have, kept],
                                  stale: Fn[Nat, Nat], tells: Fn[list[list[Nat]], Nat], goes: Fn[list[list[Nat]], Nat],
                                  before: Frames[Q, P], after: Run[Or[Q, P]], alike: Alike[Q, P, outer, inner, held, have, kept, before, after]) -> Alike[
    Q, P, outer, inner, held, have, kept, further(f, g, call, stale, tells, goes, before),
    acted(spliced(f, g, call, joined, outer, inner), tells, goes, after, item_at(f, g, outer, inner, after.at)),
]:
    match before, after:
        case Outside(State(q, holds, seen)), State(Inl(_), merged, _):
            match alike:
                case InCaller(like):
                    return caller_step(f, g, call, joined, outer, inner, held, have, kept, caller, frame, stale, tells, goes, q, holds, merged, seen, like, f.item(q), Refl())
        case Inside(State(p, local, seen), holds), State(Inr(_), merged, _):
            match alike:
                case InBody(like, waiting):
                    return body_step(f, g, call, joined, outer, inner, held, have, kept, body, frame, tells, goes, p, local, holds, merged, seen, like, waiting, g.item(p), Refl())
        case Outside(State(_, _, _)), State(Inr(_), _, _):
            return impossible(alike)
        case Inside(State(_, _, _), _), State(Inl(_), _, _):
            return impossible(alike)


def same_steps[Q: Type, P: Type](f: Program[Q], g: Program[P], call: Call[Q, P], joined: Bool, outer: Fn[Nat, Nat], inner: Fn[Nat, Nat],
                                 held: Fn[Q, Nat, Bool], have: Fn[P, Nat, Bool], kept: Fn[Nat, Bool],
                                 caller: Renames[Q, f, outer, held], body: Renames[P, g, inner, have], frame: Frame[Q, P, f, g, call, joined, outer, inner, held, have, kept],
                                 stale: Fn[Nat, Nat], tells: Fn[list[list[Nat]], Nat], goes: Fn[list[list[Nat]], Nat],
                                 start: Q, holds: Fn[Nat, Nat], merged: Fn[Nat, Nat], like: Like(outer, held(start), holds, merged), steps: Nat) -> Alike[
    Q, P, outer, inner, held, have, kept, two(f, g, call, stale, tells, goes, State(start, holds, []), steps),
    one(spliced(f, g, call, joined, outer, inner), tells, goes, State(Inl(start), merged, []), steps),
]:
    match steps:
        case 0:
            return InCaller(like)
        case _:
            return either_step(f, g, call, joined, outer, inner, held, have, kept, caller, body, frame, stale, tells, goes,
                               two(f, g, call, stale, tells, goes, State(start, holds, []), steps - 1),
                               one(spliced(f, g, call, joined, outer, inner), tells, goes, State(Inl(start), merged, []), steps - 1),
                               same_steps(f, g, call, joined, outer, inner, held, have, kept, caller, body, frame, stale, tells, goes, start, holds, merged, like, steps - 1))


def place[Q: Type, P: Type](frames: Frames[Q, P]) -> Or[Q, P]:
    match frames:
        case Outside(s):
            return Inl(s.at)
        case Inside(s, _):
            return Inr(s.at)


def read[Q: Type, P: Type](frames: Frames[Q, P]) -> list[list[Nat]]:
    """What every instruction read, the last one first."""
    match frames:
        case Outside(s):
            return s.seen
        case Inside(s, _):
            return s.seen


def seen_alike[Q: Type, P: Type](outer: Fn[Nat, Nat], inner: Fn[Nat, Nat], held: Fn[Q, Nat, Bool], have: Fn[P, Nat, Bool], kept: Fn[Nat, Bool],
                                 before: Frames[Q, P], after: Run[Or[Q, P]], alike: Alike[Q, P, outer, inner, held, have, kept, before, after]) -> And[
    Eq[after.at, place(before)], Eq[after.seen, read(before)],
]:
    match alike:
        case InCaller(_):
            return Both(Refl(), Refl())
        case InBody(_, _):
            return Both(Refl(), Refl())


def same_call[Q: Type, P: Type](f: Program[Q], g: Program[P], call: Call[Q, P], joined: Bool, outer: Fn[Nat, Nat], inner: Fn[Nat, Nat],
                                held: Fn[Q, Nat, Bool], have: Fn[P, Nat, Bool], kept: Fn[Nat, Bool],
                                caller: Renames[Q, f, outer, held], body: Renames[P, g, inner, have], frame: Frame[Q, P, f, g, call, joined, outer, inner, held, have, kept],
                                stale: Fn[Nat, Nat], tells: Fn[list[list[Nat]], Nat], goes: Fn[list[list[Nat]], Nat],
                                start: Q, holds: Fn[Nat, Nat], merged: Fn[Nat, Nat], like: Like(outer, held(start), holds, merged), steps: Nat) -> And[
    Eq[one(spliced(f, g, call, joined, outer, inner), tells, goes, State(Inl(start), merged, []), steps).at,
       place(two(f, g, call, stale, tells, goes, State(start, holds, []), steps))],
    Eq[one(spliced(f, g, call, joined, outer, inner), tells, goes, State(Inl(start), merged, []), steps).seen,
       read(two(f, g, call, stale, tells, goes, State(start, holds, []), steps))],
]:
    """Both programs take the same way, and every instruction reads the same values."""
    return seen_alike(outer, inner, held, have, kept, two(f, g, call, stale, tells, goes, State(start, holds, []), steps),
                      one(spliced(f, g, call, joined, outer, inner), tells, goes, State(Inl(start), merged, []), steps),
                      same_steps(f, g, call, joined, outer, inner, held, have, kept, caller, body, frame, stale, tells, goes, start, holds, merged, like, steps))


def same_value[Q: Type, P: Type](f: Program[Q], new: Fn[Nat, Nat], held: Fn[Q, Nat, Bool], ok: Renames[Q, f, new, held], q: Q, v: Nat, at: Eq[f.item(q), Stops(Has(v))],
                                 holds: Fn[Nat, Nat], merged: Fn[Nat, Nat], like: Like(new, held(q), holds, merged)) -> Eq[merged(new(v)), holds(v)]:
    """Where the caller returns, it returns the same value."""
    return like(v)(ok.reads_held(q)(v)(trans(cong(lambda i: among(v, read_by(i)), at), or_left(v == v, False, nat_eq_refl(v)))))
