"""One unindexed core family with any number of constructors.

The header fixes the parameters, universe and implicit constructor
result D applied to the parameters. Each constructor starts in the
same parameter scope. Even the empty family requires a valid header.
"""
from __future__ import annotations

from pcc.proof.prelude import And, Both, Cons, Dec, Empty, Just, List, Maybe, Nil, No, Nothing, Yes
from pcc.proof.rules_fits import Small, larger
from pcc.proof.rules_inductive import Admitted, admit, bound
from pcc.proof.rules_normal import Tower
from pcc.proof.rules_record import Terms
from pcc.proof.rules_record_decide import left_low, right_low
from pcc.proof.rules_record_declaration import Candidate, Checked, context, fields_at, prepare
from pcc.proof.rules_terms import Term
from pcc.proof.rules_typing import Valid
from pcc.proof.runtime import Fn, Level, Nat, Type


type Constructors = List[Terms]
type Header[outer: Terms, ps: Terms, level: Nat] = Candidate[outer, ps, level, Nil()]


def All(cs: Constructors, field_list: Fn[Terms, Type], header: Type) -> Type:
    match cs:
        case Nil():
            return header
        case Cons(ts, rest):
            return And[field_list(ts), All(rest, field_list, header)]


type Typed[outer: Terms, ps: Terms, level: Nat, cs: Constructors] = All(
    cs, lambda ts: Candidate[outer, ps, level, ts], Header[outer, ps, level]
)
type Family[outer: Terms, ps: Terms, level: Nat, cs: Constructors] = All(
    cs, lambda ts: Admitted[outer, ps, level, ts], Header[outer, ps, level]
)


def constructors(
    fuel: Nat, outer: Terms, ps: Terms, level: Nat, cs: Constructors, base: Header[outer, ps, level],
) -> Maybe[Typed[outer, ps, level, cs]]:
    match cs:
        case Nil():
            return Just(base)
        case Cons(ts, rest):
            match base:
                case Checked(family, params, _):
                    match fields_at(fuel, context(outer, ps, level), params, ts, level):
                        case Nothing():
                            return Nothing()
                        case Just(fields):
                            match constructors(fuel, outer, ps, level, rest, base):
                                case Nothing():
                                    return Nothing()
                                case Just(tail):
                                    return Just(Both(Checked(family, params, fields), tail))


def form(
    fuel: Nat, outer: Terms, valid: Valid[outer], ps: Terms, level: Nat, cs: Constructors,
) -> Maybe[Typed[outer, ps, level, cs]]:
    match prepare(fuel, outer, valid, ps, level, Nil()):
        case Nothing():
            return Nothing()
        case Just(base):
            return constructors(fuel, outer, ps, level, cs, base)


def height(outer: Terms, ps: Terms, level: Nat, cs: Constructors, d: Typed[outer, ps, level, cs]) -> Nat:
    match cs:
        case Nil():
            return 0
        case Cons(ts, rest):
            match d:
                case Both(c, tail):
                    return larger(bound(outer, ps, level, ts, c), height(outer, ps, level, rest, tail))


def no_first[A: Type, B: Type](apart: Fn[A, Empty], h: And[A, B]) -> Empty:
    match h:
        case Both(first, _):
            return apart(first)


def no_tail[A: Type, B: Type](apart: Fn[B, Empty], h: And[A, B]) -> Empty:
    match h:
        case Both(_, rest):
            return apart(rest)


def decide[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], outer: Terms, ps: Terms, level: Nat, cs: Constructors,
    d: Typed[outer, ps, level, cs], ok: Small[height(outer, ps, level, cs, d), n],
) -> Dec[Family[outer, ps, level, cs]]:
    """One tower suffices. Each failed field test refutes the whole declaration."""
    match cs:
        case Nil():
            return Yes(d)
        case Cons(ts, rest):
            match d:
                case Both(c, tail):
                    i = bound(outer, ps, level, ts, c)
                    j = height(outer, ps, level, rest, tail)
                    match admit(n, low, tower, outer, ps, level, ts, c, left_low(i, j, n, ok)):
                        case No(apart):
                            return No(lambda h: no_first(apart, h))
                        case Yes(head):
                            match decide(n, low, tower, outer, ps, level, rest, tail, right_low(i, j, n, ok)):
                                case No(refute):
                                    return No(lambda h: no_tail(refute, h))
                                case Yes(more):
                                    return Yes(Both(head, more))
