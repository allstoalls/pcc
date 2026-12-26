"""One attempt to prepend a module state to the extension GC roots.

A head is a word. records(h) lists all entries reachable through its
immutable links. Registration allocates a fresh record and never reclaims
one. The strong CAS returns the actual old head and changes it exactly on
equality. These are the model assumptions. The two results cover any head
observed at that instant, including after an arbitrary number of retries.
They do not establish progress, allocator safety or hardware memory ordering.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Fn, Nat, rewrite


def attempt(previous: Nat, observed: Nat, node: Nat, records: Fn[Nat, list[Nat]]) -> list[Nat]:
    if observed == previous:
        return [node, *records(previous)]
    return records(observed)


def published(previous: Nat, observed: Nat, node: Nat, records: Fn[Nat, list[Nat]],
              success: Eq[observed == previous, True]) -> Eq[
    attempt(previous, observed, node, records), [node, *records(observed)]
]:
    match nat_eq_true(observed, previous, success):
        case Refl():
            return rewrite(nat_eq_refl(observed), Refl())


def contended(previous: Nat, observed: Nat, node: Nat, records: Fn[Nat, list[Nat]],
              retry: Eq[observed == previous, False]) -> Eq[
    attempt(previous, observed, node, records), records(observed)
]:
    return rewrite(retry, Refl())
