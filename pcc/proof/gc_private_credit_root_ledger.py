"""Root-slot and displaced producer credits cannot consume the private FIFO.

The actual stopped root publication ledger accounts for every counted
physical slot and its one displaced/producer temporary. Partition its
other owners into the exact outstanding private rows and remaining
ordinary owners. Then a source release of a named counted root, or of
the actual displaced temporary, has one credit strictly in excess of
all pending FIFO and survivor credits. Mere refcount positivity is not
used to admit such a release. Borrowed/static roots are separate.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,linear
from pcc.proof.prelude import Eq,And,Both,List,Nil,Tt
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collection import Member,inside,tally_hit,tally_more
from pcc.proof.collector_verdict import join,from_object
from pcc.proof.collector_clear import refs_to
from pcc.proof.heap_safety import Heap,Release,Give,Run,Then,Stop,perform
from pcc.proof.gc_root_publication_ledger import Ledger,credits,all_sources,publication_ledger
from pcc.proof.gc_root_ledger_liveness import root_has_count
from pcc.proof.gc_private_tail_credit_history import Budget,OtherCredit,private_budget_run
from pcc.proof.collector_refinement import Layout
from pcc.proof.gc_field_reads_publication import Rebound
from pcc.proof.memory import Memory,Slot


def other_with_private(rows:List[Nat],other:Fn[Nat,Nat])->Fn[Nat,Nat]:
    return lambda q:refs_to(q,rows)+other(q)


def ledger_budget(h:Heap,refs:List[Nat],temporary:Nat,rows:List[Nat],other:Fn[Nat,Nat],
        ledger:Ledger(h,refs,temporary,other_with_private(rows,other)))->Budget(h,rows):
    return lambda q:linear(ledger(q))


def counted_slot_is_other(h:Heap,refs:List[Nat],temporary:Nat,rows:List[Nat],other:Fn[Nat,Nat],
        ledger:Ledger(h,refs,temporary,other_with_private(rows,other)),v:Nat,member:Member[v,refs])->Eq[refs_to(v,rows)<h.owners(v),True]:
    some=tally_more(temporary==v,inside(all_sources,join(from_object(0,refs),Nil()),v),root_has_count(refs,v,member))
    return linear(ledger(v),some)


def displaced_is_other(h:Heap,refs:List[Nat],temporary:Nat,rows:List[Nat],other:Fn[Nat,Nat],
        ledger:Ledger(h,refs,temporary,other_with_private(rows,other)))->Eq[refs_to(temporary,rows)<h.owners(temporary),True]:
    some=tally_hit(temporary==temporary,inside(all_sources,join(from_object(0,refs),Nil()),temporary),nat_eq_refl(temporary))
    return linear(ledger(temporary),some)


def counted_drop_keeps_budget(h:Heap,refs:List[Nat],temporary:Nat,rows:List[Nat],other:Fn[Nat,Nat],
        ledger:Ledger(h,refs,temporary,other_with_private(rows,other)),v:Nat,member:Member[v,refs])->And[
            OtherCredit(h,Release(v),rows),Budget(perform(h,Release(v)),rows)]:
    spare=counted_slot_is_other(h,refs,temporary,rows,other,ledger,v,member)
    run:Run[h,perform(h,Release(v))]=Then(Release(v),linear(spare),Stop())
    return Both(spare,private_budget_run(h,perform(h,Release(v)),rows,run,Both(spare,Tt()),ledger_budget(h,refs,temporary,rows,other,ledger)))


def displaced_publication_drop(h:Heap,k:Layout,m:Memory,b:Nat,o:Nat,old:Nat,new:Nat,slots:List[Slot],xs:List[Nat],ys:List[Nat],
        edit:Rebound[k,m,b,o,old,new,slots,xs,ys],rows:List[Nat],other:Fn[Nat,Nat],
        prior:Ledger(h,xs,new,other_with_private(rows,other)))->And[
            OtherCredit(h,Release(old),rows),Budget(perform(h,Release(old)),rows)]:
    after=publication_ledger(h,k,m,b,o,old,new,slots,xs,ys,edit,other_with_private(rows,other),prior)
    spare=displaced_is_other(h,ys,old,rows,other,after)
    run:Run[h,perform(h,Release(old))]=Then(Release(old),linear(spare),Stop())
    return Both(spare,private_budget_run(h,perform(h,Release(old)),rows,run,Both(spare,Tt()),ledger_budget(h,ys,old,rows,other,after)))
