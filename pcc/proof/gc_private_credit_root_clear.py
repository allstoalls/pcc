"""An actual counted root clear needs no new producer credit.

At the publication cut with no incoming managed temporary, the counted
root roster and the private FIFO/survivor roster are disjoint sources
of external credits. Clearing a counted root removes its own credit;
the remaining private owner budget stays intact even if both slots
named the same object. The fast source's ordinary LetGo event is tied
to that counted roster member. Deferred physical last-owner custody is
covered separately by the queue transfer theorem.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,Type,linear
from pcc.proof.prelude import Eq,Refl,And,Both,List,Nil,Tt
from pcc.proof.collection import Member,inside
from pcc.proof.collector_verdict import join,from_object
from pcc.proof.collector_clear import refs_to
from pcc.proof.heap_safety import Heap,Release,Give,Run,Then,Stop,perform
from pcc.proof.gc_root_publication_ledger import all_sources
from pcc.proof.gc_root_ledger_liveness import root_has_count
from pcc.proof.gc_private_tail_credit_history import Budget,OtherCredit,private_budget_run
from pcc.proof.cleared_roots import LetGo,let_go


def ClearLedger(h:Heap,refs:List[Nat],private:List[Nat],other:Fn[Nat,Nat])->Type:
    return Pi[Nat,lambda q:Eq[h.owners(q),inside(all_sources,join(from_object(0,refs),Nil()),q)+refs_to(q,private)+other(q)]]


def clear_budget(h:Heap,refs:List[Nat],private:List[Nat],other:Fn[Nat,Nat],ledger:ClearLedger(h,refs,private,other))->Budget(h,private):
    return lambda q:linear(ledger(q))


def counted_root_spare(h:Heap,refs:List[Nat],private:List[Nat],other:Fn[Nat,Nat],ledger:ClearLedger(h,refs,private,other),
        v:Nat,member:Member[v,refs])->Eq[refs_to(v,private)<h.owners(v),True]:
    return linear(ledger(v),root_has_count(refs,v,member))


def counted_clear_preserves_private(h:Heap,refs:List[Nat],private:List[Nat],other:Fn[Nat,Nat],ledger:ClearLedger(h,refs,private,other),
        v:Nat,member:Member[v,refs])->And[Eq[let_go(False,False,v),[LetGo(v)]],
            And[OtherCredit(h,Release(v),private),Budget(perform(h,Release(v)),private)]]:
    spare=counted_root_spare(h,refs,private,other,ledger,v,member)
    run:Run[h,perform(h,Release(v))]=Then(Release(v),linear(spare),Stop())
    return Both(Refl(),Both(spare,private_budget_run(h,perform(h,Release(v)),private,run,Both(spare,Tt()),clear_budget(h,refs,private,other,ledger))))


def counted_give_preserves_private(h:Heap,refs:List[Nat],private:List[Nat],other:Fn[Nat,Nat],ledger:ClearLedger(h,refs,private,other),
        s:Nat,v:Nat,member:Member[v,refs],run:Run[h,perform(h,Give(s,v))])->OtherCredit(h,Give(s,v),private):
    return counted_root_spare(h,refs,private,other,ledger,v,member)
