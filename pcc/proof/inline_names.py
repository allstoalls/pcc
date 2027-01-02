"""What the inliner does with names is right in SSA form.

spliced_call.py asks of the new names what its steps need. Here that follows
from the SSA form of both functions and one thing that the inliner looks at:
the names that it gives the body are new ones, each another one, and the
caller has none of them (``New``). A constant is a name as well, one that every
call passes under its own name.

``same_call_joined`` is for a body of several blocks: each return leads to a
PHI with the name of the result. ``same_call_alone`` is for a body of one
block: what it returns stands for the result wherever the caller reads that.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_of_eq, nat_eq_refl, nat_eq_true
from pcc.proof.collection import clash, or_cases, or_left, or_right
from pcc.proof.loops import known
from pcc.proof.prelude import And, Both, Empty, Eq, Inl, Inr, Or, Refl, absurd, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible, rewrite
from pcc.proof.slot_values import Has, Held, Nothing, among
from pcc.proof.spliced_call import (
    Apart, AsItself, ByPhi, Call, Calls, Frame, InOrder, Item, Like, PassedAs, Passes, Program, Renames, Result, State, Stops,
    brings, chosen, given_by, one, only_left, optional, place, read, read_by, same_call, sources, spliced, targets, turned, two,
)


class Ssa[Q: Type, f: Program[Q], held: Fn[Q, Nat, Bool]](Data):
    """The SSA form of a function.

    ``held(q)`` are the names whose instruction or PHI comes before the one at ``q`` on every way: its
    place dominates ``q``. So what is read is held, a held name was given on the way, and no instruction
    gives a name that is held there already (``once``). A position with the call that is replaced leads to
    itself, and ``after`` of the call says where it goes on."""


@dataclass(frozen=True)
class SsaForm[Q: Type, f: Program[Q], held: Fn[Q, Nat, Bool]](Ssa[Q, f, held]):
    reads_held: Pi[Q, lambda q: Pi[Nat, lambda n: Fn[Eq[among(n, read_by(f.item(q))), True], Eq[held(q)(n), True]]]]
    sources_held: Pi[Q, lambda q: Pi[Nat, lambda way: Pi[Nat, lambda n: Fn[
        Eq[among(n, sources(f.moves(q)(way))), True], Eq[held(q)(n) or among(n, given_by(f.item(q))), True]]]]]
    given: Pi[Q, lambda q: Pi[Nat, lambda way: Pi[Nat, lambda n: Fn[
        Eq[held(f.next(q)(way))(n), True], Eq[(held(q)(n) or among(n, given_by(f.item(q)))) or among(n, targets(f.moves(q)(way))), True]]]]]
    once: Pi[Q, lambda q: Pi[Nat, lambda n: Fn[Eq[held(q)(n), True], Eq[among(n, given_by(f.item(q))), False]]]]


class New[fresh: Fn[Nat, Nat], theirs: Fn[Nat, Bool]](Data):
    """The names for the body: one for each of its names, and none that the caller has."""


@dataclass(frozen=True)
class AllNew[fresh: Fn[Nat, Nat], theirs: Fn[Nat, Bool]](New[fresh, theirs]):
    another: Pi[Nat, lambda x: Pi[Nat, lambda y: Fn[Eq[fresh(x) == fresh(y), True], Eq[x == y, True]]]]
    not_theirs: Pi[Nat, lambda n: Pi[Nat, lambda x: Fn[Eq[theirs(n), True], Eq[n == fresh(x), False]]]]


def is_passed(held: Held) -> Bool:
    match held:
        case Nothing():
            return False
        case Has(_):
            return True


class Calling[Q: Type, P: Type, f: Program[Q], g: Program[P], call: Call[Q, P], held: Fn[Q, Nat, Bool], have: Fn[P, Nat, Bool],
              theirs: Fn[Nat, Bool], kept: Fn[Nat, Bool]](Data):
    """What both functions have to do with the call."""


@dataclass(frozen=True)
class CalledIn[Q: Type, P: Type, f: Program[Q], g: Program[P], call: Call[Q, P], held: Fn[Q, Nat, Bool], have: Fn[P, Nat, Bool],
               theirs: Fn[Nat, Bool], kept: Fn[Nat, Bool]](Calling[Q, P, f, g, call, held, have, theirs, kept]):
    # Every name that the caller holds is one of its names, and so is what it passes.
    named: Pi[Q, lambda q: Pi[Nat, lambda n: Fn[Eq[held(q)(n), True], Eq[theirs(n), True]]]]
    gives_named: Pi[Q, lambda q: Pi[Nat, lambda n: Fn[Eq[among(n, given_by(f.item(q))), True], Eq[theirs(n), True]]]]
    joins_named: Pi[Q, lambda q: Pi[Nat, lambda way: Pi[Nat, lambda n: Fn[Eq[among(n, targets(f.moves(q)(way))), True], Eq[theirs(n), True]]]]]
    passes_named: Pi[Nat, lambda x: Pi[Nat, lambda n: Fn[Eq[call.passes(x), Has(n)], Eq[theirs(n), True]]]]
    # The call reads what it passes, and the body begins with its parameters.
    passes_held: Pi[Q, lambda q: Pi[Nat, lambda x: Pi[Nat, lambda n: Fn[Eq[f.item(q), Calls()], Eq[call.passes(x), Has(n)], Eq[held(q)(n), True]]]]]
    begins: Pi[Nat, lambda x: Fn[Eq[have(call.entry)(x), True], Eq[is_passed(call.passes(x)), True]]]
    # A parameter is no name that the body gives a value.
    gives_own: Pi[P, lambda p: Pi[Nat, lambda y: Fn[Eq[among(y, given_by(g.item(p))), True], Eq[call.passes(y), Nothing()]]]]
    joins_own: Pi[P, lambda p: Pi[Nat, lambda way: Pi[Nat, lambda y: Fn[Eq[among(y, targets(g.moves(p)(way))), True], Eq[call.passes(y), Nothing()]]]]]
    # What is held behind the call is its result or was held at the call, where the result was not.
    at_call: Pi[Q, lambda q: Pi[Nat, lambda n: Fn[Eq[f.item(q), Calls()], Eq[kept(n), True], Eq[held(q)(n), True]]]]
    kept_named: Pi[Nat, lambda n: Fn[Eq[kept(n), True], Eq[theirs(n), True]]]
    afterwards: Pi[P, lambda p: Pi[Held, lambda value: Pi[Nat, lambda n: Fn[
        Eq[g.item(p), Stops(value)], Eq[held(call.after)(n), True], Eq[kept(n) or brings(value, call.result, n), True]]]]]
    result_new: Pi[Nat, lambda r: Pi[Nat, lambda n: Fn[Eq[call.result, Has(r)], Eq[kept(n), True], Eq[n == r, False]]]]


def stands_for(held: Held, fresh: Nat) -> Nat:
    match held:
        case Nothing():
            return fresh
        case Has(name):
            return name


def body_names[Q: Type, P: Type](call: Call[Q, P], fresh: Fn[Nat, Nat]) -> Fn[Nat, Nat]:
    """A parameter is what the call passes, and any other name of the body is a new one."""
    return lambda x: stands_for(call.passes(x), fresh(x))


def own_name[Q: Type, P: Type](call: Call[Q, P], fresh: Fn[Nat, Nat], y: Nat, own: Eq[call.passes(y), Nothing()]) -> Eq[body_names(call, fresh)(y), fresh(y)]:
    return cong(lambda held: stands_for(held, fresh(y)), own)


def not_the_same(held: Held, x: Nat, y: Nat, fresh: Fn[Nat, Nat], theirs: Fn[Nat, Bool], new: New[fresh, theirs],
                 named: Pi[Nat, lambda n: Fn[Eq[held, Has(n)], Eq[theirs(n), True]]], alike: Eq[stands_for(held, fresh(x)) == fresh(y), True]) -> Eq[x == y, True]:
    """Only the new name of ``y`` is the new name of ``y``."""
    match held:
        case Nothing():
            return new.another(x)(y)(alike)
        case Has(n):
            return absurd(clash(n == fresh(y), alike, new.not_theirs(n)(y)(named(n)(Refl()))))


def another_one[Q: Type, P: Type](call: Call[Q, P], x: Nat, y: Nat, fresh: Fn[Nat, Nat], theirs: Fn[Nat, Bool], new: New[fresh, theirs],
                                  named: Pi[Nat, lambda n: Fn[Eq[call.passes(x), Has(n)], Eq[theirs(n), True]]], own: Eq[call.passes(y), Nothing()],
                                  not_same: Fn[Eq[x == y, True], Empty]) -> Eq[body_names(call, fresh)(x) == body_names(call, fresh)(y), False]:
    here: Bool = body_names(call, fresh)(x) == body_names(call, fresh)(y)
    match known(here):
        case Inr(e):
            return e
        case Inl(e):
            alike: Eq[body_names(call, fresh)(x) == fresh(y), True] = trans(sym(cong(lambda z: body_names(call, fresh)(x) == z, own_name(call, fresh, y, own))), e)
            return absurd(not_same(not_the_same(call.passes(x), x, y, fresh, theirs, new, named, alike)))


def body_in_order[Q: Type, P: Type](f: Program[Q], g: Program[P], call: Call[Q, P], fresh: Fn[Nat, Nat], held: Fn[Q, Nat, Bool], have: Fn[P, Nat, Bool],
                                    theirs: Fn[Nat, Bool], kept: Fn[Nat, Bool], body: Ssa[P, g, have], new: New[fresh, theirs],
                                    calling: Calling[Q, P, f, g, call, held, have, theirs, kept]) -> Renames[P, g, body_names(call, fresh), have]:
    return InOrder(
        body.reads_held, body.sources_held, body.given,
        lambda p: lambda n: lambda y: lambda there: lambda e: another_one(
            call, n, y, fresh, theirs, new, lambda m: calling.passes_named(n)(m), calling.gives_own(p)(y)(e),
            lambda same: clash(among(n, given_by(g.item(p))), trans(cong(lambda z: among(z, given_by(g.item(p))), nat_eq_true(n, y, same)), e), body.once(p)(n)(there))),
        lambda p: lambda way: lambda n: lambda y: lambda there: lambda e: lambda alike: not_the_same(
            call.passes(n), n, y, fresh, theirs, new, lambda m: calling.passes_named(n)(m),
            trans(sym(cong(lambda z: body_names(call, fresh)(n) == z, own_name(call, fresh, y, calling.joins_own(p)(way)(y)(e)))), alike)))


def itself(name: Nat) -> Nat:
    return name


def not_given(n: Nat, y: Nat, names: list[Nat], out: Eq[among(n, names), False], into: Eq[among(y, names), True]) -> Eq[n == y, False]:
    match known(n == y):
        case Inr(e):
            return e
        case Inl(e):
            return absurd(clash(among(n, names), trans(cong(lambda z: among(z, names), nat_eq_true(n, y, e)), into), out))


def caller_in_order[Q: Type](f: Program[Q], held: Fn[Q, Nat, Bool], caller: Ssa[Q, f, held]) -> Renames[Q, f, itself, held]:
    return InOrder(
        caller.reads_held, caller.sources_held, caller.given,
        lambda q: lambda n: lambda y: lambda there: lambda e: not_given(n, y, given_by(f.item(q)), caller.once(q)(n)(there), e),
        lambda q: lambda way: lambda n: lambda y: lambda there: lambda e: lambda alike: alike)


def passes_it(argument: Held, fresh: Nat, outer: Fn[Nat, Nat], known_names: Fn[Nat, Bool], some: Eq[is_passed(argument), True],
              there: Pi[Nat, lambda n: Fn[Eq[argument, Has(n)], And[Eq[known_names(n), True], Eq[outer(n), n]]]]) -> Passes[argument, stands_for(argument, fresh), outer, known_names]:
    match argument:
        case Nothing():
            return impossible(some)
        case Has(n):
            at = there(n)(Refl())
            return PassedAs(at.left, at.right)


def same_call_joined[Q: Type, P: Type](
        f: Program[Q], g: Program[P], call: Call[Q, P], fresh: Fn[Nat, Nat], held: Fn[Q, Nat, Bool], have: Fn[P, Nat, Bool],
        theirs: Fn[Nat, Bool], kept: Fn[Nat, Bool], caller: Ssa[Q, f, held], body: Ssa[P, g, have], new: New[fresh, theirs],
        calling: Calling[Q, P, f, g, call, held, have, theirs, kept],
        stale: Fn[Nat, Nat], tells: Fn[list[list[Nat]], Nat], goes: Fn[list[list[Nat]], Nat], start: Q, holds: Fn[Nat, Nat], steps: Nat) -> And[
    Eq[one(spliced(f, g, call, True, itself, body_names(call, fresh)), tells, goes, State(Inl(start), holds, []), steps).at,
       place(two(f, g, call, stale, tells, goes, State(start, holds, []), steps))],
    Eq[one(spliced(f, g, call, True, itself, body_names(call, fresh)), tells, goes, State(Inl(start), holds, []), steps).seen,
       read(two(f, g, call, stale, tells, goes, State(start, holds, []), steps))],
]:
    """A body of several blocks in the place of a call, with a PHI for the result."""
    inner: Fn[Nat, Nat] = body_names(call, fresh)
    frame: Frame[Q, P, f, g, call, True, itself, inner, held, have, kept] = Apart(
        lambda q: lambda x: lambda is_call: lambda e: passes_it(
            call.passes(x), fresh(x), itself, held(q), calling.begins(x)(e), lambda n: lambda at: Both(calling.passes_held(q)(x)(n)(is_call)(at), Refl())),
        calling.at_call,
        lambda p: lambda n: lambda y: lambda there: lambda e: trans(
            cong(lambda z: n == z, own_name(call, fresh, y, calling.gives_own(p)(y)(e))), new.not_theirs(n)(y)(calling.kept_named(n)(there))),
        lambda p: lambda way: lambda n: lambda y: lambda there: lambda e: trans(
            cong(lambda z: n == z, own_name(call, fresh, y, calling.joins_own(p)(way)(y)(e))), new.not_theirs(n)(y)(calling.kept_named(n)(there))),
        calling.afterwards,
        lambda p: lambda v: lambda r: lambda at: lambda is_r: ByPhi(Refl(), lambda n: lambda there: calling.result_new(r)(n)(is_r)(there)))
    return same_call(f, g, call, True, itself, inner, held, have, kept, caller_in_order(f, held, caller),
                     body_in_order(f, g, call, fresh, held, have, theirs, kept, body, new, calling), frame, stale, tells, goes, start, holds, holds,
                     lambda n: lambda e: Refl(), steps)


# -- a body of one block -----------------------------------------------------------------------------

class Returning[Q: Type, P: Type, f: Program[Q], g: Program[P], call: Call[Q, P], held: Fn[Q, Nat, Bool], theirs: Fn[Nat, Bool], r: Nat, v: Nat](Data):
    """The body returns ``v``, and the caller calls that ``r``."""


@dataclass(frozen=True)
class ReturnsIt[Q: Type, P: Type, f: Program[Q], g: Program[P], call: Call[Q, P], held: Fn[Q, Nat, Bool], theirs: Fn[Nat, Bool], r: Nat, v: Nat](
        Returning[Q, P, f, g, call, held, theirs, r, v]):
    is_r: Eq[call.result, Has(r)]
    returns: Pi[P, lambda p: Pi[Nat, lambda w: Fn[Eq[g.item(p), Stops(Has(w))], Eq[w, v]]]]
    # Only the call gives the result, and it has none before.
    gives_others: Pi[Q, lambda q: Eq[among(r, given_by(f.item(q))), False]]
    joins_others: Pi[Q, lambda q: Pi[Nat, lambda way: Eq[among(r, targets(f.moves(q)(way))), False]]]
    not_yet: Pi[Q, lambda q: Fn[Eq[f.item(q), Calls()], Eq[held(q)(r), False]]]
    # Where the result is held the call came before, and what the call reads came before the call. So
    # nothing there gives a value to a name that the call reads.
    gives_after: Pi[Q, lambda q: Pi[Nat, lambda a: Fn[Eq[held(q)(r), True], Eq[call.passes(v), Has(a)], Eq[among(a, given_by(f.item(q))), False]]]]
    joins_after: Pi[Q, lambda q: Pi[Nat, lambda way: Pi[Nat, lambda a: Fn[
        Eq[held(f.next(q)(way))(r), True], Eq[call.passes(v), Has(a)], Eq[among(a, targets(f.moves(q)(way))), False]]]]]


def with_result(r: Nat, place: Nat) -> Fn[Nat, Nat]:
    """The result of the call stands at ``place``, and every other name of the caller is its own."""
    return lambda n: chosen(n == r, place, n)


def other_name(r: Nat, place: Nat, n: Nat, no: Eq[n == r, False]) -> Eq[with_result(r, place)(n), n]:
    return cong(lambda here: chosen(here, place, n), no)


def no_result(r: Nat, y: Nat, names: list[Nat], out: Eq[among(r, names), False], into: Eq[among(y, names), True]) -> Eq[y == r, False]:
    return turned(r, y, not_given(r, y, names, out, into))


def elsewhere(argument: Held, v: Nat, fresh: Nat, y: Nat, names: list[Nat], theirs: Fn[Nat, Bool], not_new: Eq[y == fresh, False], into: Eq[among(y, names), True],
              after: Pi[Nat, lambda a: Fn[Eq[argument, Has(a)], Eq[among(a, names), False]]]) -> Eq[stands_for(argument, fresh) == y, False]:
    """Nothing that the caller does later gives a value to what stands for the result."""
    match argument:
        case Nothing():
            return turned(y, fresh, not_new)
        case Has(a):
            return not_given(a, y, names, after(a)(Refl()), into)


def moved_apart(r: Nat, place: Nat, n: Nat, y: Nat, y_other: Eq[y == r, False], others: Fn[Eq[n == r, False], Eq[n == y, False]], result: Fn[Eq[n == r, True], Eq[place == y, False]]) -> Eq[
    with_result(r, place)(n) == with_result(r, place)(y), False,
]:
    match known(n == r):
        case Inl(e):
            return rewrite(y_other, rewrite(e, result(e)))
        case Inr(e):
            return rewrite(y_other, rewrite(e, others(e)))


def moved_alike(r: Nat, place: Nat, n: Nat, y: Nat, y_other: Eq[y == r, False], result: Fn[Eq[n == r, True], Eq[place == y, False]],
                alike: Eq[with_result(r, place)(n) == with_result(r, place)(y), True]) -> Eq[n == y, True]:
    match known(n == r):
        case Inl(e):
            return absurd(clash(with_result(r, place)(n) == with_result(r, place)(y), alike, moved_apart(
                r, place, n, y, y_other, lambda no: absurd(clash(n == r, e, no)), result)))
        case Inr(e):
            own_y: Eq[with_result(r, place)(y), y] = other_name(r, place, y, y_other)
            own_n: Eq[with_result(r, place)(n), n] = other_name(r, place, n, e)
            return trans(sym(trans(cong(lambda a: a == with_result(r, place)(y), own_n), cong(lambda b: n == b, own_y))), alike)


def held_at(r: Nat, n: Nat, names: Fn[Nat, Bool], is_r: Eq[n == r, True], there: Eq[names(n), True]) -> Eq[names(r), True]:
    return trans(sym(cong(lambda z: names(z), nat_eq_true(n, r, is_r))), there)


def returning_gives[Q: Type, P: Type](f: Program[Q], g: Program[P], call: Call[Q, P], held: Fn[Q, Nat, Bool], theirs: Fn[Nat, Bool], r: Nat, v: Nat,
                                      returning: Returning[Q, P, f, g, call, held, theirs, r, v], q: Q, there: Eq[held(q)(r), True]) -> Pi[
    Nat, lambda a: Fn[Eq[call.passes(v), Has(a)], Eq[among(a, given_by(f.item(q))), False]],
]:
    return lambda a: returning.gives_after(q)(a)(there)


def held_other(r: Nat, n: Nat, names: Fn[Nat, Bool], there: Eq[names(n), True], out: Eq[names(r), False]) -> Eq[n == r, False]:
    match known(n == r):
        case Inr(e):
            return e
        case Inl(e):
            return absurd(clash(names(r), held_at(r, n, names, e, there), out))


def held_before(r: Nat, place: Nat, n: Nat, names: Fn[Nat, Bool], there: Eq[names(n), True], out: Eq[names(r), False]) -> And[Eq[names(n), True], Eq[with_result(r, place)(n), n]]:
    return Both(there, other_name(r, place, n, held_other(r, n, names, there, out)))


def kept_apart(r: Nat, place: Nat, n: Nat, other: Eq[n == r, False], inner_y: Nat, fresh_y: Nat, own: Eq[inner_y, fresh_y], no: Eq[n == fresh_y, False]) -> Eq[
    with_result(r, place)(n) == inner_y, False,
]:
    return trans(cong(lambda a: a == inner_y, other_name(r, place, n, other)), trans(cong(lambda b: n == b, own), no))


def same_held(s: Nat, r: Nat, e: Eq[Has(s), Has(r)]) -> Eq[s, r]:
    match e:
        case Refl():
            return Refl()


def result_place(inner: Fn[Nat, Nat], r: Nat, v: Nat, w: Nat, s: Nat, returned: Eq[w, v], is_r: Eq[s, r]) -> Eq[with_result(r, inner(v))(s), inner(w)]:
    return trans(cong(lambda here: chosen(here, inner(v), s), nat_eq_of_eq(s, r, is_r)), sym(cong(lambda z: inner(z), returned)))


def caller_with_result[Q: Type, P: Type](
        f: Program[Q], g: Program[P], call: Call[Q, P], fresh: Fn[Nat, Nat], held: Fn[Q, Nat, Bool], have: Fn[P, Nat, Bool],
        theirs: Fn[Nat, Bool], kept: Fn[Nat, Bool], caller: Ssa[Q, f, held], new: New[fresh, theirs],
        calling: Calling[Q, P, f, g, call, held, have, theirs, kept], r: Nat, v: Nat, returning: Returning[Q, P, f, g, call, held, theirs, r, v]) -> Renames[
    Q, f, with_result(r, body_names(call, fresh)(v)), held,
]:
    place_of: Nat = body_names(call, fresh)(v)
    return InOrder(
        caller.reads_held, caller.sources_held, caller.given,
        lambda q: lambda n: lambda y: lambda there: lambda e: moved_apart(
            r, place_of, n, y, no_result(r, y, given_by(f.item(q)), returning.gives_others(q), e),
            lambda no: not_given(n, y, given_by(f.item(q)), caller.once(q)(n)(there), e),
            lambda is_r: elsewhere(call.passes(v), v, fresh(v), y, given_by(f.item(q)), theirs, new.not_theirs(y)(v)(calling.gives_named(q)(y)(e)), e,
                                   returning_gives(f, g, call, held, theirs, r, v, returning, q, held_at(r, n, held(q), is_r, there)))),
        lambda q: lambda way: lambda n: lambda y: lambda there: lambda e: lambda alike: moved_alike(
            r, place_of, n, y, no_result(r, y, targets(f.moves(q)(way)), returning.joins_others(q)(way), e),
            lambda is_r: elsewhere(call.passes(v), v, fresh(v), y, targets(f.moves(q)(way)), theirs, new.not_theirs(y)(v)(calling.joins_named(q)(way)(y)(e)), e,
                                   lambda a: returning.joins_after(q)(way)(a)(held_at(r, n, held(f.next(q)(way)), is_r, there))),
            alike))


def same_call_alone[Q: Type, P: Type](
        f: Program[Q], g: Program[P], call: Call[Q, P], fresh: Fn[Nat, Nat], held: Fn[Q, Nat, Bool], have: Fn[P, Nat, Bool],
        theirs: Fn[Nat, Bool], kept: Fn[Nat, Bool], caller: Ssa[Q, f, held], body: Ssa[P, g, have], new: New[fresh, theirs],
        calling: Calling[Q, P, f, g, call, held, have, theirs, kept], r: Nat, v: Nat, returning: Returning[Q, P, f, g, call, held, theirs, r, v],
        stale: Fn[Nat, Nat], tells: Fn[list[list[Nat]], Nat], goes: Fn[list[list[Nat]], Nat], start: Q, first: Eq[held(start)(r), False], holds: Fn[Nat, Nat], steps: Nat) -> And[
    Eq[one(spliced(f, g, call, False, with_result(r, body_names(call, fresh)(v)), body_names(call, fresh)), tells, goes, State(Inl(start), holds, []), steps).at,
       place(two(f, g, call, stale, tells, goes, State(start, holds, []), steps))],
    Eq[one(spliced(f, g, call, False, with_result(r, body_names(call, fresh)(v)), body_names(call, fresh)), tells, goes, State(Inl(start), holds, []), steps).seen,
       read(two(f, g, call, stale, tells, goes, State(start, holds, []), steps))],
]:
    """A body of one block in the place of a call: what it returns is read wherever the result was."""
    inner: Fn[Nat, Nat] = body_names(call, fresh)
    outer: Fn[Nat, Nat] = with_result(r, inner(v))
    frame: Frame[Q, P, f, g, call, False, outer, inner, held, have, kept] = Apart(
        lambda q: lambda x: lambda is_call: lambda e: passes_it(
            call.passes(x), fresh(x), outer, held(q), calling.begins(x)(e),
            lambda n: lambda at: held_before(r, inner(v), n, held(q), calling.passes_held(q)(x)(n)(is_call)(at), returning.not_yet(q)(is_call))),
        calling.at_call,
        lambda p: lambda n: lambda y: lambda there: lambda e: kept_apart(
            r, inner(v), n, calling.result_new(r)(n)(returning.is_r)(there), inner(y), fresh(y), own_name(call, fresh, y, calling.gives_own(p)(y)(e)),
            new.not_theirs(n)(y)(calling.kept_named(n)(there))),
        lambda p: lambda way: lambda n: lambda y: lambda there: lambda e: kept_apart(
            r, inner(v), n, calling.result_new(r)(n)(returning.is_r)(there), inner(y), fresh(y), own_name(call, fresh, y, calling.joins_own(p)(way)(y)(e)),
            new.not_theirs(n)(y)(calling.kept_named(n)(there))),
        calling.afterwards,
        lambda p: lambda w: lambda s: lambda at: lambda is_s: AsItself(result_place(
            inner, r, v, w, s, returning.returns(p)(w)(at), same_held(s, r, trans(sym(is_s), returning.is_r)))))
    return same_call(f, g, call, False, outer, inner, held, have, kept, caller_with_result(f, g, call, fresh, held, have, theirs, kept, caller, new, calling, r, v, returning),
                     body_in_order(f, g, call, fresh, held, have, theirs, kept, body, new, calling), frame, stale, tells, goes, start, holds, holds,
                     lambda n: lambda e: cong(lambda z: holds(z), other_name(r, inner(v), n, held_other(r, n, held(start), e, first))), steps)
