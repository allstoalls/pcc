"""The new super path cleans only and all of its acquired operand roots."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,linear,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Nothing,Just,Inl,Inr,cong,trans,sym
from pcc.proof.collector_refinement import look
from pcc.proof.arithmetic import nat_eq_true,band_left
from pcc.proof.collector_finish import size_of
from pcc.proof.collector_clear import refs_to
from pcc.proof.callback_hold_ownership import refs_append,size_append
from pcc.proof.super_proxy_roots_source import (Read,Owned,Unbound,Rejected,prefix,operand_limit,result_slot,
    owned_frame_words,borrowed_frame_words,cleanup_indices,cleanup_values,result_ready,transfer_result)


def prefix_bound(reads:List[Read],limit:Nat)->Eq[size_of(prefix(reads,limit))<=limit,True]:
    match limit,reads:
        case 0,_:return Refl()
        case _,Nil():return linear()
        case _,Cons(Owned(_),rest):return linear(prefix_bound(rest,limit-1))
        case _,Cons(Unbound(),_):return linear()
        case _,Cons(Rejected(),_):return linear()


def cleanup_length(n:Nat)->Eq[size_of(cleanup_indices(n)),n]:
    match n:
        case 0:return Refl()
        case _:return linear(cleanup_length(n-1))


def no_result_slot(n:Nat,limit:Eq[n<=operand_limit(),True])->Eq[refs_to(result_slot(),cleanup_indices(n)),0]:
    match n:
        case 0:return Refl()
        case _:
            match look(result_slot()==n-1):
                case Inl(yes):
                    bad:Eq[False,True]=linear(limit,nat_eq_true(result_slot(),n-1,yes))
                    return impossible(bad)
                case Inr(other):
                    return rewrite(other,no_result_slot(n-1,linear(limit)))


def cleanup_multiset(vals:List[Nat],q:Nat)->Eq[refs_to(q,cleanup_values(vals)),refs_to(q,vals)]:
    match vals:
        case Nil():return Refl()
        case Cons(v,rest):
            exact=refs_append(q,cleanup_values(rest),Cons(v,Nil()))
            aligned=trans(exact,cong(lambda n:n+refs_to(q,Cons(v,Nil())),cleanup_multiset(rest,q)))
            match look(q==v):
                case Inl(yes):return trans(aligned,rewrite(yes,linear()))
                case Inr(no):return trans(aligned,rewrite(no,linear()))


def complete_prefix_cleanup(reads:List[Read],q:Nat)->Eq[
        refs_to(q,cleanup_values(prefix(reads,operand_limit()))),refs_to(q,prefix(reads,operand_limit()))]:
    return cleanup_multiset(prefix(reads,operand_limit()),q)


def actual_result_untouched(reads:List[Read])->Eq[refs_to(result_slot(),cleanup_indices(size_of(prefix(reads,operand_limit())))),0]:
    return no_result_slot(size_of(prefix(reads,operand_limit())),prefix_bound(reads,operand_limit()))


def result_frame_geometry()->Eq[result_slot()<owned_frame_words(),True]:
    return Refl()


def result_returned(v:Maybe[Nat])->Eq[transfer_result(v),v]:
    return Refl()


def ready_reads_all_three(reads:List[Read],error:Bool,ready:Eq[result_ready(reads,error),True])->Eq[
        size_of(prefix(reads,operand_limit())),operand_limit()]:
    return nat_eq_true(size_of(prefix(reads,operand_limit())),operand_limit(),
        band_left(size_of(prefix(reads,operand_limit()))==operand_limit(),not error,ready))
