"""Private survivor credits survive other admitted heap moves, including GC.

A pending array entry is one external owner in the exact heap equation.
Other threads and terminal callbacks may retain or release their own
references, transfer fields, publish roots, or even collect another
batch. A debit must have an owner *besides* the outstanding private
credits. This is the per-operation ownership-provenance obligation;
ordinary refcount positivity alone cannot establish it. The theorem
preserves the entire pending credit budget for every finite run under
that obligation, and Sound makes every remaining entry live.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,Type,linear,rewrite
from pcc.proof.prelude import Eq,Refl,List,And,Both,Unit,Inl,Inr,trans,cong,monus
from pcc.proof.collector_refinement import look
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collector_clear import refs_to,Pays
from pcc.proof.collector_yard import every
from pcc.proof.heap_safety import (Heap,Sound,Run,Stop,Then,Move,Acquire,Release,Link,Unlink,Take,Give,Allocate,Root,Unroot,Hold,Unhold,Dispose,Collect,
    perform,raised,lowered,run_good)


def Budget(h:Heap,rows:List[Nat])->Type:
    return Pi[Nat,lambda q:Eq[refs_to(q,rows)<=h.owners(q),True]]


def OtherCredit(h:Heap,move:Move,rows:List[Nat])->Type:
    match move:
        case Release(v):return Eq[refs_to(v,rows)<h.owners(v),True]
        case Give(_,v):return Eq[refs_to(v,rows)<h.owners(v),True]
        case _:return Unit


def other_raise(h:Heap,rows:List[Nat],v:Nat,q:Nat,budget:Budget(h,rows))->Eq[refs_to(q,rows)<=raised(h.owners,v)(q),True]:
    match look(v==q):
        case Inl(here):return rewrite(here,linear(budget(q)))
        case Inr(away):return rewrite(away,budget(q))


def other_lower(h:Heap,rows:List[Nat],v:Nat,q:Nat,budget:Budget(h,rows),spare:Eq[refs_to(v,rows)<h.owners(v),True])->Eq[
        refs_to(q,rows)<=lowered(h.owners,v)(q),True]:
    match look(v==q):
        case Inl(here):
            match nat_eq_true(v,q,here):
                case Refl():return rewrite(here,linear(spare))
        case Inr(away):return rewrite(away,budget(q))


def other_move(h:Heap,move:Move,rows:List[Nat],budget:Budget(h,rows),other:OtherCredit(h,move,rows),q:Nat)->Eq[
        refs_to(q,rows)<=perform(h,move).owners(q),True]:
    match move:
        case Acquire(v):return other_raise(h,rows,v,q,budget)
        case Release(v):return other_lower(h,rows,v,q,budget,other)
        case Link(_,_):return budget(q)
        case Unlink(_,_):return budget(q)
        case Take(_,v):return other_raise(h,rows,v,q,budget)
        case Give(_,v):return other_lower(h,rows,v,q,budget,other)
        case Allocate(v):return other_raise(h,rows,v,q,budget)
        case Root(_):return budget(q)
        case Unroot(_):return budget(q)
        case Hold(_):return budget(q)
        case Unhold(_):return budget(q)
        case Dispose(_):return budget(q)
        case Collect(_,_,_):return budget(q)


def PrivateRun(h:Heap,end:Heap,rows:List[Nat],run:Run[h,end])->Type:
    match run:
        case Stop():return Unit
        case Then(move,_,rest):return And[OtherCredit(h,move,rows),PrivateRun(perform(h,move),end,rows,rest)]


def private_budget_run(h:Heap,end:Heap,rows:List[Nat],run:Run[h,end],allowed:PrivateRun(h,end,rows,run),budget:Budget(h,rows))->Budget(end,rows):
    match run:
        case Stop():return budget
        case Then(move,_,rest):return private_budget_run(perform(h,move),end,rows,rest,allowed.right,
            lambda q:other_move(h,move,rows,budget,allowed.left,q))


def actual_pending_live(h:Heap,end:Heap,rows:List[Nat],run:Run[h,end],allowed:PrivateRun(h,end,rows,run),
        budget:Budget(h,rows),good:Sound[h],v:Nat,member:Eq[1<=refs_to(v,rows),True])->Eq[end.live(v),True]:
    nxt=private_budget_run(h,end,rows,run,allowed,budget)
    return run_good(h,end,run,good).owned(v)(linear(member,nxt(v)))


def to_pays(h:Heap,rows:List[Nat],budget:Budget(h,rows))->Pays(lambda v:every(v),h.owners,rows):
    return lambda q:lambda _:budget(q)
