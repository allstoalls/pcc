"""Recover quiet retirement's raised-count equation from the actual hold result.

The actual hold proof supplies post-hold count words. A quiet transition
to the disposal snapshot must preserve those counted words. Nonobjects
are outside the exact counted universe and have zero model counts.
This derives the old observation premise rather than postulating
header-count agreement for every candidate independently.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Int,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,List,Maybe,trans,sym,cong,Inl,Inr
from pcc.proof.memory import Cell,Count,Flags,Memory,Out
from pcc.proof.integer import pos
from pcc.proof.collector_ground import Ground
from pcc.proof.collector_hold import Answered,Answers,raised
from pcc.proof.collector_settle import Once
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_refinement import look
from pcc.proof.collector_dispose import Deal
from pcc.proof.gc_disposal_quiet_hold_exact import raised_once,plus_hold


def count_nat(c:Cell)->Nat:
    match c:
        case Count(i):return pos(i)
        case _:return 0


def actual_post_hold_counts(d:Deal,s:Ground,g:Fn[Nat,Flags],old:Fn[Nat,Nat],code:Int,out:Out[Int],
        answer:Answered[s,g,raised(old,d.items),code,out],v:Nat,
        thing:Eq[s.thing(v),True],word:Eq[d.j.s.base.heap(v)(0),Count(nonneg(d.counts(v)))],
        quiet_word:Eq[d.j.s.base.heap(v)(0),answer.after.heap(v)(0)])->Eq[d.counts(v),raised(old,d.items)(v)]:
    match answer:
        case Answers(after,ended,kept):
            return cong(count_nat,trans(sym(word),trans(quiet_word,kept.counted(v)(thing))))


def from_hold_result(d:Deal,s:Ground,g:Fn[Nat,Flags],old:Fn[Nat,Nat],code:Int,out:Out[Int],
        answer:Answered[s,g,raised(old,d.items),code,out],once:Once(d.items),
        thing_same:Pi[Nat,lambda v:Eq[d.j.s.thing(v),s.thing(v)]],
        words:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[d.j.s.base.heap(v)(0),Count(nonneg(d.counts(v)))]]],
        quiet_words:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[d.j.s.base.heap(v)(0),answer.after.heap(v)(0)]]],
        absent_old:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),False],Eq[old(v),0]]],
        absent_new:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),False],Eq[d.counts(v),0]]],
        absent_batch:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),False],Eq[listed(v,d.items),False]]],
        v:Nat)->Eq[d.counts(v),raised(old,d.items)(v)]:
    match look(d.j.s.thing(v)):
        case Inl(live):
            return actual_post_hold_counts(d,s,g,old,code,out,answer,v,trans(sym(thing_same(v)),live),words(v)(live),quiet_words(v)(live))
        case Inr(no):
            zero:Eq[raised(old,d.items)(v),0]=trans(raised_once(old,d.items,once,v),rewrite(absent_batch(v)(no),absent_old(v)(no)))
            return trans(absent_new(v)(no),sym(zero))
