"""Extract one complete constructor table for a target group name or parameter."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import And, Both, Cons, Dec, Empty, Eq, Exists, Just, List, Maybe, Nil, No, Nothing, Pair, Refl, Tt, Unit, Yes
from pcc.proof.rules_mutual import (
    Constructor as Raw, Constructors as RawList, Group as RawGroup, Header, Headers, Result, Results, ReturnsTo, at, context, count,
)
from pcc.proof.rules_normal import Normal
from pcc.proof.rules_observe import Frame, InScope, Library, Reading, Views, extract, select, under
from pcc.proof.rules_record import Terms, item
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_decide import positive, proof, yes
from pcc.proof.rules_record_occurrence import occurrence
from pcc.proof.rules_reduction import Pars
from pcc.proof.rules_spine import parameter, run
from pcc.proof.rules_strict import Other
from pcc.proof.rules_strict_group import Constructor, Group, Parameter, Telescope, decide, infer
from pcc.proof.rules_terms import Term
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible, suc
from pcc.proof.rules_inductive_family import no_first, no_tail


def Fields(f: Frame, ts: Terms, vs: Views) -> Type:
    match ts, vs:
        case (Nil(), Nil()):
            return Unit
        case (Cons(t, rest), Cons(v, more)):
            return And[Reading[f, t, v], Fields(under(f, Cons(t, Nil())), rest, more)]
        case _:
            return Empty


def fields(depth: Nat, fuel: Nat, f: Frame, ts: Terms) -> Maybe[Exists[Views, lambda vs: Fields(f, ts, vs)]]:
    match ts:
        case Nil():
            return Just(Pair(Nil(), Tt()))
        case Cons(t, more):
            match extract(depth, fuel, f, t):
                case Nothing():
                    return Nothing()
                case Just(Pair(v, d)):
                    match fields(depth, fuel, under(f, Cons(t, Nil())), more):
                        case Nothing():
                            return Nothing()
                        case Just(Pair(vs, tail)):
                            return Just(Pair(Cons(v, vs), Both(d, tail)))


def telescope(f: Frame, c: Raw, h: Header, r: Result[f.params, c, h], vs: Views) -> Constructor:
    return Telescope(
        width(c.fields), lambda i: select(vs, i), width(h.indices),
        lambda i: occurrence(f.target + width(c.fields), item(r.args, f.params + i)),
    )


class Row[f: Frame, c: Raw, h: Maybe[Header], v: Constructor](Data):
    pass


@dataclass(frozen=True)
class Recorded[f: Frame, c: Raw, h: Header, v: Constructor](Row[f, c, Just(h), v]):
    result: Result[f.params, c, h]
    views: Views
    fields: Fields(f, c.fields, views)
    exact: Eq[v, telescope(f, c, h, result, views)]


def row(
    depth: Nat, fuel: Nat, f: Frame, c: Raw, h: Maybe[Header], r: ReturnsTo(f.params, c, h),
) -> Maybe[Exists[Constructor, lambda v: Row[f, c, h, v]]]:
    match h:
        case Nothing():
            return impossible(r)
        case Just(family):
            match fields(depth, fuel, f, c.fields):
                case Nothing():
                    return Nothing()
                case Just(Pair(vs, ds)):
                    return Just(Pair(telescope(f, c, family, r, vs), Recorded(r, vs, ds, Refl())))


type Table = List[Constructor]


def Derived(f: Frame, cs: RawList, vs: Table) -> Type:
    match cs, vs:
        case (Nil(), Nil()):
            return Unit
        case (Cons(c, more), Cons(v, rest)):
            return And[Row[f, c, at(f.headers, c.owner), v], Derived(f, more, rest)]
        case _:
            return Empty


type Input[f: Frame, cs: RawList] = Exists[Table, lambda vs: Derived(f, cs, vs)]


def rows(
    depth: Nat, fuel: Nat, f: Frame, cs: RawList, results: Results(f.params, f.headers, cs),
) -> Maybe[Input[f, cs]]:
    match cs:
        case Nil():
            return Just(Pair(Nil(), Tt()))
        case Cons(c, more):
            match results:
                case Both(r, rs):
                    match row(depth, fuel, f, c, at(f.headers, c.owner), r):
                        case Nothing():
                            return Nothing()
                        case Just(Pair(v, d)):
                            match rows(depth, fuel, f, more, rs):
                                case Nothing():
                                    return Nothing()
                                case Just(Pair(vs, tail)):
                                    return Just(Pair(Cons(v, vs), Both(d, tail)))


def size(cs: RawList) -> Nat:
    match cs:
        case Nil():
            return 0
        case Cons(_, more):
            return suc(size(more))


def pick(vs: Table, i: Nat) -> Constructor:
    match vs, i:
        case (Nil(), _):
            return Telescope(1, lambda j: Other(), 0, lambda j: False)
        case (Cons(v, _), 0):
            return v
        case (Cons(_, more), _):
            return pick(more, i - 1)


type Positive[cs: RawList, vs: Table] = Group[size(cs), lambda i: pick(vs, i)]


def verdict(f: Frame, cs: RawList, inputs: Input[f, cs]) -> Dec[Positive[cs, inputs.witness]]:
    return decide(size(cs), lambda i: pick(inputs.witness, i))


# A later common parameter sees only the parameters before it. Each
# member's indices instead start with the entire parameter row in scope.


class Query(Data):
    pass


@dataclass(frozen=True)
class Check(Query):
    slot: Nat
    term: Term


type Queries = List[Query]
type Bits = List[Bool]


def ask(ts: Terms, slot: Nat, tail: Queries) -> Queries:
    match ts:
        case Nil():
            return tail
        case Cons(t, rest):
            return Cons(Check(slot, t), ask(rest, suc(slot), tail))


def later(ps: Terms, i: Nat) -> Queries:
    match ps, i:
        case (Nil(), _):
            return Nil()
        case (Cons(_, rest), 0):
            return ask(rest, 0, Nil())
        case (Cons(_, rest), _):
            return later(rest, i - 1)


def indices(hs: Headers, slot: Nat, tail: Queries) -> Queries:
    match hs:
        case Nil():
            return tail
        case Cons(h, more):
            return ask(h.indices, slot, indices(more, slot, tail))


def queries(g: RawGroup, i: Nat) -> Queries:
    return indices(g.headers, parameter(width(g.params), 0, i), later(g.params, i))


class Answer[q: Query, b: Bool](Data):
    pass


@dataclass(frozen=True)
class Found[q: Query, b: Bool](Answer[q, b]):
    k: Term
    path: Pars[q.term, k]
    normal: Normal[k]
    exact: Eq[b, occurrence(q.slot, Just(k))]


def Answers(qs: Queries, bs: Bits) -> Type:
    match qs, bs:
        case (Nil(), Nil()):
            return Unit
        case (Cons(q, rest), Cons(b, more)):
            return And[Answer[q, b], Answers(rest, more)]
        case _:
            return Empty


def answers(fuel: Nat, qs: Queries) -> Maybe[Exists[Bits, lambda bs: Answers(qs, bs)]]:
    match qs:
        case Nil():
            return Just(Pair(Nil(), Tt()))
        case Cons(q, rest):
            match run(fuel, q.term), answers(fuel, rest):
                case (Just(Pair(k, Both(path, nf))), Just(Pair(bs, tail))):
                    return Just(Pair(Cons(occurrence(q.slot, Just(k)), bs), Both(Found(k, path, nf, Refl()), tail)))
                case _:
                    return Nothing()


def length(qs: Queries) -> Nat:
    match qs:
        case Nil():
            return 0
        case Cons(_, more):
            return suc(length(more))


def bit(bs: Bits, i: Nat) -> Bool:
    match bs, i:
        case (Nil(), _):
            return True
        case (Cons(b, _), 0):
            return b
        case (Cons(_, rest), _):
            return bit(rest, i - 1)


def frame(outer: Terms, lib: Library, g: RawGroup, target: Nat) -> Frame:
    return InScope(context(outer, g.params, g.headers), width(g.params), g.headers, lib, 0, target)


def family(outer: Terms, lib: Library, g: RawGroup, i: Nat) -> Frame:
    return frame(outer, lib, g, width(g.params) + i)


def position(outer: Terms, lib: Library, g: RawGroup, i: Nat) -> Frame:
    return frame(outer, lib, g, parameter(width(g.params), 0, i))


type Permission[g: RawGroup, i: Nat, bs: Bits, vs: Table] = Parameter[
    length(queries(g, i)), lambda j: bit(bs, j), size(g.constructors), lambda j: pick(vs, j)
]


class ParameterInput[outer: Terms, lib: Library, g: RawGroup, i: Nat](Data):
    pass


@dataclass(frozen=True)
class Computed[outer: Terms, lib: Library, g: RawGroup, i: Nat](ParameterInput[outer, lib, g, i]):
    hits: Bits
    headers: Answers(queries(g, i), hits)
    constructors: Input[position(outer, lib, g, i), g.constructors]
    permission: Dec[Permission[g, i, hits, constructors.witness]]


def parameter_input(
    depth: Nat, fuel: Nat, outer: Terms, lib: Library, g: RawGroup, i: Nat,
    rs: Results(width(g.params), g.headers, g.constructors),
) -> Maybe[ParameterInput[outer, lib, g, i]]:
    qs = queries(g, i)
    match answers(fuel, qs), rows(depth, fuel, position(outer, lib, g, i), g.constructors, rs):
        case (Just(Pair(bs, h)), Just(inputs)):
            return Just(Computed(bs, h, inputs,
                                 infer(length(qs), lambda j: bit(bs, j), size(g.constructors), lambda j: pick(inputs.witness, j))))
        case _:
            return Nothing()


def Batch(n: Nat, i: Nat, P: Fn[Nat, Type]) -> Type:
    match n:
        case 0:
            return Unit
        case _:
            return And[P(i), Batch(n - 1, suc(i), P)]


def gather(
    n: Nat, i: Nat, P: Fn[Nat, Type], read: Pi[Nat, lambda j: Maybe[P(j)]],
) -> Maybe[Batch(n, i, P)]:
    match n:
        case 0:
            return Just(Tt())
        case _:
            match read(i), gather(n - 1, suc(i), P, read):
                case (Just(h), Just(tail)):
                    return Just(Both(h, tail))
                case _:
                    return Nothing()


type Names[outer: Terms, lib: Library, g: RawGroup, n: Nat, i: Nat] = Batch(
    n, i, lambda j: Input[family(outer, lib, g, j), g.constructors]
)
type Params[outer: Terms, lib: Library, g: RawGroup, n: Nat, i: Nat] = Batch(
    n, i, lambda j: ParameterInput[outer, lib, g, j]
)


def AllPositive(
    outer: Terms, lib: Library, g: RawGroup, n: Nat, i: Nat, rs: Names[outer, lib, g, n, i],
) -> Type:
    match n:
        case 0:
            return Unit
        case _:
            match rs:
                case Both(inputs, more):
                    return And[Positive[g.constructors, inputs.witness], AllPositive(outer, lib, g, n - 1, suc(i), more)]


def check_all(
    outer: Terms, lib: Library, g: RawGroup, n: Nat, i: Nat, rs: Names[outer, lib, g, n, i],
) -> Dec[AllPositive(outer, lib, g, n, i, rs)]:
    match n:
        case 0:
            return Yes(Tt())
        case _:
            match rs:
                case Both(inputs, more):
                    match verdict(family(outer, lib, g, i), g.constructors, inputs):
                        case No(apart):
                            return No(lambda h: no_first(apart, h))
                        case Yes(head):
                            match check_all(outer, lib, g, n - 1, suc(i), more):
                                case No(bad):
                                    return No(lambda h: no_tail(bad, h))
                                case Yes(rest):
                                    return Yes(Both(head, rest))


def flag(outer: Terms, lib: Library, g: RawGroup, n: Nat, i: Nat, rs: Params[outer, lib, g, n, i], j: Nat) -> Bool:
    match n:
        case 0:
            return False
        case _:
            match rs, j:
                case (Both(d, _), 0):
                    return yes(d.permission)
                case (Both(_, more), _):
                    return flag(outer, lib, g, n - 1, suc(i), more, j - 1)


class Inputs[outer: Terms, lib: Library, g: RawGroup](Data):
    pass


@dataclass(frozen=True)
class Tables[outer: Terms, lib: Library, g: RawGroup](Inputs[outer, lib, g]):
    names: Names[outer, lib, g, count(g.headers), 0]
    parameters: Params[outer, lib, g, width(g.params), 0]


def derive(
    depth: Nat, fuel: Nat, outer: Terms, lib: Library, g: RawGroup,
    rs: Results(width(g.params), g.headers, g.constructors),
) -> Maybe[Inputs[outer, lib, g]]:
    match gather(
        count(g.headers), 0, lambda i: Input[family(outer, lib, g, i), g.constructors],
        lambda i: rows(depth, fuel, family(outer, lib, g, i), g.constructors, rs),
    ):
        case Nothing():
            return Nothing()
        case Just(names):
            match gather(
                width(g.params), 0, lambda i: ParameterInput[outer, lib, g, i],
                lambda i: parameter_input(depth, fuel, outer, lib, g, i, rs),
            ):
                case Nothing():
                    return Nothing()
                case Just(params):
                    return Just(Tables(names, params))


def Permitted(outer: Terms, lib: Library, g: RawGroup, n: Nat, i: Nat, rs: Params[outer, lib, g, n, i], j: Nat) -> Type:
    match n:
        case 0:
            return Empty
        case _:
            match rs, j:
                case (Both(d, _), 0):
                    return Permission[g, i, d.hits, d.constructors.witness]
                case (Both(_, more), _):
                    return Permitted(outer, lib, g, n - 1, suc(i), more, j - 1)


def permission(
    outer: Terms, lib: Library, g: RawGroup, n: Nat, i: Nat, rs: Params[outer, lib, g, n, i], j: Nat,
    e: Eq[flag(outer, lib, g, n, i, rs, j), True],
) -> Permitted(outer, lib, g, n, i, rs, j):
    match n:
        case 0:
            return impossible(e)
        case _:
            match rs, j:
                case (Both(d, _), 0):
                    return proof(d.permission, e)
                case (Both(_, more), _):
                    return permission(outer, lib, g, n - 1, suc(i), more, j - 1, e)


def enabled(
    outer: Terms, lib: Library, g: RawGroup, n: Nat, i: Nat, rs: Params[outer, lib, g, n, i], j: Nat,
    h: Permitted(outer, lib, g, n, i, rs, j),
) -> Eq[flag(outer, lib, g, n, i, rs, j), True]:
    match n:
        case 0:
            return impossible(h)
        case _:
            match rs, j:
                case (Both(d, _), 0):
                    return positive(d.permission, h)
                case (Both(_, more), _):
                    return enabled(outer, lib, g, n - 1, suc(i), more, j - 1, h)
