"""Compiled code reads for itself whether an exception is pending.

After a call that may raise, code for ELF x86-64 reads this thread's own slot
(``self_backend_call_flags.IS_THREAD_WORD_SET``) and calls nothing.
``py_err_occurred`` answers from a count of the threads that have an exception
as well, so the two agree because of what the count is: the exceptions of the
other threads and this one's. ``answers``: with that count it says exactly
whether the slot holds one. ``kept_by_set`` and ``kept_by_swap``: the two
functions that change the slot leave such a count. That another thread adds and
removes only its own part is their being the only ones, which the translation
checks; the instruction that reads the slot is not part of the proof.

Elsewhere the code reads the word that ``py_err_occurred`` reads first and
calls it only where the word is not 0 (``ZERO_WHILE_CLEAR``). Another thread may change the
word between that read and the function's own, so ``asked`` has both. It is
always what the function itself answers for one of the two values it could have
read there: ``answers_alike``. The function reads two places and writes none, so
leaving the call out changes nothing else; ``pending_exception_source.py`` is
translated from it and from the backend's table.
"""
from __future__ import annotations

from pcc.proof.pending_exception_source import number, py_err_occurred, py_tls_exc_set, py_tls_exc_swap_slot
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Nat, linear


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


def answers(others: Nat, pending: Bool) -> Eq[py_err_occurred(others + number(pending), pending), number(pending)]:
    """``others``: how many other threads have a pending exception."""
    match pending:
        case True:
            return Refl()
        case False:
            match others:
                case 0:
                    return Refl()
                case _:
                    return Refl()


def kept_by_set(others: Nat, pending: Bool, given: Bool) -> Eq[
    py_tls_exc_set(others + number(pending), pending, given), others + number(given),
]:
    match pending:
        case True:
            match given:
                case True:
                    return Refl()
                case False:
                    return linear()
        case False:
            match given:
                case True:
                    return linear()
                case False:
                    return linear()


def kept_by_swap(others: Nat, pending: Bool, given: Bool, rooted: Bool) -> Eq[
    py_tls_exc_swap_slot(others + number(pending), pending, given, rooted), others + number(given),
]:
    match pending:
        case True:
            match given:
                case True:
                    return Refl()
                case False:
                    return linear()
        case False:
            match given:
                case True:
                    return linear()
                case False:
                    match rooted:
                        case True:
                            return linear()
                        case False:
                            return linear()
