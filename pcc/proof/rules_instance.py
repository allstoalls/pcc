"""Typed constructor instances in an arbitrary extension of a replayed signature.

A site is a particular group in the newest-first history. The site
determines the prefix of newer family names to cross. Every constructor
is selected by ordinal in that group, then checked against its owner.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import add_assoc, add_comm
from pcc.proof.prelude import Cons, Eq, Exists, Pair, Just, Nil, Refl, cong, subst as transport, sym, trans
from pcc.proof.rules_extraction import Added, Groups, History, Start, State
from pcc.proof.rules_mutual import (
    Checked, Constructor, Constructors, Group, Header, Headers, One, Result, Results, ReturnsTo, Typed, at, context, count,
    kind, parameters, signature,
)
from pcc.proof.rules_observe import Library
from pcc.proof.rules_record import Supplied, Terms, bind, fills, replace, scope, variables
from pcc.proof.rules_record_declaration import FieldsAt, apply
from pcc.proof.rules_record_equal import older, size, width
from pcc.proof.rules_record_open import outside
from pcc.proof.rules_record_specialize import specialize as map_domains
from pcc.proof.rules_reduction import Pars, pars_subst
from pcc.proof.rules_record_occurrence import append
from pcc.proof.rules_terms import App, Rename, Sort, Subst, Term, Var, exts, rename_subst, subst
from pcc.proof.rules_typing import Fills, Typed as Has, as_type, typed_shift, typed_subst
from pcc.proof.runtime import Data, Nat, suc


def names(gs: Groups) -> Terms:
    match gs:
        case Nil():
            return Nil()
        case Cons(g, rest):
            return signature(names(rest), g.params, g.headers)


def aligned(gs: Groups, ctx: Terms, lib: Library, d: History[gs, ctx, lib]) -> Eq[ctx, names(gs)]:
    match gs, d:
        case (Nil(), Start()):
            return Refl()
        case (Cons(g, rest), Added(old, prev, h, _, _, _, e, _)):
            return trans(e, cong(lambda c: signature(c, g.params, g.headers), aligned(rest, old, prev, h)))


class Site[gs: Groups, g: Group, tail: Groups, offset: Nat](Data):
    pass


@dataclass(frozen=True)
class Newest[g: Group, tail: Groups](Site[Cons(g, tail), g, tail, 0]):
    pass


@dataclass(frozen=True)
class Older[h: Group, rest: Groups, g: Group, tail: Groups, n: Nat](Site[Cons(h, rest), g, tail, n]):
    offset: Nat
    same: Eq[n, offset + count(h.headers)]
    before: Site[rest, g, tail, offset]


def admitted(
    gs: Groups, ctx: Terms, lib: Library, d: History[gs, ctx, lib],
    g: Group, tail: Groups, n: Nat, place: Site[gs, g, tail, n],
) -> Typed[names(tail), g]:
    match gs, d, place:
        case (Cons(_, rest), Added(old, prev, h, typed, _, _, _, _), Newest()):
            return transport(lambda c: Typed[c, g], aligned(rest, old, prev, h), typed)
        case (Cons(_, rest), Added(old, prev, h, _, _, _, _, _), Older(i, Refl(), site)):
            return admitted(rest, old, prev, h, g, tail, i, site)


def push(src: Terms, ctx: Terms, n: Nat, d: Fills(src, ctx, lambda i: Var(i + n)), a: Term) -> Fills(
    src, Cons(a, ctx), lambda i: Var(i + suc(n))
):
    return lambda i: lambda b: lambda at: as_type(
        sym(rename_subst(suc, lambda j: Var(j + n), b)),
        typed_shift(ctx, a, Var(i + n), subst(lambda j: Var(j + n), b), d(i)(b)(at)),
    )


def past(
    src: Terms, ctx: Terms, n: Nat, d: Fills(src, ctx, lambda i: Var(i + n)), ps: Terms, hs: Headers,
) -> Fills(src, signature(ctx, ps, hs), lambda i: Var(i + (n + count(hs)))):
    match hs:
        case Nil():
            return d
        case Cons(h, rest):
            return push(src, signature(ctx, ps, rest), n + count(rest), past(src, ctx, n, d, ps, rest), kind(ps, h, rest))


def include(gs: Groups, g: Group, tail: Groups, n: Nat, site: Site[gs, g, tail, n]) -> Fills(
    names(Cons(g, tail)), names(gs), lambda i: Var(i + n)
):
    match gs, site:
        case (Cons(_, _), Newest()):
            return variables(names(gs))
        case (Cons(h, more), Older(j, Refl(), prev)):
            return past(names(Cons(g, tail)), names(more), j, include(more, g, tail, j, prev), h.params, h.headers)


def locals_in(
    src: Terms, ctx: Terms, r: Rename, d: Fills(src, ctx, lambda i: Var(r(i))), ts: Terms,
) -> Fills(src, scope(ctx, ts), lambda i: Var(outside(ts, r(i)))):
    match ts:
        case Nil():
            return d
        case Cons(a, more):
            return locals_in(src, Cons(a, ctx), lambda i: suc(r(i)), lambda i: lambda b: lambda at: as_type(
                sym(rename_subst(suc, lambda j: Var(r(j)), b)),
                typed_shift(ctx, a, Var(r(i)), subst(lambda j: Var(r(j)), b), d(i)(b)(at)),
            ), more)


class Choice[cs: Constructors, index: Nat, c: Constructor](Data):
    pass


@dataclass(frozen=True)
class First[c: Constructor, more: Constructors](Choice[Cons(c, more), 0, c]):
    pass


@dataclass(frozen=True)
class Later[a: Constructor, more: Constructors, index: Nat, c: Constructor](Choice[Cons(a, more), suc(index), c]):
    previous: Choice[more, index, c]


def chosen(ctx: Terms, hs: Headers, cs: Constructors, ds: Checked(ctx, hs, cs), i: Nat, c: Constructor, w: Choice[cs, i, c]) -> One(
    ctx, c, at(hs, c.owner)
):
    match cs, w:
        case (Cons(_, _), First()):
            return ds.left
        case (Cons(_, more), Later(prev)):
            return chosen(ctx, hs, more, ds.right, i - 1, c, prev)


def last(
    ctx: Terms, ts: Terms, t: Term, level: Nat, ds: FieldsAt(ctx, append(ts, Cons(t, Nil())), level),
) -> Has[scope(ctx, ts), t, Sort(level)]:
    match ts:
        case Nil():
            return ds.left
        case Cons(a, more):
            return last(Cons(a, ctx), more, t, level, ds.right)


def actual(extra: Terms, n: Nat, args: Terms, i: Nat) -> Term:
    return bind(lambda j: Var(outside(extra, j + n)), args, i)


def specialize(extra: Terms, n: Nat, args: Terms, xs: Terms, t: Term) -> Term:
    return subst(lambda i: bind(lambda j: actual(extra, n, args, j), xs, i), t)


class Instance[gs: Groups, extra: Terms, slot: Nat, index: Nat](Data):
    pass


@dataclass(frozen=True)
class Applied[gs: Groups, extra: Terms, slot: Nat, index: Nat](Instance[gs, extra, slot, index]):
    group: Group
    tail: Groups
    offset: Nat
    site: Site[gs, group, tail, offset]
    ctor: Constructor
    selected: Choice[group.constructors, index, ctor]
    member: Header
    owner: Eq[at(group.headers, ctor.owner), Just(member)]
    position: Eq[slot, ctor.owner + offset]
    args: Terms
    params: Supplied(scope(names(gs), extra), lambda j: Var(outside(extra, j + offset)), parameters(group.params, group.headers), args)
    values: Terms
    fields: Supplied(scope(names(gs), extra), lambda j: actual(extra, offset, args, j), ctor.fields, values)


def result(gs: Groups, extra: Terms, slot: Nat, i: Nat, a: Instance[gs, extra, slot, i]) -> Term:
    return specialize(extra, a.offset, a.args, a.values, a.ctor.result)


def instantiated(gs: Groups, extra: Terms, slot: Nat, i: Nat, a: Instance[gs, extra, slot, i]) -> Fills(
    scope(context(names(a.tail), a.group.params, a.group.headers), a.ctor.fields),
    scope(names(gs), extra), lambda x: bind(lambda j: actual(extra, a.offset, a.args, j), a.values, x),
):
    g = a.group
    src = names(Cons(g, a.tail))
    ctx = scope(names(gs), extra)
    inc = include(gs, g, a.tail, a.offset, a.site)
    d = locals_in(src, names(gs), lambda j: j + a.offset, inc, extra)
    ps = fills(src, ctx, lambda j: Var(outside(extra, j + a.offset)), d,
               parameters(g.params, g.headers), a.args, a.params)
    return fills(context(names(a.tail), g.params, g.headers), ctx, lambda j: actual(extra, a.offset, a.args, j),
                 ps, a.ctor.fields, a.values, a.fields)


def result_type(gs: Groups, state: State[gs], extra: Terms, slot: Nat, i: Nat, a: Instance[gs, extra, slot, i]) -> Has[
    scope(names(gs), extra), result(gs, extra, slot, i, a), Sort(a.member.level)
]:
    g = a.group
    ctx = context(names(a.tail), g.params, g.headers)
    d = admitted(gs, state.ctx, state.library, state.history, g, a.tail, a.offset, a.site)
    one = chosen(ctx, g.headers, g.constructors, d.left.constructors, i, a.ctor, a.selected)
    ds = transport(lambda h: One(ctx, a.ctor, h), a.owner, one)
    dt = last(ctx, a.ctor.fields, a.ctor.result, a.member.level, ds)
    return typed_subst(
        scope(ctx, a.ctor.fields), scope(names(gs), extra),
        lambda x: bind(lambda j: actual(extra, a.offset, a.args, j), a.values, x),
        instantiated(gs, extra, slot, i, a), a.ctor.result, Sort(a.member.level), dt,
    )


def selected(
    p: Nat, hs: Headers, cs: Constructors, rs: Results(p, hs, cs), i: Nat, c: Constructor, w: Choice[cs, i, c],
) -> ReturnsTo(p, c, at(hs, c.owner)):
    match cs, w:
        case (Cons(_, _), First()):
            return rs.left
        case (Cons(_, more), Later(prev)):
            return selected(p, hs, more, rs.right, i - 1, c, prev)


def applied_width(s: Subst, ps: Terms) -> Eq[width(map_domains(s, ps)), width(ps)]:
    match ps:
        case Nil():
            return Refl()
        case Cons(_, more):
            return cong(suc, applied_width(lambda i: exts(s, i), more))


def skip(s: Subst, xs: Terms, n: Nat, e: Eq[width(xs), n], i: Nat) -> Eq[bind(s, xs, n + i), s(i)]:
    return trans(cong(lambda k: bind(s, xs, k), trans(add_comm(n, i), cong(lambda k: i + k, sym(e)))), older(s, xs, i))


def family_name(gs: Groups, extra: Terms, slot: Nat, i: Nat, a: Instance[gs, extra, slot, i]) -> Eq[
    specialize(extra, a.offset, a.args, a.values, Var(width(a.ctor.fields) + width(a.group.params) + a.ctor.owner)),
    Var(outside(extra, slot)),
]:
    ctx = scope(names(gs), extra)
    p = width(a.group.params)
    n = width(a.ctor.fields)
    j = a.ctor.owner
    ps = parameters(a.group.params, a.group.headers)
    same = trans(
        size(ctx, lambda x: Var(outside(extra, x + a.offset)), ps, a.args, a.params),
        applied_width(lambda x: Var(x + count(a.group.headers)), a.group.params),
    )
    k = size(ctx, lambda x: actual(extra, a.offset, a.args, x), a.ctor.fields, a.values, a.fields)
    return trans(
        cong(lambda z: bind(lambda x: actual(extra, a.offset, a.args, x), a.values, z), add_assoc(n, p, j)),
        trans(skip(lambda x: actual(extra, a.offset, a.args, x), a.values, n, k, p + j),
              trans(skip(lambda x: Var(outside(extra, x + a.offset)), a.args, p, same, j),
                    cong(lambda z: Var(outside(extra, z)), sym(a.position)))),
    )


def spine(s: Subst, t: Term, xs: Terms) -> Eq[subst(s, apply(t, xs)), apply(subst(s, t), replace(s, xs))]:
    match xs:
        case Nil():
            return Refl()
        case Cons(x, rest):
            return spine(s, App(t, x), rest)


def specialize_head(
    gs: Groups, extra: Terms, slot: Nat, i: Nat, a: Instance[gs, extra, slot, i],
    r: Result[width(a.group.params), a.ctor, a.member], s: Subst,
    same: Eq[subst(s, Var(width(a.ctor.fields) + width(a.group.params) + a.ctor.owner)), Var(outside(extra, slot))],
) -> Exists[Terms, lambda xs: Pars[subst(s, a.ctor.result), apply(Var(outside(extra, slot)), xs)]]:
    t = Var(width(a.ctor.fields) + width(a.group.params) + a.ctor.owner)
    e = trans(cong(lambda z: subst(s, z), sym(r.equation)), trans(
        spine(s, t, r.args), cong(lambda z: apply(z, replace(s, r.args)), same),
    ))
    return Pair(replace(s, r.args), transport(lambda z: Pars[subst(s, a.ctor.result), z], e, pars_subst(s, a.ctor.result, r.run)))


def instance_head(gs: Groups, state: State[gs], extra: Terms, slot: Nat, i: Nat, a: Instance[gs, extra, slot, i]) -> Exists[
    Terms, lambda xs: Pars[result(gs, extra, slot, i, a), apply(Var(outside(extra, slot)), xs)]
]:
    g = a.group
    p = width(g.params)
    d = admitted(gs, state.ctx, state.library, state.history, g, a.tail, a.offset, a.site)
    h = selected(p, g.headers, g.constructors, d.right, i, a.ctor, a.selected)
    r = transport(lambda o: ReturnsTo(p, a.ctor, o), a.owner, h)
    return specialize_head(gs, extra, slot, i, a, r, lambda x: bind(lambda j: actual(extra, a.offset, a.args, j), a.values, x),
                           family_name(gs, extra, slot, i, a))
