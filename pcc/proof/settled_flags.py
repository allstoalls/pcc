"""A function whose flags were settled computes what it did before.

``pcc.ir.optimization.indexed_flags`` follows what each flag of a function can
be, puts the answer where a read has only one, takes the way that a branch on
such a read must go, and leaves out the writes that nobody reads. The records
of a block are here ``Act`` and ``Last``, each with what the pass decided:
``known`` is the answer of a read or a branch, ``kept`` whether a write stays.

``Followed`` is what the pass has when nothing changes any more: ``may`` says
which values a flag can have at a point, each step carries that on, and every
way that can be taken leads to a block whose own ``facts`` allow no less. An
answer stands only where the other value is ruled out. ``Wanted`` is the same
for the way back: what a flag's readers want ``ahead`` of a point, and that no
write is left out which one of them wants.

``settled_alike`` then runs both functions for any number of blocks. Whatever
else a function does depends on what it has read, so ``past``, all that was
read so far, decides what it writes otherwise and where it goes otherwise. Both
runs read the same and end the same.

tests/python/test_indexed_flags.py checks ``Followed`` and ``Wanted`` on what
the pass finds, and runs random functions before and after it.
"""

from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.error_exits import or_left, or_right
from pcc.proof.prelude import And, Both, Empty, Eq, Just, Maybe, Nothing, Refl, Tt, Unit, absurd, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible


class Source(Data):
    """What a write puts into a flag."""


@dataclass(frozen=True)
class Constant(Source):
    x: Bool


@dataclass(frozen=True)
class Copy(Source):
    """What the block read there."""

    read: Nat


@dataclass(frozen=True)
class Computed(Source):
    compute: Fn[list[Bool], Bool]


class Act(Data):
    """A record of a block that has to do with the flags."""


@dataclass(frozen=True)
class Read(Act):
    read: Nat
    flag: Nat
    known: Maybe[Bool]


@dataclass(frozen=True)
class Write(Act):
    flag: Nat
    source: Source
    kept: Bool


@dataclass(frozen=True)
class Leave(Act):
    """The way to an error's landing, if the condition holds."""

    condition: Fn[list[Bool], Bool]
    target: Nat


class Last(Data):
    """How a block ends."""


@dataclass(frozen=True)
class Return(Last):
    pass


@dataclass(frozen=True)
class Go(Last):
    """To one of several blocks; ``out`` is what any of them wants."""

    choose: Fn[list[Bool], Nat]
    out: Fn[Nat, Bool]


@dataclass(frozen=True)
class Branch(Last):
    read: Nat
    known: Maybe[Bool]
    yes: Nat
    no: Nat


def same(a: Bool, b: Bool) -> Bool:
    return b if a else not b


def put[A: Type](f: Fn[Nat, A], at: Nat, x: A) -> Fn[Nat, A]:
    return lambda g: x if at == g else f(g)


def value_of(source: Source, seen: Fn[Nat, Bool], past: list[Bool]) -> Bool:
    match source:
        case Constant(x):
            return x
        case Copy(read):
            return seen(read)
        case Computed(compute):
            return compute(past)


def can_be(source: Source, heard: Fn[Nat, Fn[Bool, Bool]]) -> Fn[Bool, Bool]:
    match source:
        case Constant(x):
            return lambda y: same(x, y)
        case Copy(read):
            return heard(read)
        case Computed(_):
            return lambda y: True


def written(
    acts: list[Act], last: Last, values: Fn[Nat, Bool], seen: Fn[Nat, Bool], past: list[Bool],
    then: Fn[Nat, Fn[Nat, Bool], list[Bool], list[Bool]],
) -> list[Bool]:
    """The run of a block as it was written; ``then`` runs the rest."""
    match acts:
        case []:
            match last:
                case Return():
                    return past
                case Go(choose, _):
                    return then(choose(past))(values)(past)
                case Branch(read, _, yes, no):
                    return then(yes if seen(read) else no)(values)(past)
        case [Read(read, flag, _), *later]:
            return written(later, last, values, put(seen, read, values(flag)), [values(flag), *past], then)
        case [Write(flag, source, _), *later]:
            return written(later, last, put(values, flag, value_of(source, seen, past)), seen, past, then)
        case [Leave(condition, target), *later]:
            return then(target)(values)(past) if condition(past) else written(later, last, values, seen, past, then)


def answered(known: Maybe[Bool], x: Bool) -> Bool:
    match known:
        case Nothing():
            return x
        case Just(answer):
            return answer


def settled(
    acts: list[Act], last: Last, values: Fn[Nat, Bool], seen: Fn[Nat, Bool], past: list[Bool],
    then: Fn[Nat, Fn[Nat, Bool], list[Bool], list[Bool]],
) -> list[Bool]:
    """The run of what the pass left of the block."""
    match acts:
        case []:
            match last:
                case Return():
                    return past
                case Go(choose, _):
                    return then(choose(past))(values)(past)
                case Branch(read, known, yes, no):
                    return then(yes if answered(known, seen(read)) else no)(values)(past)
        case [Read(read, flag, known), *later]:
            return settled(
                later, last, values, put(seen, read, answered(known, values(flag))), [answered(known, values(flag)), *past], then,
            )
        case [Write(flag, source, kept), *later]:
            return settled(
                later, last, put(values, flag, value_of(source, seen, past)) if kept else values, seen, past, then,
            )
        case [Leave(condition, target), *later]:
            return then(target)(values)(past) if condition(past) else settled(later, last, values, seen, past, then)


def Allows(may: Fn[Nat, Fn[Bool, Bool]], values: Fn[Nat, Bool]) -> Type:
    return Pi[Nat, lambda f: Eq[may(f)(values(f)), True]]


def Within(may: Fn[Nat, Fn[Bool, Bool]], later: Fn[Nat, Fn[Bool, Bool]]) -> Type:
    return Pi[Nat, lambda f: Pi[Bool, lambda x: Fn[Eq[may(f)(x), True], Eq[later(f)(x), True]]]]


def Stands(known: Maybe[Bool], may: Fn[Bool, Bool]) -> Type:
    """An answer rules the other value out."""
    match known:
        case Nothing():
            return Unit
        case Just(x):
            return Eq[may(not x), False]


def Followed(
    acts: list[Act], last: Last, may: Fn[Nat, Fn[Bool, Bool]], heard: Fn[Nat, Fn[Bool, Bool]],
    facts: Fn[Nat, Fn[Nat, Fn[Bool, Bool]]],
) -> Type:
    match acts:
        case []:
            match last:
                case Return():
                    return Unit
                case Go(choose, _):
                    return Pi[list[Bool], lambda past: Within(may, facts(choose(past)))]
                case Branch(read, known, yes, no):
                    match known:
                        case Nothing():
                            return And[Within(may, facts(yes)), Within(may, facts(no))]
                        case Just(x):
                            return And[Eq[heard(read)(not x), False], Within(may, facts(yes if x else no))]
        case [Read(read, flag, known), *later]:
            return And[Stands(known, may(flag)), Followed(later, last, may, put(heard, read, may(flag)), facts)]
        case [Write(flag, source, _), *later]:
            return Followed(later, last, put(may, flag, can_be(source, heard)), heard, facts)
        case [Leave(_, target), *later]:
            return And[Within(may, facts(target)), Followed(later, last, may, heard, facts)]


def asks(known: Maybe[Bool]) -> Bool:
    match known:
        case Nothing():
            return True
        case Just(_):
            return False


def wants(acts: list[Act], last: Last, ahead: Fn[Nat, Fn[Nat, Bool]], f: Nat) -> Bool:
    """Whether what the pass left of the block, or of what follows it, reads the flag before it is written."""
    match acts:
        case []:
            match last:
                case Return():
                    return False
                case Go(_, out):
                    return out(f)
                case Branch(_, known, yes, no):
                    match known:
                        case Nothing():
                            return ahead(yes)(f) or ahead(no)(f)
                        case Just(x):
                            return ahead(yes if x else no)(f)
        case [Read(_, flag, known), *later]:
            return (asks(known) and flag == f) or wants(later, last, ahead, f)
        case [Write(flag, _, _), *later]:
            return not flag == f and wants(later, last, ahead, f)
        case [Leave(_, target), *later]:
            return ahead(target)(f) or wants(later, last, ahead, f)


def Wanted(acts: list[Act], last: Last, ahead: Fn[Nat, Fn[Nat, Bool]]) -> Type:
    """No write is left out that something wants."""
    match acts:
        case []:
            match last:
                case Return():
                    return Unit
                case Go(choose, out):
                    return Pi[list[Bool], lambda past: Pi[Nat, lambda f: Fn[Eq[ahead(choose(past))(f), True], Eq[out(f), True]]]]
                case Branch(_, _, _, _):
                    return Unit
        case [Read(_, _, _), *later]:
            return Wanted(later, last, ahead)
        case [Write(flag, _, kept), *later]:
            return And[Fn[Eq[kept, False], Eq[wants(later, last, ahead, flag), False]], Wanted(later, last, ahead)]
        case [Leave(_, _), *later]:
            return Wanted(later, last, ahead)


def Alike(want: Fn[Nat, Bool], a: Fn[Nat, Bool], b: Fn[Nat, Bool]) -> Type:
    return Pi[Nat, lambda f: Fn[Eq[want(f), True], Eq[a(f), b(f)]]]


def EndsAlike(
    facts: Fn[Nat, Fn[Nat, Fn[Bool, Bool]]], ahead: Fn[Nat, Fn[Nat, Bool]],
    first: Fn[Nat, Fn[Nat, Bool], list[Bool], list[Bool]], second: Fn[Nat, Fn[Nat, Bool], list[Bool], list[Bool]],
) -> Type:
    """Two ways to run the rest that agree wherever a block begins."""
    return Pi[Nat, lambda t: Pi[Fn[Nat, Bool], lambda a: Pi[Fn[Nat, Bool], lambda b: Pi[list[Bool], lambda past: Fn[
        Allows(facts(t), a), Alike(ahead(t), a, b), Eq[first(t)(a)(past), second(t)(b)(past)]
    ]]]]]


def same_refl(x: Bool) -> Eq[same(x, x), True]:
    match x:
        case True:
            return Refl()
        case False:
            return Refl()


def both_ways(b: Bool, yes: Eq[b, True], no: Eq[b, False]) -> Empty:
    match b:
        case True:
            return impossible(no)
        case False:
            return impossible(yes)


def answers(known: Maybe[Bool], may: Fn[Bool, Bool], x: Bool, stands: Stands(known, may), can: Eq[may(x), True]) -> Eq[
    answered(known, x), x
]:
    """What the pass answers is what the flag has."""
    match known:
        case Nothing():
            return Refl()
        case Just(answer):
            match answer, x:
                case (True, True):
                    return Refl()
                case (False, False):
                    return Refl()
                case (True, False):
                    return absurd(both_ways(may(False), can, stands))
                case (False, True):
                    return absurd(both_ways(may(True), can, stands))


def chosen_allows(
    here: Bool, can: Fn[Bool, Bool], x: Bool, may: Fn[Bool, Bool], y: Bool, new: Eq[can(x), True], old: Eq[may(y), True],
) -> Eq[(can if here else may)(x if here else y), True]:
    match here:
        case True:
            return new
        case False:
            return old


def put_allows(
    may: Fn[Nat, Fn[Bool, Bool]], values: Fn[Nat, Bool], at: Nat, can: Fn[Bool, Bool], x: Bool,
    ok: Allows(may, values), new: Eq[can(x), True],
) -> Allows(put(may, at, can), put(values, at, x)):
    return lambda f: chosen_allows(at == f, can, x, may(f), values(f), new, ok(f))


def source_allows(
    source: Source, heard: Fn[Nat, Fn[Bool, Bool]], seen: Fn[Nat, Bool], past: list[Bool], ok: Allows(heard, seen),
) -> Eq[can_be(source, heard)(value_of(source, seen, past)), True]:
    match source:
        case Constant(x):
            return same_refl(x)
        case Copy(read):
            return ok(read)
        case Computed(_):
            return Refl()


def either(b: Bool, p: list[Bool], q: list[Bool], x: list[Bool], y: list[Bool], there: Eq[p, q], on: Eq[x, y]) -> Eq[
    p if b else x, q if b else y
]:
    match b:
        case True:
            return there
        case False:
            return on


def branches(
    taken: Bool, other: Bool, e: Eq[other, taken], yes: Nat, no: Nat, facts: Fn[Nat, Fn[Nat, Fn[Bool, Bool]]],
    ahead: Fn[Nat, Fn[Nat, Bool]], a: Fn[Nat, Bool], b: Fn[Nat, Bool], past: list[Bool],
    first: Fn[Nat, Fn[Nat, Bool], list[Bool], list[Bool]], second: Fn[Nat, Fn[Nat, Bool], list[Bool], list[Bool]],
    later: EndsAlike(facts, ahead, first, second), ok: Allows(facts(yes if taken else no), a),
    alike: Alike(ahead(yes if taken else no), a, b),
) -> Eq[first(yes if taken else no)(a)(past), second(yes if other else no)(b)(past)]:
    match e:
        case Refl():
            return later(yes if taken else no)(a)(b)(past)(ok)(alike)


def one_of(
    taken: Bool, yes: Nat, no: Nat, may: Fn[Nat, Fn[Bool, Bool]], facts: Fn[Nat, Fn[Nat, Fn[Bool, Bool]]], a: Fn[Nat, Bool],
    to_yes: Within(may, facts(yes)), to_no: Within(may, facts(no)), ok: Allows(may, a),
) -> Allows(facts(yes if taken else no), a):
    match taken:
        case True:
            return lambda f: to_yes(f)(a(f))(ok(f))
        case False:
            return lambda f: to_no(f)(a(f))(ok(f))


def wanted_by_one(taken: Bool, yes: Nat, no: Nat, ahead: Fn[Nat, Fn[Nat, Bool]], f: Nat, e: Eq[ahead(yes if taken else no)(f), True]) -> Eq[
    ahead(yes)(f) or ahead(no)(f), True
]:
    match taken:
        case True:
            return or_left(ahead(yes)(f), ahead(no)(f), e)
        case False:
            return or_right(ahead(yes)(f), ahead(no)(f), e)


def known_alike(
    taken: Bool, x: Bool, e: Eq[x, taken], yes: Nat, no: Nat, facts: Fn[Nat, Fn[Nat, Fn[Bool, Bool]]],
    ahead: Fn[Nat, Fn[Nat, Bool]], a: Fn[Nat, Bool], b: Fn[Nat, Bool], past: list[Bool],
    first: Fn[Nat, Fn[Nat, Bool], list[Bool], list[Bool]], second: Fn[Nat, Fn[Nat, Bool], list[Bool], list[Bool]],
    later: EndsAlike(facts, ahead, first, second), ok: Allows(facts(yes if x else no), a), alike: Alike(ahead(yes if x else no), a, b),
) -> Eq[first(yes if taken else no)(a)(past), second(yes if x else no)(b)(past)]:
    match e:
        case Refl():
            return later(yes if x else no)(a)(b)(past)(ok)(alike)


def branch_alike(
    read: Nat, known: Maybe[Bool], yes: Nat, no: Nat, facts: Fn[Nat, Fn[Nat, Fn[Bool, Bool]]], ahead: Fn[Nat, Fn[Nat, Bool]],
    may: Fn[Nat, Fn[Bool, Bool]], heard: Fn[Nat, Fn[Bool, Bool]], a: Fn[Nat, Bool], b: Fn[Nat, Bool],
    seen: Fn[Nat, Bool], past: list[Bool],
    first: Fn[Nat, Fn[Nat, Bool], list[Bool], list[Bool]], second: Fn[Nat, Fn[Nat, Bool], list[Bool], list[Bool]],
    followed: Followed([], Branch(read, known, yes, no), may, heard, facts), ok: Allows(may, a), ok_seen: Allows(heard, seen),
    alike: Alike(lambda f: wants([], Branch(read, known, yes, no), ahead, f), a, b),
    later: EndsAlike(facts, ahead, first, second),
) -> Eq[first(yes if seen(read) else no)(a)(past), second(yes if answered(known, seen(read)) else no)(b)(past)]:
    match known:
        case Nothing():
            match followed:
                case Both(to_yes, to_no):
                    return branches(
                        seen(read), seen(read), Refl(), yes, no, facts, ahead, a, b, past, first, second, later,
                        one_of(seen(read), yes, no, may, facts, a, to_yes, to_no, ok),
                        lambda f: lambda e: alike(f)(wanted_by_one(seen(read), yes, no, ahead, f, e)),
                    )
        case Just(x):
            match followed:
                case Both(stands, there):
                    return known_alike(
                        seen(read), x, answers(Just(x), heard(read), seen(read), stands, ok_seen(read)), yes, no, facts, ahead,
                        a, b, past, first, second, later, lambda f: there(f)(a(f))(ok(f)), alike,
                    )


def read_alike(
    flag: Nat, known: Maybe[Bool], may: Fn[Nat, Fn[Bool, Bool]], a: Fn[Nat, Bool], b: Fn[Nat, Bool], rest: Fn[Nat, Bool],
    stands: Stands(known, may(flag)), ok: Allows(may, a), alike: Alike(lambda f: (asks(known) and flag == f) or rest(f), a, b),
) -> Eq[a(flag), answered(known, b(flag))]:
    match known:
        case Nothing():
            return alike(flag)(or_left(flag == flag, rest(flag), nat_eq_refl(flag)))
        case Just(x):
            return sym(answers(Just(x), may(flag), a(flag), stands, ok(flag)))


def left_out(rest: Fn[Nat, Bool], flag: Nat, f: Nat, here: Eq[flag == f, True], no: Eq[rest(flag), False], yes: Eq[rest(f), True]) -> Empty:
    match nat_eq_true(flag, f, here):
        case Refl():
            return both_ways(rest(flag), yes, no)


def wanted_still(here: Bool, rest: Bool, no: Eq[here, False], yes: Eq[rest, True]) -> Eq[not here and rest, True]:
    match no:
        case Refl():
            return yes


def written_there(
    here: Bool, kept: Bool, x: Bool, was: Bool, had: Bool, before: Fn[Eq[here, False], Eq[was, had]],
    lost: Fn[Eq[here, True], Eq[kept, False], Empty],
) -> Eq[x if here else was, (x if here else had) if kept else had]:
    match here, kept:
        case (True, True):
            return Refl()
        case (True, False):
            return absurd(lost(Refl())(Refl()))
        case (False, True):
            return before(Refl())
        case (False, False):
            return before(Refl())


def picked(kept: Bool, b: Fn[Nat, Bool], flag: Nat, x: Bool, f: Nat) -> Eq[
    (put(b, flag, x)(f)) if kept else b(f), (put(b, flag, x) if kept else b)(f)
]:
    match kept:
        case True:
            return Refl()
        case False:
            return Refl()


def block_alike(
    acts: list[Act], last: Last, facts: Fn[Nat, Fn[Nat, Fn[Bool, Bool]]], ahead: Fn[Nat, Fn[Nat, Bool]],
    may: Fn[Nat, Fn[Bool, Bool]], heard: Fn[Nat, Fn[Bool, Bool]], a: Fn[Nat, Bool], b: Fn[Nat, Bool],
    seen: Fn[Nat, Bool], past: list[Bool],
    first: Fn[Nat, Fn[Nat, Bool], list[Bool], list[Bool]], second: Fn[Nat, Fn[Nat, Bool], list[Bool], list[Bool]],
    followed: Followed(acts, last, may, heard, facts), wanted: Wanted(acts, last, ahead), ok: Allows(may, a),
    ok_seen: Allows(heard, seen), alike: Alike(lambda f: wants(acts, last, ahead, f), a, b),
    later: EndsAlike(facts, ahead, first, second),
) -> Eq[written(acts, last, a, seen, past, first), settled(acts, last, b, seen, past, second)]:
    """One block, and whatever comes after it, runs alike."""
    match acts:
        case []:
            match last:
                case Return():
                    return Refl()
                case Go(choose, out):
                    return later(choose(past))(a)(b)(past)(lambda f: followed(past)(f)(a(f))(ok(f)))(
                        lambda f: lambda yes: alike(f)(wanted(past)(f)(yes)))
                case Branch(read, known, yes, no):
                    return branch_alike(
                        read, known, yes, no, facts, ahead, may, heard, a, b, seen, past, first, second, followed, ok, ok_seen,
                        alike, later,
                    )
        case [Read(read, flag, known), *rest]:
            match followed:
                case Both(stands, on):
                    return trans(
                        block_alike(
                            rest, last, facts, ahead, may, put(heard, read, may(flag)), a, b, put(seen, read, a(flag)),
                            [a(flag), *past], first, second, on, wanted, ok,
                            put_allows(heard, seen, read, may(flag), a(flag), ok_seen, ok(flag)),
                            lambda f: lambda yes: alike(f)(or_right(asks(known) and flag == f, wants(rest, last, ahead, f), yes)),
                            later,
                        ),
                        cong(
                            lambda x: settled(rest, last, b, put(seen, read, x), [x, *past], second),
                            read_alike(flag, known, may, a, b, lambda f: wants(rest, last, ahead, f), stands, ok, alike),
                        ),
                    )
        case [Write(flag, source, kept), *rest]:
            match wanted:
                case Both(spare, on):
                    return block_alike(
                        rest, last, facts, ahead, put(may, flag, can_be(source, heard)), heard,
                        put(a, flag, value_of(source, seen, past)),
                        put(b, flag, value_of(source, seen, past)) if kept else b, seen, past, first, second, followed, on,
                        put_allows(
                            may, a, flag, can_be(source, heard), value_of(source, seen, past), ok,
                            source_allows(source, heard, seen, past, ok_seen),
                        ),
                        ok_seen,
                        lambda f: lambda yes: trans(
                            written_there(
                                flag == f, kept, value_of(source, seen, past), a(f), b(f),
                                lambda no: alike(f)(wanted_still(flag == f, wants(rest, last, ahead, f), no, yes)),
                                lambda here: lambda gone: left_out(
                                    lambda g: wants(rest, last, ahead, g), flag, f, here, spare(gone), yes),
                            ),
                            picked(kept, b, flag, value_of(source, seen, past), f),
                        ),
                        later,
                    )
        case [Leave(condition, target), *rest]:
            match followed:
                case Both(there, on):
                    return either(
                        condition(past), first(target)(a)(past), second(target)(b)(past),
                        written(rest, last, a, seen, past, first), settled(rest, last, b, seen, past, second),
                        later(target)(a)(b)(past)(lambda f: there(f)(a(f))(ok(f)))(
                            lambda f: lambda yes: alike(f)(or_left(ahead(target)(f), wants(rest, last, ahead, f), yes))),
                        block_alike(
                            rest, last, facts, ahead, may, heard, a, b, seen, past, first, second, on, wanted, ok, ok_seen,
                            lambda f: lambda yes: alike(f)(or_right(ahead(target)(f), wants(rest, last, ahead, f), yes)), later,
                        ),
                    )


def run(
    blocks: Nat, acts: Fn[Nat, list[Act]], lasts: Fn[Nat, Last], start: Nat, values: Fn[Nat, Bool], past: list[Bool],
) -> list[Bool]:
    """What the function has read after so many blocks, or when it returned."""
    match blocks:
        case 0:
            return past
        case _:
            more = blocks - 1
            return written(acts(start), lasts(start), values, lambda r: False, past, lambda t: lambda v: lambda h: run(
                more, acts, lasts, t, v, h))


def run_settled(
    blocks: Nat, acts: Fn[Nat, list[Act]], lasts: Fn[Nat, Last], start: Nat, values: Fn[Nat, Bool], past: list[Bool],
) -> list[Bool]:
    match blocks:
        case 0:
            return past
        case _:
            more = blocks - 1
            return settled(acts(start), lasts(start), values, lambda r: False, past, lambda t: lambda v: lambda h: run_settled(
                more, acts, lasts, t, v, h))


def settled_alike(
    blocks: Nat, acts: Fn[Nat, list[Act]], lasts: Fn[Nat, Last], facts: Fn[Nat, Fn[Nat, Fn[Bool, Bool]]],
    ahead: Fn[Nat, Fn[Nat, Bool]],
    followed: Pi[Nat, lambda t: Followed(acts(t), lasts(t), facts(t), lambda r: lambda x: True, facts)],
    wanted: Pi[Nat, lambda t: Wanted(acts(t), lasts(t), ahead)],
    begins: Pi[Nat, lambda t: Pi[Nat, lambda f: Fn[Eq[wants(acts(t), lasts(t), ahead, f), True], Eq[ahead(t)(f), True]]]],
    start: Nat, a: Fn[Nat, Bool], b: Fn[Nat, Bool], past: list[Bool], ok: Allows(facts(start), a), alike: Alike(ahead(start), a, b),
) -> Eq[run(blocks, acts, lasts, start, a, past), run_settled(blocks, acts, lasts, start, b, past)]:
    """The function that the pass leaves reads and answers what the function did."""
    match blocks:
        case 0:
            return Refl()
        case _:
            more = blocks - 1
            return block_alike(
                acts(start), lasts(start), facts, ahead, facts(start), lambda r: lambda x: True, a, b, lambda r: False, past,
                lambda t: lambda v: lambda h: run(more, acts, lasts, t, v, h),
                lambda t: lambda v: lambda h: run_settled(more, acts, lasts, t, v, h),
                followed(start), wanted(start), ok, lambda r: Refl(), lambda f: lambda yes: alike(f)(begins(start)(f)(yes)),
                lambda t: lambda v: lambda w: lambda h: lambda fits: lambda agree: settled_alike(
                    more, acts, lasts, facts, ahead, followed, wanted, begins, t, v, w, h, fits, agree),
            )
