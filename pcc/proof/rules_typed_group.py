"""Sufficient bounds for strict positivity of a typed mutual declaration.

Take the already proved formation and history once. They fix all result
spines and earlier permissions. The remaining observations are finite
typed requests. The depth counts requests on the path actually taken.
The second limit is the largest number of developments at any request.
"""
from __future__ import annotations

from pcc.proof.prelude import Both, Cons, Eq, Exists, Just, Maybe, Nil, Nothing, Pair, Refl, Tt, cong, sym, trans
from pcc.proof.rules_extraction import Examined, Groups, Judgment, State, answer
from pcc.proof.rules_group_input import (
    Answers, Batch, Bits, Computed, Fields, Found, Input, Inputs, ParameterInput, Queries, Recorded, Row,
    Tables, ask, bit, check_all, family, indices, later, length, pick, position, queries, size, telescope,
)
from pcc.proof.rules_kind_prefix import Correct, LibraryOK, enter, history, initial
from pcc.proof.rules_mutual import (
    Checked, Constructor, Constructors, Formed, Group, Header, Headers, Indices, One, Results, ReturnsTo, Typed,
    at, count,
)
from pcc.proof.rules_observe import Frame, Library, Views, under
from pcc.proof.rules_record import Terms, scope
from pcc.proof.rules_record_declaration import FieldsAt, field_context
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_occurrence import append, occurrence
from pcc.proof.rules_record_specialize import outer_valid
from pcc.proof.rules_schedule import (
    Ask, Budget, Done, Plan, agreement, answer as normalize, bind, bounds, execute, request_height,
)
from pcc.proof.rules_normal import Tower
from pcc.proof.rules_spine import parameter
from pcc.proof.rules_strict_group import Constructor as View, infer
from pcc.proof.rules_terms import Sort, Term
from pcc.proof.rules_typed_reading import read
from pcc.proof.rules_typing import More, Valid
from pcc.proof.rules_fits import Small, small_same
from pcc.proof.runtime import Fn, Level, Nat, Pi, Type, impossible, suc


type Scanned[qs: Queries] = Exists[Bits, lambda bs: Answers(qs, bs)]


def scan(
    ctx: Terms, ts: Terms, d: Valid[scope(ctx, ts)], slot: Nat, qs: Queries, after: Scanned[qs],
) -> Plan[Scanned[ask(ts, slot, qs)]]:
    match ts:
        case Nil():
            return Done(after)
        case Cons(a, more):
            match outer_valid(Cons(a, ctx), more, d):
                case More(i, valid, da):
                    return Ask(ctx, a, Sort(i), valid, da, lambda h: bind(
                        scan(Cons(a, ctx), more, d, suc(slot), qs, after),
                        lambda rest: Done(Pair(Cons(occurrence(slot, Just(h.witness)), rest.witness),
                                               Both(Found(h.witness, h.proof.left, h.proof.right, Refl()), rest.proof))),
                    ))


def parameters(ctx: Terms, ps: Terms, d: Valid[scope(ctx, ps)], i: Nat) -> Plan[Scanned[later(ps, i)]]:
    match ps, i:
        case (Nil(), _):
            return Done(Pair(Nil(), Tt()))
        case (Cons(a, rest), 0):
            return scan(Cons(a, ctx), rest, d, 0, Nil(), Pair(Nil(), Tt()))
        case (Cons(a, rest), _):
            return parameters(Cons(a, ctx), rest, d, i - 1)


def in_headers(
    ctx: Terms, valid: Valid[ctx], hs: Headers, d: Indices(ctx, hs), slot: Nat, qs: Queries, after: Scanned[qs],
) -> Plan[Scanned[indices(hs, slot, qs)]]:
    match hs:
        case Nil():
            return Done(after)
        case Cons(h, rest):
            v = field_context(ctx, valid, h.indices, h.level, d.left)
            return bind(in_headers(ctx, valid, rest, d.right, slot, qs, after),
                        lambda tail: scan(ctx, h.indices, v, slot, indices(rest, slot, qs), tail))


def header_inputs(outer: Terms, g: Group, d: Formed[outer, g], i: Nat) -> Plan[Scanned[queries(g, i)]]:
    return bind(parameters(outer, g.params, d.params, i), lambda after: in_headers(
        scope(outer, g.params), d.params, g.headers, d.indices, parameter(width(g.params), 0, i), later(g.params, i), after
    ))


def fields(
    f: Frame, correct: Correct[f], valid: Valid[f.ctx], ts: Terms, result: Term, l: Nat,
    d: FieldsAt(f.ctx, append(ts, Cons(result, Nil())), l),
) -> Plan[Exists[Views, lambda vs: Fields(f, ts, vs)]]:
    match ts:
        case Nil():
            return Done(Pair(Nil(), Tt()))
        case Cons(a, more):
            ds = Cons(a, Nil())
            return bind(read(f, correct, valid, a, l, d.left), lambda v: bind(
                fields(under(f, ds), enter(f, correct, ds), More(l, valid, d.left), more, result, l, d.right),
                lambda rest: Done(Pair(Cons(v.witness, rest.witness), Both(v.proof, rest.proof))),
            ))


def row(
    f: Frame, correct: Correct[f], valid: Valid[f.ctx], c: Constructor, h: Maybe[Header],
    d: One(f.ctx, c, h), r: ReturnsTo(f.params, c, h),
) -> Plan[Exists[View, lambda v: Row[f, c, h, v]]]:
    match h:
        case Nothing():
            return impossible(d)
        case Just(owner):
            return bind(fields(f, correct, valid, c.fields, c.result, owner.level, d),
                        lambda vs: Done(Pair(telescope(f, c, owner, r, vs.witness), Recorded(r, vs.witness, vs.proof, Refl()))))


def rows(
    f: Frame, correct: Correct[f], valid: Valid[f.ctx], cs: Constructors,
    d: Checked(f.ctx, f.headers, cs), rs: Results(f.params, f.headers, cs),
) -> Plan[Input[f, cs]]:
    match cs:
        case Nil():
            return Done(Pair(Nil(), Tt()))
        case Cons(c, more):
            return bind(row(f, correct, valid, c, at(f.headers, c.owner), d.left, rs.left),
                        lambda v: bind(rows(f, correct, valid, more, d.right, rs.right),
                                       lambda vs: Done(Pair(Cons(v.witness, vs.witness), Both(v.proof, vs.proof)))))


def collect(n: Nat, i: Nat, P: Fn[Nat, Type], f: Pi[Nat, lambda j: Plan[P(j)]]) -> Plan[Batch(n, i, P)]:
    match n:
        case 0:
            return Done(Tt())
        case _:
            return bind(f(i), lambda h: bind(collect(n - 1, suc(i), P, f), lambda rest: Done(Both(h, rest))))


def permission(
    outer: Terms, lib: Library, correct: LibraryOK[outer, lib], g: Group, typed: Typed[outer, g], i: Nat,
) -> Plan[ParameterInput[outer, lib, g, i]]:
    f = position(outer, lib, g, i)
    well = initial(outer, lib, correct, g, parameter(width(g.params), 0, i))
    return bind(header_inputs(outer, g, typed.left, i), lambda h: bind(
        rows(f, well, typed.left.binders, g.constructors, typed.left.constructors, typed.right),
        lambda cs: Done(Computed(h.witness, h.proof, cs, infer(
            length(queries(g, i)), lambda j: bit(h.witness, j), size(g.constructors), lambda j: pick(cs.witness, j)
        ))),
    ))


def tables(
    outer: Terms, lib: Library, correct: LibraryOK[outer, lib], g: Group, typed: Typed[outer, g],
) -> Plan[Inputs[outer, lib, g]]:
    return bind(collect(
        count(g.headers), 0, lambda i: Input[family(outer, lib, g, i), g.constructors],
        lambda i: rows(family(outer, lib, g, i), initial(outer, lib, correct, g, width(g.params) + i),
                       typed.left.binders, g.constructors, typed.left.constructors, typed.right),
    ), lambda names: bind(collect(
        width(g.params), 0, lambda i: ParameterInput[outer, lib, g, i], lambda i: permission(outer, lib, correct, g, typed, i),
    ), lambda params: Done(Tables(names, params))))


def program(gs: Groups, s: State[gs], g: Group, typed: Typed[s.ctx, g]) -> Plan[Judgment[gs, g]]:
    ready = history(gs, s.ctx, s.library, s.history)
    return bind(tables(s.ctx, s.library, ready, g, typed), lambda ds: Done(Examined(
        s, typed, ds, check_all(s.ctx, s.library, g, count(g.headers), 0, ds.names),
    )))


type Limits[gs: Groups, s: State[gs], g: Group, d: Typed[s.ctx, g]] = Budget[Judgment[gs, g], program(gs, s, g, d)]


def limits(gs: Groups, s: State[gs], g: Group, d: Typed[s.ctx, g]) -> Plan[Limits[gs, s, g, d]]:
    return bounds(program(gs, s, g, d))


def inspect(depth: Nat, fuel: Nat, gs: Groups, s: State[gs], g: Group, d: Typed[s.ctx, g]) -> Maybe[Judgment[gs, g]]:
    return execute(depth, fuel, program(gs, s, g, d))


def sufficient(
    gs: Groups, s: State[gs], g: Group, d: Typed[s.ctx, g], b: Limits[gs, s, g, d], depth: Nat, fuel: Nat,
    deep: Small[b.depth, depth], enough: Small[b.fuel, fuel],
) -> Eq[inspect(depth, fuel, gs, s, g, d), Just(b.value)]:
    return b.enough(depth)(fuel)(deep)(enough)


def stable(
    gs: Groups, s: State[gs], g: Group, d: Typed[s.ctx, g], b: Limits[gs, s, g, d], n: Nat, m: Nat, i: Nat, j: Nat,
    left: Small[b.depth, n], fuel: Small[b.fuel, m], right: Small[b.depth, i], more: Small[b.fuel, j],
) -> Eq[answer(gs, g, inspect(n, m, gs, s, g, d)), answer(gs, g, inspect(i, j, gs, s, g, d))]:
    return cong(lambda x: answer(gs, g, x), trans(b.enough(n)(m)(left)(fuel), sym(b.enough(i)(j)(right)(more))))


def unique(
    gs: Groups, s: State[gs], g: Group, d: Typed[s.ctx, g], b: Limits[gs, s, g, d], other: Limits[gs, s, g, d],
) -> Eq[b.value, other.value]:
    return agreement(program(gs, s, g, d), b, other)


def needed[A: Type](p: Plan[A]) -> Nat:
    match p:
        case Done(_):
            return 0
        case Ask(ctx, t, a, v, d, _):
            return request_height(ctx, t, a, v, d)


def advance[u: Level, A: Type](p: Plan[A], low: Fn[Nat, Term, Type[u]], tower: Tower[needed(p), low]) -> Plan[A]:
    """The driver only constructs towers. This step chooses the next subtree."""
    match p:
        case Done(_):
            return p
        case Ask(ctx, t, a, v, d, rest):
            n = request_height(ctx, t, a, v, d)
            return rest(normalize(n, low, tower, ctx, t, a, v, d, small_same(n)))


def complete[A: Type](p: Plan[A]) -> Maybe[A]:
    match p:
        case Done(x):
            return Just(x)
        case Ask(_, _, _, _, _, _):
            return Nothing()
