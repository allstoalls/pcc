"""Compiled code asks for a pending exception only when some thread has one.

After a call that may raise, the typed x86-64 route reads the word that
``py_err_occurred`` reads first and calls it only where the word is not 0
(``self_backend_call_flags.ZERO_WHILE_CLEAR``). Another thread may change the
word between that read and the function's own, so ``asked`` has both. It is
always what the function itself answers for one of the two values it could have
read there: ``answers_alike``. The function reads two places and writes none, so
leaving the call out changes nothing else; ``pending_exception_source.py`` is
translated from it and from the backend's table.
"""
from __future__ import annotations

from pcc.proof.pending_exception_source import py_err_occurred
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Nat


def asked(first: Nat, second: Nat, pending: Bool) -> Nat:
    """The answer the code goes on with: ``first`` is its own read of the word,
    ``second`` the one of the call."""
    if first == 0:
        return 0
    return py_err_occurred(second, pending)


def quiet(pending: Bool) -> Eq[py_err_occurred(0, pending), 0]:
    """No thread has a pending exception, so this one has none."""
    return Refl()


def answers_alike(first: Nat, second: Nat, pending: Bool) -> Eq[
    asked(first, second, pending), py_err_occurred(first if first == 0 else second, pending),
]:
    match first:
        case 0:
            return Refl()
        case _:
            return Refl()
