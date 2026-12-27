"""What compiled code asks after a call that may raise, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_pending_exception``. Do not edit:
change the runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Nat


def py_err_occurred(count: Nat, pending: Bool) -> Nat:
    """``count`` is the word of ``py_exc_pending_threads`` at byte 192, as it is read
    here; ``pending``: this thread's slot holds an exception."""
    if count == 0:
        return 0
    if not pending:
        return 0
    return 1
