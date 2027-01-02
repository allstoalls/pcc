"""Actual full-phase and control word publication.

The initialized full state is published in the stopped entry before the
release store of BUILD; phase transition updates are release stores.
The phase-zero release is after cleanup. A reader outside exclusive
graph/table/world admission may see an earlier phase; its first read
is only a hint. Mutator _stop and concurrent _concurrent_batch acquire
their own protection and recheck phase and exact-collector exclusion
before _advance dereferences state. A new cycle is not admitted while
the preceding collector worker still lives. The proof state describes
only the completed exclusive transitions, not transient cleanup writes.

The shared pause budget is sampled with acquire load once per slice;
an accepted nonnegative setter atomically exchanges it, returning the
prior word at the exchange. A negative setter reads without writing.
GC enable and threshold words are individually acquire/read and
release/write, not an atomic three-threshold tuple transaction.
PCC_GC_THRESHOLD writes the first one the same way, before the
configuration is published (gc_setting.py).
Counters increment atomically and relaxed loads are individual
observations, not a coherent sampling of multiple counters. No claim
of wall-clock progress or a hard pause deadline is made by this cut.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Data,Int,Nat,nonneg,negsuc


class Cycle(Data):
    pass


@dataclass(frozen=True)
class C(Cycle):
    phase: Nat
    live: Bool
    worker: Bool


def can_begin(c: Cycle) -> Bool:
    return c.phase==0 and not c.worker


def begin(c: Cycle) -> Cycle:
    return C(1,True,False) if can_begin(c) else c


def enter_phase(c: Cycle,next: Nat) -> Cycle:
    return C(next,True,c.worker)


def finish(c: Cycle) -> Cycle:
    return C(0,False,c.worker)


def reader_may_advance(observed: Nat,current: Cycle,lease: Bool,
        collecting: Bool,materialized: Bool) -> Bool:
    # observed is a hint; the actual exclusive admission uses current.
    return lease and current.phase!=0 and not collecting and not materialized


class Exchange(Data):
    pass


@dataclass(frozen=True)
class Exchanged(Exchange):
    previous: Nat
    current: Nat


def budget_set(old: Nat,requested: Int) -> Exchange:
    match requested:
        case nonneg(n):
            return Exchanged(old,n)
        case negsuc(_):
            return Exchanged(old,old)


def threshold_set(old: Nat,requested: Int) -> Nat:
    match requested:
        case nonneg(n):
            return n
        case negsuc(_):
            return old
