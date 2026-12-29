"""A successful zero early-weak return added no callback ownership.

The proof uses both actual source projections, including the nested
directory traversal and its full-list fallback. Consequently a quiet
collection can carry its actual post-hold counts through this part of the
weak pass. The non-owning target/list writes and auxiliary frame still
need their own actual storage witnesses.
"""
from __future__ import annotations

from pcc.proof.early_weakref_source import Queue, Queued, acquire, directory_scan, full_scan
from pcc.proof.prelude import And, Both, Cons, Eq, Just, List, Maybe, Nil, Nothing, Refl, trans
from pcc.proof.runtime import Bool, Fn, Nat, impossible


def zero_full(q: Queue,rows: List[Maybe[Nat]],v: Nat,
        zero: Eq[full_scan(q,rows).count,0]) -> And[
        Eq[q.count,0],Eq[full_scan(q,rows).counts(v),q.counts(v)]]:
    match rows:
        case Nil():
            return Both(zero,Refl())
        case Cons(Nothing(),rest):
            return zero_full(q,rest,v,zero)
        case Cons(Just(u),rest):
            match zero_full(acquire(q,u),rest,v,zero):
                case Both(was_zero,_):
                    return impossible(was_zero)


def zero_directory(q: Queue,rows: List[List[Maybe[Nat]]],v: Nat,
        zero: Eq[directory_scan(q,rows).count,0]) -> And[
        Eq[q.count,0],Eq[directory_scan(q,rows).counts(v),q.counts(v)]]:
    match rows:
        case Nil():
            return Both(zero,Refl())
        case Cons(entries,rest):
            match zero_directory(full_scan(q,entries),rest,v,zero):
                case Both(middle_zero,later):
                    match zero_full(q,entries,v,middle_zero):
                        case Both(initial_zero,earlier):
                            return Both(initial_zero,trans(later,earlier))


def actual_early(q: Queue,available: Bool,rows: List[Maybe[Nat]],directory: List[List[Maybe[Nat]]]) -> Queue:
    return directory_scan(q,directory) if available else full_scan(q,rows)


def zero_queued_counts(counts: Fn[Nat,Nat],available: Bool,rows: List[Maybe[Nat]],
        directory: List[List[Maybe[Nat]]],v: Nat,
        zero: Eq[actual_early(Queued(0,counts),available,rows,directory).count,0]) -> Eq[
        actual_early(Queued(0,counts),available,rows,directory).counts(v),counts(v)]:
    match available:
        case False:
            match zero_full(Queued(0,counts),rows,v,zero):
                case Both(_,same):
                    return same
        case True:
            match zero_directory(Queued(0,counts),directory,v,zero):
                case Both(_,same):
                    return same
