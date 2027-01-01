"""From raw groups in the core to certified strict positivity inputs.

Previous groups are listed newest first. Replay starts at the empty
signature. Only a group with a typing derivation and positive tables
can extend it. An inconclusive search has no decision. A negative
decision refutes positivity on the extracted inputs.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Both, Cons, Dec, Eq, Just, List, Maybe, Nil, No, Nothing, Refl, Yes
from pcc.proof.rules_group_input import AllPositive, Inputs, Params, check_all, derive, flag
from pcc.proof.rules_mutual import Group, Headers, Typed, count, prepare, signature
from pcc.proof.rules_observe import Library, Prior
from pcc.proof.rules_record import Terms
from pcc.proof.rules_record_decide import yes
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_typing import Empty_, Valid
from pcc.proof.runtime import Bool, Data, Fn, Nat


type Groups = List[Group]
type Positive[ctx: Terms, lib: Library, g: Group, inputs: Inputs[ctx, lib, g]] = AllPositive(
    ctx, lib, g, count(g.headers), 0, inputs.names
)


def extend(lib: Library, p: Nat, hs: Headers, permission: Fn[Nat, Bool]) -> Library:
    match hs:
        case Nil():
            return lib
        case Cons(h, more):
            return Cons(Prior(p, width(h.indices), permission), extend(lib, p, more, permission))


def publish(ctx: Terms, lib: Library, g: Group, ds: Params[ctx, lib, g, width(g.params), 0]) -> Library:
    p = width(g.params)
    return extend(lib, p, g.headers, lambda i: flag(ctx, lib, g, p, 0, ds, i))


class History[gs: Groups, ctx: Terms, lib: Library](Data):
    """The only generators are the empty signature and an approved extension."""


@dataclass(frozen=True)
class Start(History[Nil(), Nil(), Nil()]):
    pass


@dataclass(frozen=True)
class Added[g: Group, more: Groups, ctx: Terms, lib: Library](History[Cons(g, more), ctx, lib]):
    outer: Terms
    previous: Library
    history: History[more, outer, previous]
    typed: Typed[outer, g]
    inputs: Inputs[outer, previous, g]
    positive: Positive[outer, previous, g, inputs]
    scope: Eq[ctx, signature(outer, g.params, g.headers)]
    library: Eq[lib, publish(outer, previous, g, inputs.parameters)]


class State[gs: Groups](Data):
    pass


@dataclass(frozen=True)
class Loaded[gs: Groups](State[gs]):
    ctx: Terms
    library: Library
    valid: Valid[ctx]
    history: History[gs, ctx, library]


class Judgment[gs: Groups, g: Group](Data):
    pass


@dataclass(frozen=True)
class Examined[gs: Groups, g: Group](Judgment[gs, g]):
    state: State[gs]
    typed: Typed[state.ctx, g]
    inputs: Inputs[state.ctx, state.library, g]
    decision: Dec[Positive[state.ctx, state.library, g, inputs]]


def inspect(depth: Nat, fuel: Nat, gs: Groups, s: State[gs], g: Group) -> Maybe[Judgment[gs, g]]:
    match prepare(fuel, s.ctx, s.valid, g):
        case Nothing():
            return Nothing()
        case Just(Both(d, rs)):
            match derive(depth, fuel, s.ctx, s.library, g, rs):
                case Nothing():
                    return Nothing()
                case Just(inputs):
                    return Just(Examined(s, Both(d, rs), inputs, check_all(
                        s.ctx, s.library, g, count(g.headers), 0, inputs.names
                    )))


def register(gs: Groups, g: Group, verdict: Judgment[gs, g]) -> Maybe[State[Cons(g, gs)]]:
    match verdict:
        case Examined(s, typed, inputs, No(_)):
            return Nothing()
        case Examined(s, typed, inputs, Yes(ok)):
            return Just(Loaded(
                signature(s.ctx, g.params, g.headers), publish(s.ctx, s.library, g, inputs.parameters),
                typed.left.names, Added(s.ctx, s.library, s.history, typed, inputs, ok, Refl(), Refl()),
            ))


def replay(depth: Nat, fuel: Nat, gs: Groups) -> Maybe[State[gs]]:
    match gs:
        case Nil():
            return Just(Loaded(Nil(), Nil(), Empty_(), Start()))
        case Cons(g, more):
            match replay(depth, fuel, more):
                case Nothing():
                    return Nothing()
                case Just(s):
                    match inspect(depth, fuel, more, s, g):
                        case Nothing():
                            return Nothing()
                        case Just(d):
                            return register(more, g, d)


def extract(depth: Nat, fuel: Nat, gs: Groups, g: Group) -> Maybe[Judgment[gs, g]]:
    match replay(depth, fuel, gs):
        case Nothing():
            return Nothing()
        case Just(s):
            return inspect(depth, fuel, gs, s, g)


def answer(gs: Groups, g: Group, outcome: Maybe[Judgment[gs, g]]) -> Maybe[Bool]:
    match outcome:
        case Nothing():
            return Nothing()
        case Just(d):
            return Just(yes(d.decision))
