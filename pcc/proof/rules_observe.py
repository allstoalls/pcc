"""Derivations of field views from scoped core syntax.

The role of a head follows from its de Bruijn slot. A prior family's
kind comes from typed variable lookup. Its arguments consume the
dependent kind in order. The judgments below do not mention a search
budget or an extraction algorithm.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import (
    And, Both, Cons, Dec, Eq, Exists, Inl, Inr, Just, List, Maybe, Nil, Nothing, Or, Pair, Refl, monus,
)
from pcc.proof.rules_check import lookup
from pcc.proof.rules_mutual import Header, Headers, at, count
from pcc.proof.rules_normal import Normal
from pcc.proof.rules_record import Terms, item, scope
from pcc.proof.rules_record_declaration import apply
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_occurrence import Independent, free, occurrence
from pcc.proof.rules_reduction import Pars
from pcc.proof.rules_spine import Bare, NormalArgs, Opened, member, run, split
from pcc.proof.rules_strict import Argument, Older, Other, Strict, Through, Unused, Variable, View, decide
from pcc.proof.rules_terms import App, Prod, Sort, Term, Var, put_in, shift
from pcc.proof.rules_typing import At
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, suc


class Role(Data):
    pass


@dataclass(frozen=True)
class Local(Role):
    pass


@dataclass(frozen=True)
class Sibling(Role):
    indices: Nat


@dataclass(frozen=True)
class Prior(Role):
    params: Nat
    indices: Nat
    positive: Fn[Nat, Bool]


type Library = List[Role]


class Frame(Data):
    pass


@dataclass(frozen=True)
class InScope(Frame):
    ctx: Terms
    params: Nat
    headers: Headers
    library: Library
    depth: Nat
    target: Nat


def under(f: Frame, ds: Terms) -> Frame:
    return InScope(scope(f.ctx, ds), f.params, f.headers, f.library, f.depth + width(ds), f.target + width(ds))


def earlier(lib: Library, i: Nat) -> Role:
    match lib, i:
        case (Nil(), _):
            return Local()
        case (Cons(h, _), 0):
            return h
        case (Cons(_, rest), _):
            return earlier(rest, i - 1)


def resolve(entry: Maybe[Header], lib: Library, old: Nat) -> Role:
    match entry:
        case Just(h):
            return Sibling(width(h.indices))
        case Nothing():
            return earlier(lib, old)


def locate(n: Nat, hs: Headers, lib: Library, x: Nat) -> Role:
    match n, x:
        case (0, _):
            return resolve(at(hs, x), lib, monus(x, count(hs)))
        case (_, 0):
            return Local()
        case (_, _):
            return locate(n - 1, hs, lib, x - 1)


def role(f: Frame, x: Nat) -> Role:
    return locate(f.depth + f.params, f.headers, f.library, x)


def domains(k: Term) -> Terms:
    match k:
        case Prod(a, b):
            return Cons(a, domains(b))
        case _:
            return Nil()


def ends_in_sort(k: Term) -> Bool:
    match k:
        case Prod(_, b):
            return ends_in_sort(b)
        case Sort(_):
            return True
        case _:
            return False


def opened(k: Term, arg: Term) -> Term:
    """Move the whole argument under each binder before applying it."""
    match k:
        case Prod(_, b):
            return opened(b, App(shift(arg), Var(0)))
        case _:
            return arg


def argument(f: Frame, pos: Bool, k: Term, body: View) -> View:
    ds = domains(k)
    return Argument(pos, width(ds), lambda i: occurrence(f.target + i, item(ds, i)), ends_in_sort(k), lambda u: body)


def variable(f: Frame, x: Nat, xs: Terms) -> View:
    return Variable(x == f.target, width(xs), lambda i: occurrence(f.target, item(xs, i)))


type Views = List[View]


def select(vs: Views, i: Nat) -> View:
    match vs, i:
        case (Nil(), _):
            return Other()
        case (Cons(v, _), 0):
            return v
        case (Cons(_, rest), _):
            return select(rest, i - 1)


def prior(f: Frame, p: Nat, k: Nat, xs: Terms, vs: Views) -> View:
    return Older(p, k, width(xs), lambda i: occurrence(f.target, item(xs, p + i)), lambda i: select(vs, i))


def opaque(t: Term) -> Bool:
    match t:
        case Var(_):
            return False
        case Prod(_, _):
            return False
        case _:
            return True


# The five judgments describe one tree. A view is an index, never
# an unchecked field that an extractor could replace with Unused().


class Reading[f: Frame, t: Term, v: View](Data):
    pass


class Head[f: Frame, t: Term, v: View](Data):
    pass


class Named[f: Frame, x: Nat, xs: Terms, nf: NormalArgs(xs), r: Role, v: View](Data):
    pass


class Slots[f: Frame, kind: Term, xs: Terms, n: Nat, pos: Fn[Nat, Bool], vs: Views](Data):
    pass


class Slot[f: Frame, kind: Term, arg: Term, pos: Bool, v: View](Data):
    pass


@dataclass(frozen=True)
class Reduced[f: Frame, t: Term, v: View](Reading[f, t, v]):
    k: Term
    path: Pars[t, k]
    normal: Normal[k]
    reading: Head[f, k, v]


@dataclass(frozen=True)
class Absent[f: Frame, t: Term](Head[f, t, Unused()]):
    free: Independent[f.target, t]


@dataclass(frozen=True)
class Arrow[f: Frame, a: Term, b: Term, v: View](Head[
    f, Prod(a, b), Through(1, lambda i: occurrence(f.target, Just(a)), v)
]):
    body: Reading[under(f, Cons(a, Nil())), b, v]


@dataclass(frozen=True)
class Application[f: Frame, t: Term, v: View](Head[f, t, v]):
    x: Nat
    args: Terms
    normals: NormalArgs(args)
    equation: Eq[apply(Var(x), args), t]
    hit: Eq[occurrence(f.target, Just(t)), True]
    reading: Named[f, x, args, normals, role(f, x), v]


@dataclass(frozen=True)
class Blocked[f: Frame, t: Term](Head[f, t, Other()]):
    root: Term
    args: Terms
    bare: Bare(root)
    opaque: Eq[opaque(root), True]
    equation: Eq[apply(root, args), t]
    hit: Eq[occurrence(f.target, Just(t)), True]


@dataclass(frozen=True)
class Bound[f: Frame, x: Nat, xs: Terms, nf: NormalArgs(xs), v: View](Named[f, x, xs, nf, Local(), v]):
    shape: Eq[v, variable(f, x, xs)]


@dataclass(frozen=True)
class Recursive[f: Frame, x: Nat, xs: Terms, nf: NormalArgs(xs), k: Nat, v: View](Named[f, x, xs, nf, Sibling(k), v]):
    shape: Eq[v, member(f.params, k, f.depth, f.target, xs, nf)]


@dataclass(frozen=True)
class Nested[f: Frame, x: Nat, xs: Terms, nf: NormalArgs(xs), p: Nat, k: Nat, pos: Fn[Nat, Bool], v: View](Named[
    f, x, xs, nf, Prior(p, k, pos), v
]):
    vs: Views
    shape: Eq[v, prior(f, p, k, xs, vs)]
    kind: Term
    lookup: At[f.ctx, x, kind]
    args: Slots[f, kind, xs, p, pos, vs]


@dataclass(frozen=True)
class Done[f: Frame, kind: Term, xs: Terms, pos: Fn[Nat, Bool]](Slots[f, kind, xs, 0, pos, Nil()]):
    pass


@dataclass(frozen=True)
class Next[f: Frame, kind: Term, x: Term, xs: Terms, n: Nat, pos: Fn[Nat, Bool], v: View, vs: Views](Slots[
    f, kind, Cons(x, xs), suc(n), pos, Cons(v, vs)
]):
    a: Term
    b: Term
    path: Pars[kind, Prod(a, b)]
    normal: Normal[Prod(a, b)]
    first: Slot[f, a, x, pos(0), v]
    rest: Slots[f, put_in(b, x), xs, n, lambda i: pos(suc(i)), vs]


@dataclass(frozen=True)
class Vacant[f: Frame, kind: Term, arg: Term, pos: Bool](Slot[f, kind, arg, pos, Unused()]):
    free: Independent[f.target, arg]


@dataclass(frozen=True)
class Forbidden[f: Frame, kind: Term, arg: Term, pos: Bool](Slot[f, kind, arg, pos, argument(f, pos, kind, Other())]):
    hit: Eq[occurrence(f.target, Just(arg)), True]
    denied: Eq[pos and ends_in_sort(kind), False]


@dataclass(frozen=True)
class Occupied[f: Frame, kind: Term, arg: Term, pos: Bool, v: View](Slot[f, kind, arg, pos, argument(f, pos, kind, v)]):
    hit: Eq[occurrence(f.target, Just(arg)), True]
    allowed: Eq[pos and ends_in_sort(kind), True]
    child: Reading[under(f, domains(kind)), opened(kind, arg), v]


type Observation[f: Frame, t: Term] = Exists[View, lambda v: Reading[f, t, v]]
type Inspect = Pi[Frame, lambda f: Pi[Term, lambda t: Maybe[Observation[f, t]]]]


def truth(b: Bool) -> Or[Eq[b, True], Eq[b, False]]:
    match b:
        case True:
            return Inl(Refl())
        case False:
            return Inr(Refl())


def slot(
    inspect: Inspect, f: Frame, k: Term, x: Term, pos: Bool,
) -> Maybe[Exists[View, lambda v: Slot[f, k, x, pos, v]]]:
    match truth(occurrence(f.target, Just(x))):
        case Inr(no):
            return Just(Pair(Unused(), Vacant(free(f.target, Just(x), no))))
        case Inl(hit):
            match truth(pos and ends_in_sort(k)):
                case Inr(denied):
                    return Just(Pair(argument(f, pos, k, Other()), Forbidden(hit, denied)))
                case Inl(ok):
                    match inspect(under(f, domains(k)))(opened(k, x)):
                        case Nothing():
                            return Nothing()
                        case Just(Pair(v, h)):
                            return Just(Pair(argument(f, pos, k, v), Occupied(hit, ok, h)))


def slots(
    fuel: Nat, inspect: Inspect, f: Frame, k: Term, xs: Terms, n: Nat, pos: Fn[Nat, Bool],
) -> Maybe[Exists[Views, lambda vs: Slots[f, k, xs, n, pos, vs]]]:
    match n, xs:
        case (0, _):
            return Just(Pair(Nil(), Done()))
        case (_, Nil()):
            return Nothing()
        case (_, Cons(x, rest)):
            match run(fuel, k):
                case Just(Pair(Prod(a, b), Both(path, nf))):
                    match slot(inspect, f, a, x, pos(0)):
                        case Nothing():
                            return Nothing()
                        case Just(Pair(v, h)):
                            match slots(fuel, inspect, f, put_in(b, x), rest, n - 1, lambda i: pos(suc(i))):
                                case Nothing():
                                    return Nothing()
                                case Just(Pair(vs, more)):
                                    return Just(Pair(Cons(v, vs), Next(a, b, path, nf, h, more)))
                case _:
                    return Nothing()


def named(
    fuel: Nat, inspect: Inspect, f: Frame, x: Nat, xs: Terms, nf: NormalArgs(xs), r: Role,
) -> Maybe[Exists[View, lambda v: Named[f, x, xs, nf, r, v]]]:
    match r:
        case Local():
            return Just(Pair(variable(f, x, xs), Bound(Refl())))
        case Sibling(k):
            return Just(Pair(member(f.params, k, f.depth, f.target, xs, nf), Recursive(Refl())))
        case Prior(p, k, pos):
            match lookup(f.ctx, x):
                case Nothing():
                    return Nothing()
                case Just(Pair(kind, place)):
                    match slots(fuel, inspect, f, kind, xs, p, pos):
                        case Nothing():
                            return Nothing()
                        case Just(Pair(vs, args)):
                            return Just(Pair(prior(f, p, k, xs, vs), Nested(vs, Refl(), kind, place, args)))


def inspect_head(
    fuel: Nat, inspect: Inspect, f: Frame, k: Term, nf: Normal[k],
) -> Maybe[Exists[View, lambda v: Head[f, k, v]]]:
    match k:
        case Prod(a, b):
            match inspect(under(f, Cons(a, Nil())))(b):
                case Nothing():
                    return Nothing()
                case Just(Pair(v, d)):
                    return Just(Pair(Through(1, lambda i: occurrence(f.target, Just(a)), v), Arrow(d)))
        case _:
            match truth(occurrence(f.target, Just(k))):
                case Inr(no):
                    return Just(Pair(Unused(), Absent(free(f.target, Just(k), no))))
                case Inl(hit):
                    match split(k, nf):
                        case Opened(Var(x), xs, _, _, normals, e):
                            match named(fuel, inspect, f, x, xs, normals, role(f, x)):
                                case Nothing():
                                    return Nothing()
                                case Just(Pair(v, h)):
                                    return Just(Pair(v, Application(x, xs, normals, e, hit, h)))
                        case Opened(root, xs, bare, _, _, e):
                            match truth(opaque(root)):
                                case Inl(other):
                                    return Just(Pair(Other(), Blocked(root, xs, bare, other, e, hit)))
                                case Inr(_):
                                    return Nothing()


def extract(depth: Nat, fuel: Nat, f: Frame, t: Term) -> Maybe[Observation[f, t]]:
    """Depth bounds nested inspections. Fuel bounds each normalization separately."""
    match depth:
        case 0:
            return Nothing()
        case _:
            match run(fuel, t):
                case Nothing():
                    return Nothing()
                case Just(Pair(k, Both(path, nf))):
                    match inspect_head(fuel, lambda g: lambda u: extract(depth - 1, fuel, g, u), f, k, nf):
                        case Nothing():
                            return Nothing()
                        case Just(Pair(v, proof)):
                            return Just(Pair(v, Reduced(k, path, nf, proof)))


def decide_field(depth: Nat, fuel: Nat, f: Frame, t: Term) -> Maybe[Exists[
    View, lambda v: And[Reading[f, t, v], Dec[Strict(v)]]
]]:
    match extract(depth, fuel, f, t):
        case Nothing():
            return Nothing()
        case Just(Pair(v, proof)):
            return Just(Pair(v, Both(proof, decide(v))))
