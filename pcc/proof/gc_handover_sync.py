"""Private/handed block ownership and exact current identity admission.

The whole-collector correctness theorem additionally needs complete
visitors, valid current roots/counts and actual heap layout. A handover
record is an unowned address hint and may denote a replacement object.
"""
from __future__ import annotations
from pcc.proof.gc_handover_sync_source import H, Handover, admitted, finish_piece, open_piece, reset, transfer, visit
from pcc.proof.handover import after_handover, keep_owned_path, keep_borrowed_path
from pcc.proof.candidate_revalidation import counted
from pcc.proof.reachability import Path, Trace
from pcc.proof.vectors import Fin, Vec, lookup
from pcc.proof.collection_overlap import guards_closed
from pcc.proof.collection_overlap_source import may_start, may_stop_advance, may_concurrent_advance
from pcc.proof.prelude import And, Cons, Eq, Inl, Inr, List, Nil, Refl
from pcc.proof.runtime import Bool, Nat, linear, rewrite, suc
from pcc.proof.loops import known
from pcc.proof.arithmetic import nat_eq_refl

def opened_hides_chain(pending: List[Nat],handed: List[Nat],active: Bool) -> Eq[
        visit(open_piece(H(pending,handed,active))),Nil[Nat]()]:
    return Refl()

def transfer_preserves_successor(block: Nat,rest: List[Nat],handed: List[Nat],active: Bool) -> Eq[
        transfer(H(Cons(block,rest),handed,active),False,False),H(rest,Cons(block,handed),active)]:
    return Refl()

def partial_transfer_hidden(block: Nat,rest: List[Nat],handed: List[Nat]) -> Eq[
        visit(transfer(H(Cons(block,rest),handed,True),False,False)),Nil[Nat]()]:
    return Refl()

def reset_keeps_inflight(block: Nat,rest: List[Nat],handed: List[Nat]) -> Eq[
        reset(transfer(H(Cons(block,rest),handed,True),False,False)),
        H(rest,Cons(block,handed),True)]:
    return Refl()

def closed_transfer_visible(block: Nat,rest: List[Nat],handed: List[Nat]) -> Eq[
        visit(finish_piece(transfer(H(Cons(block,rest),handed,True),False,False))),
        Cons(block,handed)]:
    return Refl()

def closed_reset_detaches_once(pending: List[Nat],handed: List[Nat]) -> Eq[
        reset(reset(finish_piece(H(pending,handed,True)))),H(pending,Nil[Nat](),False)]:
    return Refl()

def lost_frees_only_consumed(block: Nat,rest: List[Nat],handed: List[Nat],active: Bool,
        discard: Bool) -> Eq[transfer(H(Cons(block,rest),handed,active),True,discard),
        H(rest,handed,active)]:
    return Refl()

def discard_does_not_publish(block: Nat,rest: List[Nat],handed: List[Nat],active: Bool) -> Eq[
        transfer(H(Cons(block,rest),handed,active),False,True),H(rest,handed,active)]:
    return Refl()

def absent_hint_rejected(flags: Bool) -> Eq[admitted(False,False,flags),False]:
    return Refl()

def flag_mismatch_rejected(cell: Bool,large: Bool) -> Eq[admitted(cell,large,False),False]:
    match cell:
        case True:
            return Refl()
        case False:
            match large:
                case True:
                    return Refl()
                case False:
                    return Refl()

def live_replacement_admitted() -> Eq[admitted(True,False,True),True]:
    return Refl()

def exact_large_replacement_admitted() -> Eq[admitted(False,True,True),True]:
    return Refl()


def exact_collect_excludes_incremental(materialized: Bool,begin: Bool,active: Bool,
        demote: Bool,awaits: Bool) -> And[
        Eq[may_start(True,materialized,begin,active),False],
        And[Eq[may_stop_advance(True,materialized,begin,active),False],
            Eq[may_concurrent_advance(True,materialized,active,demote,awaits),False]]]:
    return guards_closed(True,materialized,begin,active,demote,awaits,Refl())


def current_borrowed_root_safe[n: Nat](marks: Vec[Bool,n],root: Fin[n],
        trace: Trace[n],position: Fin[n],path: Path[n,root,trace,position],
        cell: Bool,large: Bool,flags: Bool,total: Nat,internal: Nat,held: Bool,finalized: Bool) -> Eq[
        lookup(after_handover(marks,root,trace,admitted(cell,large,flags),total,
                              internal,held,True,finalized),position),True]:
    return keep_borrowed_path(marks,root,trace,position,path,admitted(cell,large,flags),
                              total,internal,held,finalized)


def current_external_owner_safe[n: Nat](marks: Vec[Bool,n],root: Fin[n],
        trace: Trace[n],position: Fin[n],path: Path[n,root,trace,position],
        cell: Bool,large: Bool,flags: Bool,more: Nat,internal: Nat,held: Bool,
        rooted: Bool,finalized: Bool) -> Eq[
        lookup(after_handover(marks,root,trace,admitted(cell,large,flags),
                              counted(suc(more),internal,held),internal,held,rooted,finalized),
               position),True]:
    return keep_owned_path(marks,root,trace,position,path,admitted(cell,large,flags),
                           more,internal,held,rooted,finalized)


def occurrences(blocks: List[Nat],key: Nat) -> Nat:
    match blocks:
        case Nil():
            return 0
        case Cons(block,rest):
            return (1 if block==key else 0)+occurrences(rest,key)


def owners(h: Handover,key: Nat) -> Nat:
    return occurrences(h.pending,key)+occurrences(h.handed,key)


def transfer_conserves_each_identity(block: Nat,rest: List[Nat],handed: List[Nat],
        active: Bool,key: Nat) -> Eq[
        owners(transfer(H(Cons(block,rest),handed,active),False,False),key),
        owners(H(Cons(block,rest),handed,active),key)]:
    match known(block==key):
        case Inl(same):
            return rewrite(same,linear())
        case Inr(other):
            return rewrite(other,linear())


def discard_removes_one_owner(block: Nat,rest: List[Nat],handed: List[Nat],
        active: Bool) -> Eq[
        owners(H(Cons(block,rest),handed,active),block),
        suc(owners(transfer(H(Cons(block,rest),handed,active),False,True),block))]:
    return rewrite(nat_eq_refl(block),linear())
