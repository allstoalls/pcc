"""Every enumerated ordinary no-park path preserves caller ownership.

The source supplies every local return and loop-repetition check. An
explicit fail-stop path may retain its local lease, but not consume an
owner it never acquired. Ten cross-function transfer primitives are
listed separately and need their own paired contracts.
"""
from __future__ import annotations

from pcc.proof.no_park_lexical_source import lexical_paths
from pcc.proof.prelude import Eq, Just, Maybe, Nothing, Refl
from pcc.proof.runtime import Bool, Nat, impossible, suc


def replay(depth: Nat,events: list[Bool]) -> Maybe[Nat]:
    match events:
        case []:
            return Just(depth)
        case [True,*rest]:
            return replay(suc(depth),rest)
        case [False,*rest]:
            match depth:
                case 0:
                    return Nothing()
                case _:
                    return replay(depth-1,rest)


def one_safe(events: list[Bool],end: Nat) -> Bool:
    match replay(0,events):
        case Nothing():
            return False
        case Just(depth):
            return depth==end


def all_safe(paths: list[tuple[list[Bool],Nat]]) -> Bool:
    match paths:
        case []:
            return True
        case [(events,end),*rest]:
            return one_safe(events,end) and all_safe(rest)


def source_paths_safe() -> Eq[all_safe(lexical_paths()),True]:
    return Refl()


def replay_offset(outer: Nat,local: Nat,events: list[Bool],end: Nat,
        ran: Eq[replay(local,events),Just(end)]) -> Eq[
        replay(outer+local,events),Just(outer+end)]:
    """A successful local trace leaves every caller-owned level alone."""
    match events:
        case []:
            match ran:
                case Refl():
                    return Refl()
        case [True,*rest]:
            return replay_offset(outer,suc(local),rest,end,ran)
        case [False,*rest]:
            match local:
                case 0:
                    return impossible(ran)
                case _:
                    return replay_offset(outer,local-1,rest,end,ran)


def ordinary_preserves_caller(outer: Nat,events: list[Bool],ran: Eq[replay(0,events),Just(0)]) -> Eq[
        replay(outer,events),Just(outer)]:
    # A return is admitted only with exactly its original local depth.
    return replay_offset(outer,0,events,0,ran)
