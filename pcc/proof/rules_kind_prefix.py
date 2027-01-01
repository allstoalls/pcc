"""A replayed older family exposes all its formal parameter binders.

This is a property of the signature. It is preserved when adjoining
the current siblings and passing any constructor or function binder.
"""
from __future__ import annotations

from pcc.proof.arithmetic import add_assoc, add_comm, suc_add
from pcc.proof.prelude import Cons, Empty, Eq, Nil, Refl, Tt, Unit, cong, subst as transport, sym, trans
from pcc.proof.rules_extraction import Added, Groups, History, Start, extend
from pcc.proof.rules_group_input import flag
from pcc.proof.rules_instance import applied_width
from pcc.proof.rules_mutual import Group, Headers, context, count, kind, parameters, signature
from pcc.proof.rules_observe import Frame, InScope, Library, Prior, Role, earlier, locate, under
from pcc.proof.rules_record import Terms, scope
from pcc.proof.rules_record_declaration import header
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_occurrence import append
from pcc.proof.rules_reduction import Part, Pars, prod_stays
from pcc.proof.rules_terms import Prod, Rename, Subst, Term, Var, ext, exts, first, put_in, rename, shift, subst
from pcc.proof.rules_typing import At, Here, There
from pcc.proof.runtime import Bool, Fn, Nat, Pi, Type, impossible, suc


def Prefix(n: Nat, k: Term) -> Type:
    match n, k:
        case (0, _):
            return Unit
        case (_, Prod(a, b)):
            return Prefix(n - 1, b)
        case _:
            return Empty


def renamed(n: Nat, k: Term, h: Prefix(n, k), r: Rename) -> Prefix(n, rename(r, k)):
    match n, k:
        case (0, _):
            return Tt()
        case (_, Prod(a, b)):
            return renamed(n - 1, b, h, lambda i: ext(r, i))
        case _:
            return impossible(h)


def replaced(n: Nat, k: Term, h: Prefix(n, k), s: Subst) -> Prefix(n, subst(s, k)):
    match n, k:
        case (0, _):
            return Tt()
        case (_, Prod(a, b)):
            return replaced(n - 1, b, h, lambda i: exts(s, i))
        case _:
            return impossible(h)


def reduced(n: Nat, k: Term, h: Prefix(n, k), j: Term, r: Pars[k, j]) -> Prefix(n, j):
    match n, k:
        case (0, _):
            return Tt()
        case (_, Prod(a, b)):
            match j, prod_stays(a, b, r):
                case (Prod(_, d), Part(_, tail)):
                    return reduced(n - 1, b, h, d, tail)
        case _:
            return impossible(h)


def header_prefix(ps: Terms, indices: Terms, level: Nat) -> Prefix(width(ps), header(append(ps, indices), level)):
    match ps:
        case Nil():
            return Tt()
        case Cons(a, rest):
            return header_prefix(rest, indices, level)


def Counted(r: Role, k: Term) -> Type:
    match r:
        case Prior(p, _, _):
            return Prefix(p, k)
        case _:
            return Unit


def shifted(r: Role, k: Term, d: Counted(r, k), t: Term, e: Eq[t, shift(k)]) -> Counted(r, t):
    match r:
        case Prior(p, _, _):
            return transport(lambda a: Prefix(p, a), sym(e), renamed(p, k, d, suc))
        case _:
            return Tt()


type Good[ctx: Terms, lookup: Fn[Nat, Role]] = Pi[Nat, lambda i: Pi[Term, lambda k: Fn[At[ctx, i, k], Counted(lookup(i), k)]]]


def cons(
    ctx: Terms, lookup: Fn[Nat, Role], d: Good[ctx, lookup], t: Term, new: Fn[Nat, Role],
    head: Counted(new(0), t), tail: Pi[Nat, lambda i: Eq[lookup(i), new(suc(i))]],
    x: Nat, k: Term, place: At[Cons(t, ctx), x, k],
) -> Counted(new(x), k):
    match x, place:
        case (0, Here(e)):
            return shifted(new(0), t, head, k, e)
        case (_, There(b, prev, e)):
            return transport(lambda r: Counted(r, k), tail(x - 1), shifted(lookup(x - 1), b, d(x - 1)(b)(prev), k, e))


type LibraryOK[ctx: Terms, lib: Library] = Good[ctx, lambda i: earlier(lib, i)]


def publish_ok(
    ctx: Terms, lib: Library, d: LibraryOK[ctx, lib], ps: Terms, hs: Headers, pos: Fn[Nat, Bool],
) -> LibraryOK[signature(ctx, ps, hs), extend(lib, width(ps), hs, pos)]:
    match hs:
        case Nil():
            return d
        case Cons(h, rest):
            p = width(ps)
            s = signature(ctx, ps, rest)
            known = publish_ok(ctx, lib, d, ps, rest, pos)
            first = renamed(p, header(append(ps, h.indices), h.level), header_prefix(ps, h.indices, h.level),
                            lambda i: i + count(rest))
            return lambda i: lambda k: lambda place: cons(
                s, lambda j: earlier(extend(lib, p, rest, pos), j), known, kind(ps, h, rest),
                lambda j: earlier(extend(lib, p, hs, pos), j), first, lambda j: Refl(), i, k, place,
            )


def empty(lib: Library, i: Nat, k: Term, place: At[Nil(), i, k]) -> Counted(earlier(lib, i), k):
    return impossible(place)


def history(gs: Groups, ctx: Terms, lib: Library, h: History[gs, ctx, lib]) -> LibraryOK[ctx, lib]:
    match gs, h:
        case (Nil(), Start()):
            return lambda i: lambda k: lambda place: empty(lib, i, k, place)
        case (Cons(g, more), Added(old, prev, past, _, tables, _, names, stored)):
            known = publish_ok(old, prev, history(more, old, prev, past), g.params, g.headers,
                               lambda i: flag(old, prev, g, width(g.params), 0, tables.parameters, i))
            return transport(lambda c: LibraryOK[c, lib], sym(names),
                             transport(lambda book: LibraryOK[signature(old, g.params, g.headers), book], sym(stored), known))


def siblings(ctx: Terms, lib: Library, d: LibraryOK[ctx, lib], ps: Terms, hs: Headers) -> Good[
    signature(ctx, ps, hs), lambda i: locate(0, hs, lib, i)
]:
    match hs:
        case Nil():
            return d
        case Cons(h, rest):
            return lambda i: lambda k: lambda place: cons(
                signature(ctx, ps, rest), lambda j: locate(0, rest, lib, j), siblings(ctx, lib, d, ps, rest),
                kind(ps, h, rest), lambda j: locate(0, hs, lib, j), Tt(), lambda j: Refl(), i, k, place,
            )


type In[ctx: Terms, hs: Headers, lib: Library, n: Nat] = Good[ctx, lambda i: locate(n, hs, lib, i)]


def locals_in(ctx: Terms, hs: Headers, lib: Library, n: Nat, d: In[ctx, hs, lib, n], ts: Terms) -> In[
    scope(ctx, ts), hs, lib, n + width(ts)
]:
    match ts:
        case Nil():
            return d
        case Cons(a, more):
            return transport(lambda m: In[scope(ctx, ts), hs, lib, m], suc_add(n, width(more)), locals_in(
                Cons(a, ctx), hs, lib, suc(n),
                lambda i: lambda k: lambda p: cons(ctx, lambda j: locate(n, hs, lib, j), d, a,
                                                   lambda j: locate(suc(n), hs, lib, j), Tt(), lambda j: Refl(), i, k, p),
                more,
            ))


type Correct[f: Frame] = In[f.ctx, f.headers, f.library, f.depth + f.params]


def enter(f: Frame, d: Correct[f], ds: Terms) -> Correct[under(f, ds)]:
    return transport(
        lambda n: In[scope(f.ctx, ds), f.headers, f.library, n],
        trans(add_assoc(f.depth, f.params, width(ds)), trans(
            cong(lambda i: f.depth + i, add_comm(f.params, width(ds))), sym(add_assoc(f.depth, width(ds), f.params))
        )), locals_in(f.ctx, f.headers, f.library, f.depth + f.params, d, ds),
    )


def initial(outer: Terms, lib: Library, d: LibraryOK[outer, lib], g: Group, target: Nat) -> Correct[
    InScope(context(outer, g.params, g.headers), width(g.params), g.headers, lib, 0, target)
]:
    seen = siblings(outer, lib, d, g.params, g.headers)
    fresh = locals_in(signature(outer, g.params, g.headers), g.headers, lib, 0, seen, parameters(g.params, g.headers))
    return transport(lambda n: In[context(outer, g.params, g.headers), g.headers, lib, 0 + n],
                     applied_width(lambda i: Var(i + count(g.headers)), g.params), fresh)


def consume(n: Nat, k: Term, h: Prefix(suc(n), k), a: Term, b: Term, r: Pars[k, Prod(a, b)], x: Term) -> Prefix(n, put_in(b, x)):
    return replaced(n, b, reduced(suc(n), k, h, Prod(a, b), r), lambda i: first(x, i))
