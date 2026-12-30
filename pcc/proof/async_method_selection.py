"""The selected plain async descriptor can use its tuple ABI after a
vector decline. Pending errors and a call that already ran never retry.
The method identity was captured before a later class mutation.
"""
from __future__ import annotations

from pcc.proof.prelude import Eq, Refl, cong
from pcc.proof.runtime import Bool, Fn, Nat


def calls(method: Nat, receiver: Nat, selected: Bool, pending: Bool) -> list[Nat]:
    if selected or pending:
        return []
    return [method, receiver]


def did_not_retry(method: Nat, receiver: Nat, pending: Bool) -> Eq[
    calls(method, receiver, True, pending), []
]:
    return Refl()


def pending_error(method: Nat, receiver: Nat) -> Eq[
    calls(method, receiver, False, True), []
]:
    return Refl()


def same_coroutine(method: Nat, receiver: Nat, resolve_again: Nat, run: Fn[list[Nat], Nat],
                   unchanged: Eq[method, resolve_again]) -> Eq[
    run(calls(method, receiver, False, False)), run([resolve_again, receiver])
]:
    return cong(lambda chosen: run([chosen, receiver]), unchanged)
