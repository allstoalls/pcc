"""Equivalent types are equal, and the equality computes.

``ua`` makes a path of types from an equivalence; carrying a value along the
path applies the equivalence, as ``ua_beta`` says. ``equivalences_contract``
is the univalence axiom, here a theorem: a type together with an equivalence
to ``B`` is the same as ``B`` with the identity.
"""

from __future__ import annotations

from pcc.proof.paths.basics import (
    Bool, cast, flip, flip_twice, is_contr, is_prop, path_induction, refl, sym, trans,
)
from pcc.proof.paths.runtime import (
    Fn, Glue, Path, Pi, Sigma, Type, comp, fill, glue, transport, unglue,
)


def fiber[A: Type, B: Type](f: Fn[A, B], y: B) -> Type:
    """Where ``f`` takes the value ``y``."""
    return Sigma[A, lambda x: Path[B, y, f(x)]]


def is_equiv[A: Type, B: Type](f: Fn[A, B]) -> Type:
    return Pi[B, lambda y: is_contr(fiber(f, y))]


def Equiv(A: Type, B: Type) -> Type:
    """Functions that take each value at exactly one place."""
    return Sigma[Fn[A, B], lambda f: is_equiv(f)]


def id_equiv(A: Type) -> Equiv[A, A]:
    return (lambda x: x, lambda y: ((y, refl(y)), lambda z: lambda i: (z[1](i), lambda j: z[1](i & j))))


# -- univalence ---------------------------------------------------------------------

def ua[A: Type, B: Type](e: Equiv[A, B]) -> Path[Type, A, B]:
    return lambda i: Glue[B, {i == 0: (A, e), i == 1: (B, id_equiv(B))}]


def ua_beta[A: Type, B: Type](e: Equiv[A, B], x: A) -> Path[B, cast(ua(e), x), e[0](x)]:
    """What lies under the way of ``x`` along the path goes from one value to the other."""
    return sym(lambda i: unglue(
        fill(lambda i: ua(e)(i), x, {}, i), Glue[B, {i == 0: (A, e), i == 1: (B, id_equiv(B))}]
    ))


def equivalences_contract(B: Type) -> is_contr(Sigma[Type, lambda X: Equiv[X, B]]):
    return ((B, id_equiv(B)), lambda w: lambda i: (
        Glue[B, {i == 0: (B, id_equiv(B)), i == 1: (w[0], w[1])}],
        (
            lambda x: unglue(x, Glue[B, {i == 0: (B, id_equiv(B)), i == 1: (w[0], w[1])}]),
            lambda b: (
                (
                    glue(
                        comp(B, b, {i == 0: b, i == 1: lambda k: w[1][1](b)[0][1](k)}),
                        {i == 0: b, i == 1: w[1][1](b)[0][0]},
                    ),
                    lambda j: fill(B, b, {i == 0: b, i == 1: lambda k: w[1][1](b)[0][1](k)}, j),
                ),
                lambda z: lambda m: (
                    glue(
                        comp(B, b, {
                            i == 0: lambda k: z[1](m & k),
                            i == 1: lambda k: w[1][1](b)[1](z)(m)[1](k),
                            m == 0: lambda k: fill(
                                B, b, {i == 0: b, i == 1: lambda k: w[1][1](b)[0][1](k)}, k
                            ),
                            m == 1: lambda k: z[1](k),
                        }),
                        {i == 0: z[1](m), i == 1: w[1][1](b)[1](z)(m)[0]},
                    ),
                    lambda j: fill(B, b, {
                        i == 0: lambda k: z[1](m & k),
                        i == 1: lambda k: w[1][1](b)[1](z)(m)[1](k),
                        m == 0: lambda k: fill(B, b, {i == 0: b, i == 1: lambda k: w[1][1](b)[0][1](k)}, k),
                        m == 1: lambda k: z[1](k),
                    }, j),
                ),
            ),
        ),
    ))


# -- equivalences from maps back and forth ---------------------------------------------

def same_place[A: Type, B: Type](
    f: Fn[A, B], g: Fn[B, A], s: Pi[B, lambda y: Path[B, f(g(y)), y]], t: Pi[A, lambda x: Path[A, g(f(x)), x]],
    y: B, one: fiber(f, y), two: fiber(f, y),
) -> Path[fiber(f, y), one, two]:
    """``f`` takes ``y`` at one place only, if ``g`` leads back from both sides.

    Both places are joined to ``g(y)``; the square between the two ways is
    then carried to ``B`` and straightened with ``s``.
    """
    return lambda i: (
        comp(A, g(y), {
            i == 0: lambda j: comp(A, g(one[1](j)), {j == 0: g(y), j == 1: lambda k: t(one[0])(k)}),
            i == 1: lambda j: comp(A, g(two[1](j)), {j == 0: g(y), j == 1: lambda k: t(two[0])(k)}),
        }),
        lambda j: comp(
            B,
            f(comp(
                A,
                fill(A, g(y), {
                    i == 0: lambda j: comp(A, g(one[1](j)), {j == 0: g(y), j == 1: lambda k: t(one[0])(k)}),
                    i == 1: lambda j: comp(A, g(two[1](j)), {j == 0: g(y), j == 1: lambda k: t(two[0])(k)}),
                }, j),
                {
                    i == 0: lambda k: fill(
                        A, g(one[1](j)), {j == 0: g(y), j == 1: lambda k: t(one[0])(k)}, ~k
                    ),
                    i == 1: lambda k: fill(
                        A, g(two[1](j)), {j == 0: g(y), j == 1: lambda k: t(two[0])(k)}, ~k
                    ),
                    j == 0: g(y),
                    j == 1: lambda k: t(comp(A, g(y), {
                        i == 0: lambda j: comp(A, g(one[1](j)), {j == 0: g(y), j == 1: lambda k: t(one[0])(k)}),
                        i == 1: lambda j: comp(A, g(two[1](j)), {j == 0: g(y), j == 1: lambda k: t(two[0])(k)}),
                    }))(~k),
                },
            )),
            {
                i == 0: lambda k: s(one[1](j))(k),
                i == 1: lambda k: s(two[1](j))(k),
                j == 0: lambda k: s(y)(k),
                j == 1: lambda k: s(f(comp(A, g(y), {
                    i == 0: lambda j: comp(A, g(one[1](j)), {j == 0: g(y), j == 1: lambda k: t(one[0])(k)}),
                    i == 1: lambda j: comp(A, g(two[1](j)), {j == 0: g(y), j == 1: lambda k: t(two[0])(k)}),
                })))(k),
            },
        ),
    )


def iso_to_equiv[A: Type, B: Type](
    f: Fn[A, B], g: Fn[B, A], s: Pi[B, lambda y: Path[B, f(g(y)), y]], t: Pi[A, lambda x: Path[A, g(f(x)), x]]
) -> Equiv[A, B]:
    return (f, lambda y: ((g(y), sym(s(y))), same_place(f, g, s, t, y, (g(y), sym(s(y))))))


def flip_equiv() -> Equiv[Bool, Bool]:
    return iso_to_equiv(flip, flip, flip_twice, flip_twice)


# -- paths of types are equivalences -------------------------------------------------------

def path_to_equiv[A: Type, B: Type](p: Path[Type, A, B]) -> Equiv[A, B]:
    return transport(lambda i: Equiv[A, p(i)], id_equiv(A))


def path_to_equiv_refl(A: Type) -> Path[Equiv[A, A], path_to_equiv(refl(A)), id_equiv(A)]:
    return sym(lambda i: fill(Equiv[A, A], id_equiv(A), {}, i))


def ua_id(A: Type) -> Path[Path[Type, A, A], ua(id_equiv(A)), refl(A)]:
    return lambda k: lambda i: Glue[A, {i == 0: (A, id_equiv(A)), i == 1: (A, id_equiv(A)), k == 1: (A, id_equiv(A))}]


def equiv_induction[B: Type](
    P: Pi[Type, lambda X: Fn[Equiv[X, B], Type[1]]], base: P(B, id_equiv(B)), A: Type, e: Equiv[A, B]
) -> P(A, e):
    """What holds of the identity holds of every equivalence."""
    return transport(
        lambda i: P(equivalences_contract(B)[1]((A, e))(i)[0], equivalences_contract(B)[1]((A, e))(i)[1]), base
    )


def path_to_equiv_ua[A: Type, B: Type](e: Equiv[A, B]) -> Path[Equiv[A, B], path_to_equiv(ua(e)), e]:
    return equiv_induction(
        lambda X, e: Path[Equiv[X, B], path_to_equiv(ua(e)), e],
        trans(lambda i: path_to_equiv(ua_id(B)(i)), path_to_equiv_refl(B)),
        A, e,
    )


def ua_path_to_equiv[A: Type, B: Type](p: Path[Type, A, B]) -> Path[Path[Type, A, B], ua(path_to_equiv(p)), p]:
    return path_induction(
        lambda X, p: Path[Path[Type, A, X], ua(path_to_equiv(p)), p],
        trans(lambda i: ua(path_to_equiv_refl(A)(i)), ua_id(A)),
        B, p,
    )


def univalence(A: Type, B: Type) -> Equiv[Path[Type, A, B], Equiv[A, B]]:
    """Paths between types are the same as equivalences."""
    return iso_to_equiv(
        lambda p: path_to_equiv(p), lambda e: ua(e), lambda e: path_to_equiv_ua(e), lambda p: ua_path_to_equiv(p)
    )


# -- propositions ---------------------------------------------------------------------------

def equiv_of_props[A: Type, B: Type](
    a: is_prop(A), b: is_prop(B), f: Fn[A, B], g: Fn[B, A]
) -> Equiv[A, B]:
    return iso_to_equiv(f, g, lambda y: b(f(g(y)), y), lambda x: a(g(f(x)), x))


def prop_ext[A: Type, B: Type](a: is_prop(A), b: is_prop(B), f: Fn[A, B], g: Fn[B, A]) -> Path[Type, A, B]:
    """Propositions that follow from each other are equal."""
    return ua(equiv_of_props(a, b, f, g))
