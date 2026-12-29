"""Actual incremental/full collector admission guard projection.

The stopped entry reads collecting/materialized after the stop, and
the concurrent entry reads them inside its graph lock. Only those
entries call the internal start/advance bodies in the runtime module.
The phase-active, demote and awaits-verdict values reflect actual reads.
Successful registration, no-park ownership, memory visibility, and the
runtime world-stop theorem's state correspondence are explicit premises.
Raw internal C ABI calls bypassing the official entry contract are not
certified.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool


def may_start(collecting: Bool,materialized: Bool,begin: Bool,active: Bool) -> Bool:
    return not (collecting or materialized) and (begin and not active)


def may_stop_advance(collecting: Bool,materialized: Bool,begin: Bool,active: Bool) -> Bool:
    return not (collecting or materialized) and (not begin and active)


def may_concurrent_advance(collecting: Bool,materialized: Bool,active: Bool,demote: Bool,awaits: Bool) -> Bool:
    return active and (not collecting and (not materialized and (not demote or not awaits)))
