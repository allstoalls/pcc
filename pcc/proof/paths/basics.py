"""Paths as equalities: the usual laws, numbers, truth values and sums."""

from __future__ import annotations

from pcc.proof.paths.runtime import Data, Fn, Path, Pi, Sigma, Type, comp, transport


# -- laws of equality -------------------------------------------------------------

def refl[A: Type](x: A) -> Path[A, x, x]:
    return lambda i: x


def sym[A: Type, x: A, y: A](p: Path[A, x, y]) -> Path[A, y, x]:
    return lambda i: p(~i)


def trans[A: Type, x: A, y: A, z: A](p: Path[A, x, y], q: Path[A, y, z]) -> Path[A, x, z]:
    return lambda i: comp(A, p(i), {i == 0: x, i == 1: lambda j: q(j)})


def cong[A: Type, B: Type, x: A, y: A](f: Fn[A, B], p: Path[A, x, y]) -> Path[B, f(x), f(y)]:
    return lambda i: f(p(i))


def subst[A: Type, x: A, y: A](P: Fn[A, Type], p: Path[A, x, y], u: P(x)) -> P(y):
    return transport(lambda i: P(p(i)), u)


def cast[A: Type, B: Type](p: Path[Type, A, B], x: A) -> B:
    return transport(lambda i: p(i), x)


def funext[A: Type, B: Fn[A, Type]](
    f: Pi[A, lambda x: B(x)], g: Pi[A, lambda x: B(x)], p: Pi[A, lambda x: Path[B(x), f(x), g(x)]]
) -> Path[Pi[A, lambda x: B(x)], f, g]:
    """Functions that agree everywhere are equal."""
    return lambda i: lambda x: p(x, i)


def singleton[A: Type, x: A, y: A](p: Path[A, x, y]) -> Path[Sigma[A, lambda z: Path[A, x, z]], (x, refl(x)), (y, p)]:
    """An end that may move can be pulled back along its path."""
    return lambda i: (p(i), lambda j: p(i & j))


def path_induction[A: Type, x: A](
    P: Pi[A, lambda y: Fn[Path[A, x, y], Type]], base: P(x, refl(x)), y: A, p: Path[A, x, y]
) -> P(y, p):
    """What holds of the constant path holds of every path from the same start."""
    return transport(lambda i: P(p(i), lambda j: p(i & j)), base)


def trans_refl[A: Type, x: A, y: A](p: Path[A, x, y]) -> Path[Path[A, x, y], trans(p, refl(y)), p]:
    return lambda k, i: comp(A, p(i), {i == 0: x, i == 1: y, k == 1: p(i)})


def trans_sym[A: Type, x: A, y: A](p: Path[A, x, y]) -> Path[Path[A, x, x], trans(p, sym(p)), refl(x)]:
    return lambda k, i: comp(A, p(i & ~k), {i == 0: x, i == 1: lambda j: p(~j & ~k), k == 1: x})


# -- contractible types, propositions and sets --------------------------------------

def is_contr(A: Type) -> Type:
    return Sigma[A, lambda c: Pi[A, lambda z: Path[A, c, z]]]


def is_prop(A: Type) -> Type:
    return Pi[A, lambda x: Pi[A, lambda y: Path[A, x, y]]]


def is_set(A: Type) -> Type:
    return Pi[A, lambda x: Pi[A, lambda y: is_prop(Path[A, x, y])]]


def prop_is_set[A: Type](h: is_prop(A)) -> is_set(A):
    return lambda a, b, p, q: lambda j, i: comp(
        A, a, {
            i == 0: lambda k: h(a, a, k), i == 1: lambda k: h(a, b, k),
            j == 0: lambda k: h(a, p(i), k), j == 1: lambda k: h(a, q(i), k),
        }
    )


def contr_is_prop[A: Type](h: is_contr(A)) -> is_prop(A):
    return lambda x, y: trans(sym(h[1](x)), h[1](y))


# -- plain data -------------------------------------------------------------------

class Empty(Data):
    pass


class Unit(Data):
    pass


class Tt(Unit):
    pass


class Bool(Data):
    pass


class No(Bool):
    pass


class Yes(Bool):
    pass


class Nat(Data):
    pass


class Zero(Nat):
    pass


class Suc(Nat):
    before: Nat


class Or[A: Type, B: Type](Data):
    pass


class Inl[A: Type, B: Type](Or[A, B]):
    left: A


class Inr[A: Type, B: Type](Or[A, B]):
    right: B


def absurd[A: Type](x: Empty) -> A:
    match x:
        case _:
            pass


def flip(b: Bool) -> Bool:
    match b:
        case No():
            return Yes()
        case Yes():
            return No()


def flip_twice(b: Bool) -> Path[Bool, flip(flip(b)), b]:
    match b:
        case No():
            return refl(No())
        case Yes():
            return refl(Yes())


def add(m: Nat, n: Nat) -> Nat:
    match n:
        case Zero():
            return m
        case Suc(k):
            return Suc(add(m, k))


def add_zero(n: Nat) -> Path[Nat, add(0, n), n]:
    match n:
        case Zero():
            return refl(0)
        case Suc(k):
            return cong(lambda x: Suc(x), add_zero(k))


def add_suc(m: Nat, n: Nat) -> Path[Nat, add(Suc(m), n), Suc(add(m, n))]:
    match n:
        case Zero():
            return refl(Suc(m))
        case Suc(k):
            return cong(lambda x: Suc(x), add_suc(m, k))


def add_comm(m: Nat, n: Nat) -> Path[Nat, add(m, n), add(n, m)]:
    match n:
        case Zero():
            return sym(add_zero(m))
        case Suc(k):
            return trans(cong(lambda x: Suc(x), add_comm(m, k)), sym(add_suc(k, m)))
