"""What a loop means.

The checker reads ``for i in range(n)`` as :func:`repeat` and ``while`` as
:func:`until`, applied to one round of the loop as a function of the values that
the loop changes. Python runs the loop itself; these functions say what it
computes, and the theorems say that they are the right ones.
"""

from __future__ import annotations

from pcc.proof.arithmetic import le_refl, le_step
from pcc.proof.prelude import Eq, Inl, Inr, Or, Refl, absurd, monus, trans
from pcc.proof.runtime import Bool, Fn, Level, Nat, Pi, Type, linear, rewrite

__all__ = [
    "chosen",
    "repeat",
    "runs",
    "shorter",
    "until",
    "until_again",
    "until_done",
]


def repeat[u: Level, S: Type[u]](step: Fn[Nat, S, S], times: Nat, start: S) -> S:
    """``start`` after the rounds ``0`` to ``times - 1``."""
    match times:
        case 0:
            return start
        case _:
            return step(times - 1)(repeat(step, times - 1, start))


def chosen[u: Level, S: Type[u]](go: Bool, more: S, stop: S) -> S:
    match go:
        case True:
            return more
        case False:
            return stop


def runs[u: Level, S: Type[u]](go: Fn[S, Bool], step: Fn[S, S], fuel: Nat, start: S) -> S:
    """At most ``fuel`` rounds, while ``go`` holds."""
    match fuel:
        case 0:
            return start
        case _:
            if go(start):
                return runs(go, step, fuel - 1, step(start))
            return start


def until[u: Level, S: Type[u]](
    go: Fn[S, Bool],
    step: Fn[S, S],
    size: Fn[S, Nat],
    smaller: Pi[S, lambda s: Fn[Eq[go(s), True], Eq[size(step(s)) < size(s), True]]],
    start: S,
) -> S:
    """Rounds of ``step`` while ``go`` holds; ``size`` shrinks in each."""
    return runs(go, step, size(start), start)


# -- the loop stops where its condition fails ----------------------------------

def known(b: Bool) -> Or[Eq[b, True], Eq[b, False]]:
    match b:
        case True:
            return Inl(Refl())
        case False:
            return Inr(Refl())


def runs_done[u: Level, S: Type[u]](
    go: Fn[S, Bool],
    step: Fn[S, S],
    size: Fn[S, Nat],
    smaller: Pi[S, lambda s: Fn[Eq[go(s), True], Eq[size(step(s)) < size(s), True]]],
    fuel: Nat,
    start: S,
    enough: Eq[size(start) <= fuel, True],
) -> Eq[go(runs(go, step, fuel, start)), False]:
    match known(go(start)), fuel:
        case (Inr(e), 0):
            return e
        case (Inl(e), 0):
            return absurd(linear(enough, smaller(start)(e)))
        case (Inr(e), _):
            return rewrite(e, e)
        case (Inl(e), _):
            return rewrite(
                e,
                runs_done(go, step, size, smaller, fuel - 1, step(start), linear(enough, smaller(start)(e))),
            )


def until_done[u: Level, S: Type[u]](
    go: Fn[S, Bool],
    step: Fn[S, S],
    size: Fn[S, Nat],
    smaller: Pi[S, lambda s: Fn[Eq[go(s), True], Eq[size(step(s)) < size(s), True]]],
    start: S,
) -> Eq[go(until(go, step, size, smaller, start)), False]:
    """After the loop its condition is false."""
    return runs_done(go, step, size, smaller, size(start), start, le_refl(size(start)))


# -- the loop is its first round and then the loop -----------------------------

def runs_same[u: Level, S: Type[u]](
    go: Fn[S, Bool],
    step: Fn[S, S],
    size: Fn[S, Nat],
    smaller: Pi[S, lambda s: Fn[Eq[go(s), True], Eq[size(step(s)) < size(s), True]]],
    fuel: Nat,
    more: Nat,
    start: S,
    enough: Eq[size(start) <= fuel, True],
    also: Eq[size(start) <= more, True],
) -> Eq[runs(go, step, fuel, start), runs(go, step, more, start)]:
    match known(go(start)), fuel, more:
        case (_, 0, 0):
            return Refl()
        case (Inr(e), 0, _):
            return rewrite(e, Refl())
        case (Inr(e), _, 0):
            return rewrite(e, Refl())
        case (Inr(e), _, _):
            return rewrite(e, Refl())
        case (Inl(e), 0, _):
            return absurd(linear(enough, smaller(start)(e)))
        case (Inl(e), _, 0):
            return absurd(linear(also, smaller(start)(e)))
        case (Inl(e), _, _):
            return rewrite(
                e,
                runs_same(
                    go,
                    step,
                    size,
                    smaller,
                    fuel - 1,
                    more - 1,
                    step(start),
                    linear(enough, smaller(start)(e)),
                    linear(also, smaller(start)(e)),
                ),
            )


def until_again[u: Level, S: Type[u]](
    go: Fn[S, Bool],
    step: Fn[S, S],
    size: Fn[S, Nat],
    smaller: Pi[S, lambda s: Fn[Eq[go(s), True], Eq[size(step(s)) < size(s), True]]],
    start: S,
) -> Eq[
    until(go, step, size, smaller, start),
    chosen(go(start), until(go, step, size, smaller, step(start)), start),
]:
    """The equation that Python's ``while`` satisfies."""
    one_more = runs_same(
        go, step, size, smaller, size(start), size(start) + 1, start,
        le_refl(size(start)), le_step(size(start), size(start), le_refl(size(start))),
    )
    match known(go(start)):
        case Inr(e):
            return trans(one_more, rewrite(e, Refl()))
        case Inl(e):
            return trans(
                one_more,
                rewrite(
                    e,
                    runs_same(
                        go, step, size, smaller, size(start), size(step(start)), step(start),
                        linear(smaller(start)(e)), le_refl(size(step(start))),
                    ),
                ),
            )


# -- a distance that shrinks ---------------------------------------------------

def monus_below(
    a: Nat, b: Nat, c: Nat, positive: Eq[0 < c, True], p: Eq[a < c + b, True]
) -> Eq[monus(a, b) < c, True]:
    match b, a:
        case (0, _):
            return p
        case (_, 0):
            return positive
        case (_, _):
            return monus_below(a - 1, b - 1, c, positive, linear(p))


def shorter(
    a: Nat, b: Nat, c: Nat, d: Nat, open_: Eq[b < a, True], p: Eq[c + b < a + d, True]
) -> Eq[monus(c, d) < monus(a, b), True]:
    """``c - d`` is less than ``a - b``, where ``a - b`` is not zero."""
    match b, a:
        case (0, _):
            return monus_below(c, d, a, open_, p)
        case (_, 0):
            return linear(open_)
        case (_, _):
            return shorter(a - 1, b - 1, c, d, linear(open_), linear(p))
