"""Successful subset preparation never writes past its record allocation.

These are memory-safety bounds, not pause or complexity claims. The
source emits at most one row per examined hint and validates the
candidate count before computing count * 16 in the signed 64-bit lane.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,linear,suc,rewrite
from pcc.proof.prelude import Eq,Refl,List,Maybe,Nil,Cons,And,Both,Inl,Inr
from pcc.proof.collector_refinement import look
from pcc.proof.subset_prepare_source import Candidate,eligible,tagged,select


def row_count(rows:List[Candidate])->Nat:
    match rows:
        case Nil():return 0
        case Cons(_,rest):return suc(row_count(rest))


def count_at_most_input(hints:List[Candidate],index:Fn[Nat,Maybe[Nat]],owner:Fn[Nat,Maybe[Nat]],
        full:Fn[Nat,Bool],marked:Fn[Nat,Bool])->Eq[row_count(select(hints,index,owner,full,marked).rows)<=row_count(hints),True]:
    match hints:
        case Nil():return Refl()
        case Cons(p,rest):
            match look(eligible(p,index,owner,full,marked)):
                case Inl(yes):
                    tail=count_at_most_input(rest,index,owner,full,tagged(marked,p.node))
                    return rewrite(yes,linear(tail))
                case Inr(no):
                    tail=count_at_most_input(rest,index,owner,full,marked)
                    return rewrite(no,linear(tail))


def count_after_step(used:Nat,processed:Nat,inserted:Bool,prior:Eq[used<=processed,True])->Eq[
        (suc(used) if inserted else used)<=suc(processed),True]:
    match inserted:
        case True:return linear(prior)
        case False:return linear(prior)


def pair_fits(capacity:Nat,processed:Nat,used:Nat,prior:Eq[used<=processed,True],
        next_row:Eq[processed<capacity,True])->And[
        Eq[used*16+8<=capacity*16,True],Eq[used*16+16<=capacity*16,True]]:
    return Both(linear(prior,next_row),linear(prior,next_row))


def accepted_capacity_fits_i64(capacity:Nat,limit:Eq[capacity<=134217728,True])->Eq[capacity*16<=2147483648,True]:
    return linear(limit)
