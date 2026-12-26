"""When the runtime takes and releases the lock of a container, translated from its source.

Written by ``python -m pcc.proof.extract_lone_transaction``. Do not edit: change
the runtime and write it again. ``alone`` says that ``pcc_sole_thread`` is 1. Each
function answers whether it gets to the lock words.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool


def takes(alone: Bool) -> Bool:
    """``pcc_container_lock``."""
    return not alone


def releases(alone: Bool) -> Bool:
    """``pcc_container_unlock``."""
    return not alone


def takes_both(alone: Bool) -> Bool:
    """``pcc_container_lock_pair``."""
    return not alone


def releases_both(alone: Bool) -> Bool:
    """``pcc_container_unlock_pair``."""
    return not alone


def waits(alone: Bool) -> Bool:
    """``pcc_container_lock_drain``."""
    return not alone
