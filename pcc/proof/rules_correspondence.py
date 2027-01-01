"""Relate the extracted judgment to a live group at the primitive observation boundary.

Names are aligned by the signature bijection and parameters by their
declaration position. The primitive contracts concern evaluation,
quotation, conversion, binder opening and declaration lookup. No
contract supplies the verdict of a field, constructor or group.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, band_right, both, suc_add, zero_add
from pcc.proof.prelude import And, Both, Eq, Just, Refl, Tt, Unit, bnot, cong, sym, trans
from pcc.proof.rules_extraction import Groups, Judgment
from pcc.proof.rules_group_input import (
    AllPositive, Names, ParameterInput, Params, bit, flag, length, pick, queries, size,
)
from pcc.proof.rules_locations import address, clear, mentions
from pcc.proof.rules_mutual import Group, count
from pcc.proof.rules_normal import Normal
from pcc.proof.rules_observe import Library
from pcc.proof.rules_record import Terms
from pcc.proof.rules_record_decide import positive, proof, yes
from pcc.proof.rules_record_eligible import Occurs
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_occurrence import occurrence
from pcc.proof.rules_reduction import Pars
from pcc.proof.rules_simulation import Correspond, Domains, equivalent, group_result, permission
from pcc.proof.rules_spine import unique
from pcc.proof.rules_strict_group import Constructors, allowed, group, members, parameter, permitted, together
from pcc.proof.rules_terms import Term
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible, suc


def quoted_hit(
    d: Nat, i: Nat, t: Term, k: Term, v: Term, path: Pars[t, k], core: Normal[k], run: Pars[t, v], quoted: Normal[v],
) -> Eq[occurrence(i, Just(k)), bnot(clear(d, address(d, i), v))]:
    return trans(sym(mentions(d, i, k)), cong(lambda a: bnot(clear(d, address(d, i), a)), sym(unique(t, k, v, path, core, run, quoted))))


class Table(Data):
    pass


@dataclass(frozen=True)
class Observed(Table):
    count: Nat
    rows: Constructors
    later: Nat
    hits: Occurs


type Tables = Fn[Nat, Table]


def accepted(n: Nat, start: Nat, live: Tables) -> Bool:
    match n:
        case 0:
            return True
        case _:
            t = live(start)
            return group(t.count, t.rows) and accepted(n - 1, suc(start), live)


def enabled(t: Table) -> Bool:
    return parameter(t.later, t.hits, t.count, t.rows)


def NamesMatch(
    outer: Terms, lib: Library, g: Group, n: Nat, i: Nat, ds: Names[outer, lib, g, n, i], live: Tables,
) -> Type:
    match n:
        case 0:
            return Unit
        case _:
            t = live(i)
            return And[Correspond[size(g.constructors), t.count, lambda j: pick(ds.left.witness, j), t.rows],
                       NamesMatch(outer, lib, g, n - 1, suc(i), ds.right, live)]


def ParamsMatch(
    outer: Terms, lib: Library, g: Group, n: Nat, i: Nat, ds: Params[outer, lib, g, n, i], live: Tables,
) -> Type:
    match n:
        case 0:
            return Unit
        case _:
            t = live(i)
            return And[And[
                Correspond[size(g.constructors), t.count, lambda j: pick(ds.left.constructors.witness, j), t.rows],
                Domains[length(queries(g, i)), t.later, lambda j: bit(ds.left.hits, j), t.hits],
            ], ParamsMatch(outer, lib, g, n - 1, suc(i), ds.right, live)]


def forward(
    outer: Terms, lib: Library, g: Group, n: Nat, i: Nat, ds: Names[outer, lib, g, n, i], live: Tables,
    h: NamesMatch(outer, lib, g, n, i, ds, live), ok: AllPositive(outer, lib, g, n, i, ds),
) -> Eq[accepted(n, i, live), True]:
    match n:
        case 0:
            return Refl()
        case _:
            match ds:
                case Both(d, more):
                    r = live(i)
                    m = size(g.constructors)
                    eq = group_result(m, r.count, lambda j: pick(d.witness, j), r.rows, h.left)
                    return both(
                        trans(sym(eq), together(m, lambda j: pick(d.witness, j), ok.left)),
                        forward(outer, lib, g, n - 1, suc(i), more, live, h.right, ok.right),
                    )


def backward(
    outer: Terms, lib: Library, g: Group, n: Nat, i: Nat, ds: Names[outer, lib, g, n, i], live: Tables,
    h: NamesMatch(outer, lib, g, n, i, ds, live), ok: Eq[accepted(n, i, live), True],
) -> AllPositive(outer, lib, g, n, i, ds):
    match n:
        case 0:
            return Tt()
        case _:
            match ds:
                case Both(d, more):
                    r = live(i)
                    m = size(g.constructors)
                    eq = group_result(m, r.count, lambda j: pick(d.witness, j), r.rows, h.left)
                    first = group(r.count, r.rows)
                    rest = accepted(n - 1, suc(i), live)
                    return Both(
                        members(m, lambda j: pick(d.witness, j), trans(eq, band_left(first, rest, ok))),
                        backward(outer, lib, g, n - 1, suc(i), more, live, h.right, band_right(first, rest, ok)),
                    )


def slot(
    outer: Terms, lib: Library, g: Group, i: Nat, d: ParameterInput[outer, lib, g, i],
) -> Eq[yes(d.permission), parameter(length(queries(g, i)), lambda j: bit(d.hits, j),
                                     size(g.constructors), lambda j: pick(d.constructors.witness, j))]:
    m = length(queries(g, i))
    n = size(g.constructors)
    return equivalent(
        yes(d.permission), parameter(m, lambda j: bit(d.hits, j), n, lambda j: pick(d.constructors.witness, j)),
        lambda ok: allowed(m, lambda j: bit(d.hits, j), n, lambda j: pick(d.constructors.witness, j), proof(d.permission, ok)),
        lambda ok: positive(d.permission, permitted(m, lambda j: bit(d.hits, j), n, lambda j: pick(d.constructors.witness, j), ok)),
    )


def positions(
    outer: Terms, lib: Library, g: Group, n: Nat, i: Nat, ds: Params[outer, lib, g, n, i], live: Tables,
    h: ParamsMatch(outer, lib, g, n, i, ds, live), j: Nat, lt: Eq[j < n, True],
) -> Eq[flag(outer, lib, g, n, i, ds, j), enabled(live(i + j))]:
    match n:
        case 0:
            return impossible(lt)
        case _:
            match ds, j:
                case (Both(d, _), 0):
                    t = live(i)
                    return trans(slot(outer, lib, g, i, d), permission(
                        size(g.constructors), t.count, lambda k: pick(d.constructors.witness, k), t.rows, h.left.left,
                        length(queries(g, i)), t.later, lambda k: bit(d.hits, k), t.hits, h.left.right,
                    ))
                case (Both(_, rest), _):
                    return trans(positions(outer, lib, g, n - 1, suc(i), rest, live, h.right, j - 1, lt),
                                 cong(lambda x: enabled(live(x)), suc_add(i, j - 1)))


type Corresponding[gs: Groups, g: Group, d: Judgment[gs, g], names: Tables, params: Tables] = And[
    NamesMatch(d.state.ctx, d.state.library, g, count(g.headers), 0, d.inputs.names, names),
    ParamsMatch(d.state.ctx, d.state.library, g, width(g.params), 0, d.inputs.parameters, params),
]
type SameDecisions[gs: Groups, g: Group, d: Judgment[gs, g], names: Tables, params: Tables] = And[
    Eq[yes(d.decision), accepted(count(g.headers), 0, names)],
    Pi[Nat, lambda i: Fn[Eq[i < width(g.params), True], Eq[
        flag(d.state.ctx, d.state.library, g, width(g.params), 0, d.inputs.parameters, i), enabled(params(i))
    ]]],
]


def simulation(
    gs: Groups, g: Group, d: Judgment[gs, g], names: Tables, params: Tables,
    h: Corresponding[gs, g, d, names, params],
) -> SameDecisions[gs, g, d, names, params]:
    """Every corresponding live run has this verdict and these shared permissions."""
    n = count(g.headers)
    p = width(g.params)
    ctx = d.state.ctx
    lib = d.state.library
    return Both(
        equivalent(
            yes(d.decision), accepted(n, 0, names),
            lambda ok: forward(ctx, lib, g, n, 0, d.inputs.names, names, h.left, proof(d.decision, ok)),
            lambda ok: positive(d.decision, backward(ctx, lib, g, n, 0, d.inputs.names, names, h.left, ok)),
        ),
        lambda i: lambda lt: trans(
            positions(ctx, lib, g, p, 0, d.inputs.parameters, params, h.right, i, lt),
            cong(lambda j: enabled(params(j)), zero_add(i)),
        ),
    )
