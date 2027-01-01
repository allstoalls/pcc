"""Comparing lambda terms with annotations erased, keeping product domains."""
from __future__ import annotations
from pcc.proof.prelude import And, Both, Empty, Eq, Pair, Refl, Tt, Unit, cong, sym, trans
from pcc.proof.rules_extensional import (
    EApp, EBase, EBeta, EEta, ELam, ENum, EProd, ERec, ESort, ESucc, EUnfold, EVar, EZero, Next, Path, Related, Step, Stop,
    along, change, rename_step, still, substitute, then, through, turn,
)
from pcc.proof.rules_reduction import (
    Alike, Go, Meet, Par, ParApp, ParBeta, ParLam, ParNum, ParProd, ParRec, ParRecSucc, ParRecZero, ParSort, ParSucc, ParVar, ParZero,
    Pars, Stay, target,
)
from pcc.proof.rules_terms import (
    App, Lam, Num, Prod, Rec, Rename, Sort, Subst, Succ, Term, Var, Zero, ext, exts, first, put_in, rename, same_app, same_lam,
    same_prod, same_rec, shift, subst, subst_cong,
)
from pcc.proof.runtime import Nat, Type, impossible, suc


def erase(t: Term) -> Term:
    match t:
        case Var(x):
            return Var(x)
        case Sort(i):
            return Sort(i)
        case Prod(a, b):
            return Prod(erase(a), erase(b))
        case Lam(_, b):
            return Lam(Num(), erase(b))
        case App(f, a):
            return App(erase(f), erase(a))
        case Num():
            return Num()
        case Zero():
            return Zero()
        case Succ(k):
            return Succ(erase(k))
        case Rec(p, z, s, k):
            return Rec(erase(p), erase(z), erase(s), erase(k))


def erase_rename(r: Rename, t: Term) -> Eq[erase(rename(r, t)), rename(r, erase(t))]:
    match t:
        case Prod(a, b):
            return same_prod(erase_rename(r, a), erase_rename(lambda i: ext(r, i), b))
        case Lam(_, b):
            return same_lam(Refl(), erase_rename(lambda i: ext(r, i), b))
        case App(f, a):
            return same_app(erase_rename(r, f), erase_rename(r, a))
        case Succ(k):
            return cong(Succ, erase_rename(r, k))
        case Rec(p, z, s, k):
            return same_rec(erase_rename(r, p), erase_rename(r, z), erase_rename(r, s), erase_rename(r, k))
        case _:
            return Refl()


def erase_exts(s: Subst, i: Nat) -> Eq[erase(exts(s, i)), exts(lambda x: erase(s(x)), i)]:
    match i:
        case 0:
            return Refl()
        case _:
            return erase_rename(suc, s(i - 1))


def erase_body(s: Subst, b: Term, e: Eq[erase(subst(lambda i: exts(s, i), b)), subst(lambda i: erase(exts(s, i)), erase(b))]) -> Eq[
    erase(subst(lambda i: exts(s, i), b)), subst(lambda i: exts(lambda x: erase(s(x)), i), erase(b))
]:
    return trans(e, subst_cong(
        lambda i: erase(exts(s, i)), lambda i: exts(lambda x: erase(s(x)), i), lambda i: erase_exts(s, i), erase(b)
    ))


def erase_subst(s: Subst, t: Term) -> Eq[erase(subst(s, t)), subst(lambda x: erase(s(x)), erase(t))]:
    match t:
        case Prod(a, b):
            return same_prod(erase_subst(s, a), erase_body(s, b, erase_subst(lambda i: exts(s, i), b)))
        case Lam(_, b):
            return same_lam(Refl(), erase_body(s, b, erase_subst(lambda i: exts(s, i), b)))
        case App(f, a):
            return same_app(erase_subst(s, f), erase_subst(s, a))
        case Succ(k):
            return cong(Succ, erase_subst(s, k))
        case Rec(p, z, r, k):
            return same_rec(erase_subst(s, p), erase_subst(s, z), erase_subst(s, r), erase_subst(s, k))
        case _:
            return Refl()


def erase_first(a: Term, i: Nat) -> Eq[erase(first(a, i)), first(erase(a), i)]:
    match i:
        case 0:
            return Refl()
        case _:
            return Refl()


def erase_put(b: Term, a: Term) -> Eq[erase(put_in(b, a)), put_in(erase(b), erase(a))]:
    return trans(erase_subst(lambda i: first(a, i), b), subst_cong(
        lambda i: erase(first(a, i)), lambda i: first(erase(a), i), lambda i: erase_first(a, i), erase(b)
    ))


def embed(t: Term, u: Term, r: Par[t, u]) -> Step[erase(t), erase(u)]:
    match t, r, u:
        case (Var(_), ParVar(), _):
            return EVar()
        case (Sort(_), ParSort(), _):
            return ESort()
        case (Prod(a, b), ParProd(p, q), Prod(c, d)):
            return EProd(embed(a, c, p), embed(b, d, q))
        case (Lam(_, b), ParLam(_, q), Lam(_, d)):
            return ELam(ENum(), embed(b, d, q))
        case (App(f, a), ParApp(p, q), App(g, b)):
            return EApp(embed(f, g, p), embed(a, b, q))
        case (App(Lam(_, b), a), ParBeta(p, q), _):
            match target(b, p), target(a, q):
                case (Pair(d, Refl()), Pair(c, Refl())):
                    return EBeta(erase(d), erase(c), embed(b, d, p), embed(a, c, q), erase_put(d, c))
        case (Num(), ParNum(), _):
            return ENum()
        case (Zero(), ParZero(), _):
            return EZero()
        case (Succ(k), ParSucc(p), Succ(j)):
            return ESucc(embed(k, j, p))
        case (Rec(p, z, s, k), ParRec(a, b, c, d), Rec(q, y, v, j)):
            return ERec(embed(p, q, a), embed(z, y, b), embed(s, v, c), embed(k, j, d))
        case (Rec(_, z, _, _), ParRecZero(x), _):
            return EBase(embed(z, u, x))
        case (Rec(p, z, s, Succ(k)), ParRecSucc(a, b, c, d), App(_, Rec(q, y, v, j))):
            return EUnfold(erase(q), erase(y), erase(v), erase(j), embed(p, q, a), embed(z, y, b), embed(s, v, c), embed(k, j, d), Refl())


def embed_path(t: Term, u: Term, r: Pars[t, u]) -> Path[erase(t), erase(u)]:
    match r:
        case Stay():
            return Stop()
        case Go(head, tail):
            match target(t, head):
                case Pair(k, Refl()):
                    return Next(erase(k), embed(t, k, head), embed_path(k, u, tail))


type Ext[t: Term, u: Term] = Related[erase(t), erase(u)]


def beta(t: Term, u: Term, e: Alike[t, u]) -> Ext[t, u]:
    match e:
        case Meet(k, x, y):
            return Pair(erase(k), Both(embed_path(t, k, x), embed_path(u, k, y)))


# -- moving a comparison under a context -------------------------------------


def path_subst(s: Subst, t: Term, u: Term, r: Path[t, u]) -> Path[subst(s, t), subst(s, u)]:
    match r:
        case Stop():
            return Stop()
        case Next(k, head, tail):
            return Next(subst(s, k), substitute(s, s, lambda i: still(s(i)), t, k, head), path_subst(s, k, u, tail))


def path_rename(r: Rename, t: Term, u: Term, p: Path[t, u]) -> Path[rename(r, t), rename(r, u)]:
    match p:
        case Stop():
            return Stop()
        case Next(k, head, tail):
            return Next(rename(r, k), rename_step(r, t, k, head), path_rename(r, k, u, tail))


def adjust[t: Term, u: Term, a: Term, b: Term](x: Eq[t, a], y: Eq[u, b], e: Related[a, b]) -> Related[t, u]:
    match x, y:
        case Refl(), Refl():
            return e


def ext_subst(s: Subst, t: Term, u: Term, e: Ext[t, u]) -> Ext[subst(s, t), subst(s, u)]:
    match e:
        case Pair(k, Both(x, y)):
            return adjust(erase_subst(s, t), erase_subst(s, u), Pair(subst(lambda i: erase(s(i)), k), Both(
                path_subst(lambda i: erase(s(i)), erase(t), k, x), path_subst(lambda i: erase(s(i)), erase(u), k, y)
            )))


def ext_rename(r: Rename, t: Term, u: Term, e: Ext[t, u]) -> Ext[rename(r, t), rename(r, u)]:
    match e:
        case Pair(k, Both(x, y)):
            return adjust(erase_rename(r, t), erase_rename(r, u), Pair(rename(r, k), Both(
                path_rename(r, erase(t), k, x), path_rename(r, erase(u), k, y)
            )))


def path_arg[t: Term, u: Term](q: Term, r: Path[t, u]) -> Path[App(q, t), App(q, u)]:
    match r:
        case Stop():
            return Stop()
        case Next(k, head, tail):
            return Next(App(q, k), EApp(still(q), head), path_arg(q, tail))


def path_fn[t: Term, u: Term](m: Term, r: Path[t, u]) -> Path[App(t, m), App(u, m)]:
    match r:
        case Stop():
            return Stop()
        case Next(k, head, tail):
            return Next(App(k, m), EApp(head, still(m)), path_fn(m, tail))


def ext_argument(q: Term, t: Term, u: Term, e: Ext[t, u]) -> Ext[App(q, t), App(q, u)]:
    match e:
        case Pair(k, Both(x, y)):
            return Pair(App(erase(q), k), Both(path_arg(erase(q), x), path_arg(erase(q), y)))


def ext_application(f: Term, g: Term, t: Term, u: Term, one: Ext[f, g], two: Ext[t, u]) -> Ext[App(f, t), App(g, u)]:
    match one, two:
        case (Pair(h, Both(a, b)), Pair(k, Both(x, y))):
            return Pair(App(h, k), Both(
                then(path_fn(erase(t), a), path_arg(h, x)), then(path_fn(erase(u), b), path_arg(h, y))
            ))


def path_lam[t: Term, u: Term](r: Path[t, u]) -> Path[Lam(Num(), t), Lam(Num(), u)]:
    match r:
        case Stop():
            return Stop()
        case Next(k, head, tail):
            return Next(Lam(Num(), k), ELam(ENum(), head), path_lam(tail))


def ext_lambda(a: Term, b: Term, t: Term, u: Term, e: Ext[t, u]) -> Ext[Lam(a, t), Lam(b, u)]:
    match e:
        case Pair(k, Both(x, y)):
            return Pair(Lam(Num(), k), Both(path_lam(x), path_lam(y)))


def contract(f: Term) -> Step[erase(Lam(Num(), App(shift(f), Var(0)))), erase(f)]:
    return EEta(erase(f), erase_rename(suc, f), change(erase_rename(suc, f), still(erase(shift(f)))))


def reflect(f: Term, g: Term, e: Ext[App(shift(f), Var(0)), App(shift(g), Var(0))]) -> Ext[f, g]:
    """Comparison after a fresh application entails comparison of the functions."""
    return through(
        erase(Lam(Num(), App(shift(f), Var(0)))), turn(along(erase(f), contract(f))),
        through(erase(Lam(Num(), App(shift(g), Var(0)))), ext_lambda(Num(), Num(), App(shift(f), Var(0)), App(shift(g), Var(0)), e), along(erase(g), contract(g))),
    )


# -- the type heads that cannot disappear -----------------------------------


def sort_path(i: Nat, t: Term, p: Path[Sort(i), t]) -> Eq[t, Sort(i)]:
    match p:
        case Stop():
            return Refl()
        case Next(_, ESort(), tail):
            return sort_path(i, t, tail)


def num_path(t: Term, p: Path[Num(), t]) -> Eq[t, Num()]:
    match p:
        case Stop():
            return Refl()
        case Next(_, ENum(), tail):
            return num_path(t, tail)


def var_path(i: Nat, t: Term, p: Path[Var(i), t]) -> Eq[t, Var(i)]:
    match p:
        case Stop():
            return Refl()
        case Next(_, EVar(), tail):
            return var_path(i, t, tail)


def ProdPath(a: Term, b: Term, t: Term) -> Type:
    match t:
        case Prod(c, d):
            return And[Path[a, c], Path[b, d]]
        case _:
            return Empty


def product_path(a: Term, b: Term, t: Term, p: Path[Prod(a, b), t]) -> ProdPath(a, b, t):
    match p:
        case Stop():
            return Both(Stop(), Stop())
        case Next(Prod(c, d), EProd(x, y), tail):
            match t, product_path(c, d, t, tail):
                case (Prod(_, _), Both(one, two)):
                    return Both(Next(c, x, one), Next(d, y, two))
                case (_, bad):
                    return impossible(bad)


def ext_products(a: Term, b: Term, c: Term, d: Term, e: Ext[Prod(a, b), Prod(c, d)]) -> And[Ext[a, c], Ext[b, d]]:
    match e:
        case Pair(k, Both(x, y)):
            match k, product_path(erase(a), erase(b), k, x), product_path(erase(c), erase(d), k, y):
                case (Prod(p, q), Both(one, two), Both(three, four)):
                    return Both(Pair(p, Both(one, three)), Pair(q, Both(two, four)))
                case (_, bad, _):
                    return impossible(bad)


def ext_sorts(i: Nat, j: Nat, e: Ext[Sort(i), Sort(j)]) -> Eq[Sort(i), Sort(j)]:
    match e:
        case Pair(k, Both(x, y)):
            return trans(sym(sort_path(i, k, x)), sort_path(j, k, y))


def apart_sort_prod(i: Nat, a: Term, b: Term, e: Ext[Sort(i), Prod(a, b)]) -> Empty:
    match e:
        case Pair(k, Both(x, y)):
            match sort_path(i, k, x):
                case Refl():
                    return product_path(erase(a), erase(b), k, y)


def apart_num_prod(a: Term, b: Term, e: Ext[Num(), Prod(a, b)]) -> Empty:
    match e:
        case Pair(k, Both(x, y)):
            match num_path(k, x):
                case Refl():
                    return product_path(erase(a), erase(b), k, y)


def apart_num_sort(i: Nat, e: Ext[Num(), Sort(i)]) -> Empty:
    match e:
        case Pair(k, Both(x, y)):
            match num_path(k, x):
                case Refl():
                    bad = sort_path(i, k, y)
                    return impossible(bad)


def Blocked(t: Term) -> Type:
    """A variable at the head, possibly waiting under applications or recursion."""
    match t:
        case Var(_):
            return Unit
        case App(f, _):
            return Blocked(f)
        case Rec(_, _, _, n):
            return Blocked(n)
        case _:
            return Empty


def still_blocked(t: Term, u: Term, h: Blocked(t), r: Step[t, u]) -> Blocked(u):
    match t, r, u:
        case (Var(_), EVar(), _):
            return Tt()
        case (App(f, _), EApp(x, _), App(g, _)):
            return still_blocked(f, g, h, x)
        case (Rec(_, _, _, n), ERec(_, _, _, x), Rec(_, _, _, m)):
            return still_blocked(n, m, h, x)
        case _:
            return impossible(h)


def blocked_path(t: Term, u: Term, h: Blocked(t), p: Path[t, u]) -> Blocked(u):
    match p:
        case Stop():
            return h
        case Next(k, x, y):
            return blocked_path(k, u, still_blocked(t, k, h, x), y)


def blocked_sort(t: Term, i: Nat, h: Blocked(erase(t)), e: Ext[t, Sort(i)]) -> Empty:
    match e:
        case Pair(k, Both(x, y)):
            match sort_path(i, k, y):
                case Refl():
                    return blocked_path(erase(t), k, h, x)


def blocked_num(t: Term, h: Blocked(erase(t)), e: Ext[t, Num()]) -> Empty:
    match e:
        case Pair(k, Both(x, y)):
            match num_path(k, y):
                case Refl():
                    return blocked_path(erase(t), k, h, x)


def blocked_prod(t: Term, a: Term, b: Term, h: Blocked(erase(t)), e: Ext[t, Prod(a, b)]) -> Empty:
    match e:
        case Pair(k, Both(x, y)):
            match k, product_path(erase(a), erase(b), k, y):
                case (Prod(_, _), _):
                    return blocked_path(erase(t), k, h, x)
                case (_, bad):
                    return impossible(bad)


def across(a: Term, b: Term, c: Term, d: Term, one: Alike[a, c], same_types: Ext[a, b], two: Alike[b, d]) -> Ext[c, d]:
    return through(erase(a), turn(beta(a, c, one)), through(erase(b), same_types, beta(b, d, two)))
