"""Source-bound obligations of the Java no-handler throw route.

The current source projection makes borrowing-versus-owning explicit and
verifies the same opaque handle reaches both the walker and terminal report.
A null has no owning handle and goes to the already owned nullReference body.
The shared C walker reads frame records only; pass-only Java marks never enter
another Java frame. No GC ABI, root registration or catch-cleanup theorem is
inferred from this terminal route.
"""
from __future__ import annotations
from pcc.proof.java_throw_source import (
    Delivery, NullReference, Reported, boundary_site, boundary_tail, decoded_pass, own_operand, pass_site,
    throw_nonnull, throw_null,
)
from pcc.proof.memory import Ptr
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import nonneg


def transfer_owned(value: Ptr, clone: Ptr) -> Eq[own_operand(True, value, clone), value]:
    return Refl()


def transfer_borrowed(value: Ptr, clone: Ptr) -> Eq[own_operand(False, value, clone), clone]:
    return Refl()


def pass_marker() -> Eq[pass_site(), 0]:
    return Refl()


def decoded_marker() -> Eq[decoded_pass(), 1]:
    return Refl()


def null_conversion() -> Eq[throw_null(), NullReference(0, True)]:
    return Refl()


def terminal_owner(value: Ptr) -> Eq[throw_nonnull(value), Reported(value, 0, value, True)]:
    return Refl()


def foreign_boundary_is_terminating() -> Eq[boundary_site(), nonneg(0) - nonneg(1)]:
    return Refl()


def foreign_boundary_never_tail_calls() -> Eq[boundary_tail(), False]:
    return Refl()
