"""Loeb's theorem for any system that can speak of its own proofs.

Python edition of the Agda module ``AbstractLob``.  A provability system has
sentences with implication and a ``box``, theorems closed under modus ponens,
the three derivability conditions, and for every sentence ``b`` a sentence
that says of itself "if I am provable then ``b``".  Nothing is assumed about
how such a system is built.  Then a sentence that the system proves from its
own provability is a theorem (``lob``), the system proves this of itself
(``lob_internal``), and a consistent system does not prove its own
consistency (``not_thm_con``).

The Agda record holds its sentences and theorems as fields.  Here they are
parameters of the record, which fixes its universe levels; and where the Agda
module is opened for one system, each function here takes the system.

The Agda module is an independent proof of ``Start/AbstractLob.lean`` of
lambda-computability.  SPDX-License-Identifier: Apache-2.0
"""

from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import And, Both, Empty, Exists, Pair, Tt, Unit
from pcc.proof.runtime import Data, Fn, Level, Pi, Type


class ProvabilitySystem[s: Level, t: Level, Sen: Type[s], Thm: Fn[Sen, Type[t]]](Data):
    """What the theorems ``Thm`` of the sentences ``Sen`` say about provability."""


@dataclass(frozen=True)
class System[s: Level, t: Level, Sen: Type[s], Thm: Fn[Sen, Type[t]]](ProvabilitySystem[Sen, Thm]):
    imp: Fn[Sen, Sen, Sen]
    bot: Sen
    box: Fn[Sen, Sen]
    ax_k: Pi[Sen, lambda a: Pi[Sen, lambda b: Thm(imp(a)(imp(b)(a)))]]
    ax_s: Pi[Sen, lambda a: Pi[Sen, lambda b: Pi[Sen, lambda c: Thm(imp(imp(a)(imp(b)(c)))(imp(imp(a)(b))(imp(a)(c))))]]]
    mp: Pi[Sen, lambda a: Pi[Sen, lambda b: Fn[Thm(imp(a)(b)), Thm(a), Thm(b)]]]
    d1: Pi[Sen, lambda a: Fn[Thm(a), Thm(box(a))]]
    d2: Pi[Sen, lambda a: Pi[Sen, lambda b: Thm(imp(box(imp(a)(b)))(imp(box(a))(box(b))))]]
    d3: Pi[Sen, lambda a: Thm(imp(box(a))(box(box(a))))]
    diag: Pi[Sen, lambda b: Exists[Sen, lambda l: And[Thm(imp(l)(imp(box(l))(b))), Thm(imp(imp(box(l))(b))(l))]]]


def Consistent[s: Level, t: Level, Sen: Type[s], Thm: Fn[Sen, Type[t]]](T: ProvabilitySystem[Sen, Thm]) -> Type[t]:
    return Fn[Thm(T.bot), Empty]


def con[s: Level, t: Level, Sen: Type[s], Thm: Fn[Sen, Type[t]]](T: ProvabilitySystem[Sen, Thm]) -> Sen:
    """The sentence that says the system is consistent."""
    return T.imp(T.box(T.bot))(T.bot)


def imp_self[s: Level, t: Level, Sen: Type[s], Thm: Fn[Sen, Type[t]]](T: ProvabilitySystem[Sen, Thm], a: Sen) -> Thm(T.imp(a)(a)):
    aa = T.imp(a)(a)
    return T.mp(T.imp(a)(aa))(aa)(
        T.mp(T.imp(a)(T.imp(aa)(a)))(T.imp(T.imp(a)(aa))(aa))(T.ax_s(a)(aa)(a))(T.ax_k(a)(aa))
    )(T.ax_k(a)(a))


def weaken[s: Level, t: Level, Sen: Type[s], Thm: Fn[Sen, Type[t]]](T: ProvabilitySystem[Sen, Thm], a: Sen, b: Sen, h: Thm(b)) -> Thm(T.imp(a)(b)):
    return T.mp(b)(T.imp(a)(b))(T.ax_k(b)(a))(h)


def mp_under[s: Level, t: Level, Sen: Type[s], Thm: Fn[Sen, Type[t]]](
    T: ProvabilitySystem[Sen, Thm], a: Sen, b: Sen, c: Sen, h1: Thm(T.imp(a)(T.imp(b)(c))), h2: Thm(T.imp(a)(b))
) -> Thm(T.imp(a)(c)):
    return T.mp(T.imp(a)(b))(T.imp(a)(c))(
        T.mp(T.imp(a)(T.imp(b)(c)))(T.imp(T.imp(a)(b))(T.imp(a)(c)))(T.ax_s(a)(b)(c))(h1)
    )(h2)


def imp_trans[s: Level, t: Level, Sen: Type[s], Thm: Fn[Sen, Type[t]]](
    T: ProvabilitySystem[Sen, Thm], a: Sen, b: Sen, c: Sen, h1: Thm(T.imp(a)(b)), h2: Thm(T.imp(b)(c))
) -> Thm(T.imp(a)(c)):
    return mp_under(T, a, b, c, weaken(T, a, T.imp(b)(c), h2), h1)


def box_mp[s: Level, t: Level, Sen: Type[s], Thm: Fn[Sen, Type[t]]](T: ProvabilitySystem[Sen, Thm], a: Sen, b: Sen, h: Thm(T.box(T.imp(a)(b)))) -> Thm(
    T.imp(T.box(a))(T.box(b))
):
    return T.mp(T.box(T.imp(a)(b)))(T.imp(T.box(a))(T.box(b)))(T.d2(a)(b))(h)


def box_mono[s: Level, t: Level, Sen: Type[s], Thm: Fn[Sen, Type[t]]](T: ProvabilitySystem[Sen, Thm], a: Sen, b: Sen, h: Thm(T.imp(a)(b))) -> Thm(
    T.imp(T.box(a))(T.box(b))
):
    return box_mp(T, a, b, T.d1(T.imp(a)(b))(h))


def box_diag_imp_box[s: Level, t: Level, Sen: Type[s], Thm: Fn[Sen, Type[t]]](
    T: ProvabilitySystem[Sen, Thm], b: Sen, l: Sen, h: Thm(T.imp(l)(T.imp(T.box(l))(b)))
) -> Thm(T.imp(T.box(l))(T.box(b))):
    return mp_under(
        T, T.box(l), T.box(T.box(l)), T.box(b),
        imp_trans(
            T, T.box(l), T.box(T.imp(T.box(l))(b)), T.imp(T.box(T.box(l)))(T.box(b)),
            box_mono(T, l, T.imp(T.box(l))(b), h), T.d2(T.box(l))(b),
        ),
        T.d3(l),
    )


def lob[s: Level, t: Level, Sen: Type[s], Thm: Fn[Sen, Type[t]]](T: ProvabilitySystem[Sen, Thm], b: Sen, h: Thm(T.imp(T.box(b))(b))) -> Thm(b):
    """What the system proves from its own provability, it proves."""
    match T.diag(b):
        case Pair(l, Both(h1, h2)):
            h3 = imp_trans(T, T.box(l), T.box(b), b, box_diag_imp_box(T, b, l, h1), h)
            return T.mp(T.box(l))(b)(h3)(T.d1(l)(T.mp(T.imp(T.box(l))(b))(l)(h2)(h3)))


def compose_internal[s: Level, t: Level, Sen: Type[s], Thm: Fn[Sen, Type[t]]](T: ProvabilitySystem[Sen, Thm], x: Sen, y: Sen, z: Sen) -> Thm(
    T.imp(T.imp(y)(z))(T.imp(T.imp(x)(y))(T.imp(x)(z)))
):
    return imp_trans(
        T, T.imp(y)(z), T.imp(x)(T.imp(y)(z)), T.imp(T.imp(x)(y))(T.imp(x)(z)), T.ax_k(T.imp(y)(z))(x), T.ax_s(x)(y)(z)
    )


def lob_internal[s: Level, t: Level, Sen: Type[s], Thm: Fn[Sen, Type[t]]](T: ProvabilitySystem[Sen, Thm], b: Sen) -> Thm(T.imp(T.box(T.imp(T.box(b))(b)))(T.box(b))):
    """The system proves Loeb's theorem of itself."""
    match T.diag(b):
        case Pair(l, Both(h1, h2)):
            whole = T.box(T.imp(T.box(b))(b))
            step = T.imp(T.box(l))(T.box(b))
            goal = T.imp(T.box(l))(b)
            h3 = box_diag_imp_box(T, b, l, h1)
            h4 = box_mono(T, T.imp(T.box(b))(b), T.imp(step)(goal), compose_internal(T, T.box(l), T.box(b), b))
            h5 = imp_trans(T, whole, T.box(T.imp(step)(goal)), T.imp(T.box(step))(T.box(goal)), h4, T.d2(step)(goal))
            h6 = mp_under(T, whole, T.box(step), T.box(goal), h5, weaken(T, whole, T.box(step), T.d1(step)(h3)))
            return imp_trans(
                T, whole, T.box(l), T.box(b), imp_trans(T, whole, T.box(goal), T.box(l), h6, box_mono(T, goal, l, h2)), h3
            )


def not_thm_con[s: Level, t: Level, Sen: Type[s], Thm: Fn[Sen, Type[t]]](T: ProvabilitySystem[Sen, Thm], consistent: Consistent(T), h: Thm(con(T))) -> Empty:
    """A consistent system does not prove that it is consistent."""
    return consistent(lob(T, T.bot, h))


def not_thm_reflection[s: Level, t: Level, Sen: Type[s], Thm: Fn[Sen, Type[t]]](
    T: ProvabilitySystem[Sen, Thm], a: Sen, unproved: Fn[Thm(a), Empty], reflection: Thm(T.imp(T.box(a))(a))
) -> Empty:
    """Nor that what it proves of a sentence it does not prove is true."""
    return unproved(lob(T, a, reflection))


# A system that exists and is consistent: the sentences are the types, a theorem
# is a member, and every sentence counts as provable.
TRUE_BOX: ProvabilitySystem[Type, lambda a: a] = System(
    lambda a: lambda b: Fn[a, b],
    Empty,
    lambda a: Unit,
    lambda a: lambda b: lambda x: lambda y: x,
    lambda a: lambda b: lambda c: lambda f: lambda g: lambda x: f(x)(g(x)),
    lambda a: lambda b: lambda h: lambda x: h(x),
    lambda a: lambda h: Tt(),
    lambda a: lambda b: lambda x: lambda y: Tt(),
    lambda a: lambda x: Tt(),
    lambda b: Pair(b, Both(lambda x: lambda y: x, lambda f: f(Tt()))),
)


def true_box_consistent() -> Consistent(TRUE_BOX):
    return lambda e: e


def true_box_keeps_silent(h: Fn[Unit, Empty]) -> Empty:
    """The theorem at work one universe up: this system does not prove its consistency."""
    return not_thm_con(TRUE_BOX, true_box_consistent(), h)
