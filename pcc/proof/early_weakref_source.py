"""The successful early weak scan counts each acquired callback hold.

Full-list fallback has one ordered stream; directory mode visits an
ordered stream for each candidate node. A present entry names the actual
_stands_for(wr) argument of a successful _queue_callback_hold; its sole
counted owner acquisition is py_incref and the caller increments the
returned queue count exactly once. Absent entries do not call that helper.

Exact eligibility, complete/finite ordered iterator traversals, live
owners, absence of integer overflow, the successful allocation path,
and the frame for weak metadata, diagnostics and raw directory operations
are explicit source correspondence premises. Failure returns -1 directly
and is outside the successful-count theorem.
"""
from __future__ import annotations

from dataclasses import dataclass
from pcc.proof.collector_batch import at
from pcc.proof.prelude import Cons, List, Maybe, Just, Nil, Nothing
from pcc.proof.runtime import Data, Fn, Nat, suc


class Queue(Data):
    pass


@dataclass(frozen=True)
class Queued(Queue):
    count: Nat
    counts: Fn[Nat,Nat]


def acquire(q: Queue,u: Nat) -> Queue:
    return Queued(suc(q.count),at(u,suc(q.counts(u)),q.counts))


def full_scan(q: Queue,rows: List[Maybe[Nat]]) -> Queue:
    match rows:
        case Nil():
            return q
        case Cons(Nothing(),rest):
            return full_scan(q,rest)
        case Cons(Just(u),rest):
            return full_scan(acquire(q,u),rest)


def directory_scan(q: Queue,rows: List[List[Maybe[Nat]]]) -> Queue:
    match rows:
        case Nil():
            return q
        case Cons(entries,rest):
            return directory_scan(full_scan(q,entries),rest)
