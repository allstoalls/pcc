"""Prove that a stopped visitor cannot recycle its retired next cursor."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,suc,linear
from pcc.proof.prelude import List,Cons,Nil,Eq,Refl,And,Both,Inl,Inr,trans,sym,cong,absurd
from pcc.proof.collector_refinement import look,true_is_false
from pcc.proof.collection import or_left,or_right
from pcc.proof.collector_verdict import or_other
from pcc.proof.local_frame_cursor_source import (
    Pool,Queues,Descriptor,retire,enter_visit,exit_visit,flush,contains,
    remaining_free,next_is,withdrawn,visit_row,
)


def retire_during_visit(depth:Nat,free:List[Nat],pending:List[Nat],node:Nat)->Eq[
        retire(Queues(suc(depth),free,pending),node),Queues(suc(depth),free,Cons(node,pending))]:
    return Refl()


def nested_visit_keeps_pending(depth:Nat,free:List[Nat],pending:List[Nat])->Eq[
        exit_visit(enter_visit(Queues(suc(depth),free,pending))),Queues(suc(depth),free,pending)]:
    return Refl()


def outermost_visit_drains(free:List[Nat],pending:List[Nat])->Eq[
        exit_visit(Queues(1,free,pending)),Queues(0,flush(free,pending),Nil())]:
    return Refl()


def take_excludes_cursor(free:List[Nat],cursor:Nat,absent:Eq[contains(free,cursor),False])->And[
        Eq[next_is(free,cursor),False],Eq[contains(remaining_free(free),cursor),False]]:
    match free:
        case Nil():return Both(Refl(),Refl())
        case Cons(node,rest):
            match look(node==cursor),look(contains(rest,cursor)):
                case Inl(same),_:
                    return absurd(true_is_false(contains(free,cursor),or_left(node==cursor,contains(rest,cursor),same),absent))
                case Inr(_),Inl(found):
                    return absurd(true_is_false(contains(free,cursor),or_right(node==cursor,contains(rest,cursor),found),absent))
                case Inr(no),Inr(tail):
                    return Both(no,tail)


def kept_in_flush(free:List[Nat],pending:List[Nat],node:Nat,found:Eq[contains(free,node),True])->Eq[
        contains(flush(free,pending),node),True]:
    match pending:
        case Nil():return found
        case Cons(head,rest):
            return kept_in_flush(Cons(head,free),rest,node,or_right(head==node,contains(free,node),found))


def retired_in_flush(free:List[Nat],pending:List[Nat],node:Nat,found:Eq[contains(pending,node),True])->Eq[
        contains(flush(free,pending),node),True]:
    match pending:
        case Nil():return absurd(true_is_false(False,found,Refl()))
        case Cons(head,rest):
            match look(head==node):
                case Inl(same):
                    return kept_in_flush(Cons(head,free),rest,node,or_left(head==node,contains(free,node),same))
                case Inr(no):
                    return retired_in_flush(Cons(head,free),rest,node,or_other(head==node,contains(rest,node),found,no))


def withdrawn_link_and_skip(old:Descriptor,borrowed:Bool)->And[
        Eq[withdrawn(old).following,old.following],Eq[visit_row(withdrawn(old),borrowed),False]]:
    return Both(Refl(),Refl())


def entry_fits_chunk(index:Nat,in_chunk:Eq[index<256,True])->Eq[
        32+index*80+80<=20512,True]:
    return linear(in_chunk)


def entries_do_not_overlap(a:Nat,b:Nat,ordered:Eq[a<b,True])->Eq[
        32+a*80+80<=32+b*80,True]:
    return linear(ordered)


from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.local_frame_cursor_source import Frame
from pcc.proof.runtime import nonneg


def inner_exit_keeps_retirement(depth:Nat,free:List[Nat],pending:List[Nat])->Eq[
        exit_visit(Queues(suc(suc(depth)),free,pending)),Queues(suc(depth),free,pending)]:
    return Refl()


def retired_cursor_not_reusable(depth:Nat,free:List[Nat],pending:List[Nat],cursor:Nat,
        absent:Eq[contains(free,cursor),False])->And[
        Eq[next_is(retire(Queues(suc(depth),free,pending),cursor).free,cursor),False],
        Eq[contains(retire(Queues(suc(depth),free,pending),cursor).retired,cursor),True]]:
    return Both(take_excludes_cursor(free,cursor,absent).left,
        or_left(cursor==cursor,contains(pending,cursor),nat_eq_refl(cursor)))


def owned_visitor_selects_positive(next:Nat,n:Nat)->And[
        Eq[visit_row(Frame(next,True,nonneg(n)),False),0<n],
        Eq[visit_row(Frame(next,True,nonneg(n)),True),False]]:
    match n:
        case 0:return Both(Refl(),Refl())
        case _:return Both(Refl(),Refl())


def borrowed_visitor_selects_negative(next:Nat,n:Nat)->And[
        Eq[visit_row(Frame(next,True,nonneg(0)-nonneg(n)),True),0<n],
        Eq[visit_row(Frame(next,True,nonneg(0)-nonneg(n)),False),False]]:
    match n:
        case 0:return Both(Refl(),Refl())
        case _:return Both(Refl(),Refl())
