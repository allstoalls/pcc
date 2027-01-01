"""Source ordinary field traffic cannot debit the private FIFO/survivors.

The new credit is reserved at the actual retain, the displaced credit at
the actual Take of the old strong field. Give spends only the retained
credit; Release spends only the displaced one. We keep their multiplicity
even when old == new or either target occurs repeatedly in the private
rows. No fresh OtherCredit premise is needed for those debits.

A refinement cut keeps the outstanding transaction credits in the budget
as extra reservations across a lock/unlock poll; admissible intervening
moves must separately preserve that augmented reservation.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,Bool,linear,rewrite
from pcc.proof.prelude import Eq,Refl,Cons,List,And,Both,Inl,Inr,Tt,sym,cong,trans
from pcc.proof.arithmetic import nat_eq_refl,nat_eq_true
from pcc.proof.collector_refinement import look,Layout
from pcc.proof.collector_clear import refs_to
from pcc.proof.collection import tally,Ref,Member,Edge,inside
from pcc.proof.collector_verdict import join,from_object
from pcc.proof.heap_safety import Heap,Acquire,Release,Take,Give,Run,perform,Stop,Then,raised,lowered,tally_swap
from pcc.proof.gc_private_tail_credit_history import Budget,PrivateRun,OtherCredit,private_budget_run,other_raise
from pcc.proof.gc_mutator_field_moves import after_new,after_displace,after_publish,after_finish,field_swap_publish,field_swap_finish
from pcc.proof.gc_refcount_word_agreement import flipped_false
from pcc.proof.gc_field_reads_publication import Rebound
from pcc.proof.gc_field_edge_agreement import prior_old_edge
from pcc.proof.memory import Memory,Slot


def reserve_raise(f:Fn[Nat,Nat],rows:List[Nat],v:Nat,q:Nat,
        prior:Eq[refs_to(q,rows)<=f(q),True])->Eq[refs_to(q,Cons(v,rows))<=raised(f,v)(q),True]:
    match look(v==q):
        case Inl(yes):
            match nat_eq_true(v,q,yes):
                case Refl():return rewrite(yes,linear(prior))
        case Inr(no):return rewrite(no,rewrite(flipped_false(v,q,no),prior))


def reserve_retain(h:Heap,rows:List[Nat],v:Nat,budget:Budget(h,rows))->Budget(after_new(h,v),Cons(v,rows)):
    return lambda q:reserve_raise(h.owners,rows,v,q,budget(q))


def reserve_take(h:Heap,rows:List[Nat],s:Nat,v:Nat,budget:Budget(h,rows))->Budget(perform(h,Take(s,v)),Cons(v,rows)):
    return lambda q:reserve_raise(h.owners,rows,v,q,budget(q))


def reserve_swap(h:Heap,rows:List[Nat],a:Nat,b:Nat,
        two:Budget(h,Cons(a,Cons(b,rows))))->Budget(h,Cons(b,Cons(a,rows))):
    return lambda q:trans(cong(lambda n:n<=h.owners(q),tally_swap(q==b,q==a,tally(q==a,refs_to(q,rows)),refs_to(q,rows),Refl())),two(q))


def reserve_spare(h:Heap,rows:List[Nat],v:Nat,reserved:Budget(h,Cons(v,rows)))->Eq[refs_to(v,rows)<h.owners(v),True]:
    more=trans(sym(cong(lambda hit:tally(hit,refs_to(v,rows))<=h.owners(v),nat_eq_refl(v))),reserved(v))
    return linear(more)


def spend_reserved(f:Fn[Nat,Nat],rows:List[Nat],v:Nat,q:Nat,
        enough:Eq[refs_to(q,Cons(v,rows))<=f(q),True])->Eq[refs_to(q,rows)<=lowered(f,v)(q),True]:
    match look(v==q):
        case Inl(yes):
            match nat_eq_true(v,q,yes):
                case Refl():
                    more=trans(sym(cong(lambda hit:tally(hit,refs_to(v,rows))<=f(v),yes)),enough)
                    return rewrite(yes,linear(more))
        case Inr(no):
            same=trans(sym(cong(lambda hit:tally(hit,refs_to(q,rows))<=f(q),flipped_false(v,q,no))),enough)
            return rewrite(no,same)


def give_reserved(h:Heap,rows:List[Nat],s:Nat,v:Nat,
        reserved:Budget(h,Cons(v,rows)))->And[OtherCredit(h,Give(s,v),rows),Budget(perform(h,Give(s,v)),rows)]:
    return Both(reserve_spare(h,rows,v,reserved),lambda q:spend_reserved(h.owners,rows,v,q,reserved(q)))


def release_reserved(h:Heap,rows:List[Nat],v:Nat,
        reserved:Budget(h,Cons(v,rows)))->And[OtherCredit(h,Release(v),rows),Budget(perform(h,Release(v)),rows)]:
    return Both(reserve_spare(h,rows,v,reserved),lambda q:spend_reserved(h.owners,rows,v,q,reserved(q)))


def transaction_reserve(h:Heap,rows:List[Nat],s:Nat,old:Nat,new:Nat,budget:Budget(h,rows))->Budget(
        after_displace(h,s,old,new),Cons(new,Cons(old,rows))):
    incoming=reserve_retain(h,rows,new,budget)
    two=reserve_take(after_new(h,new),Cons(new,rows),s,old,incoming)
    return reserve_swap(after_displace(h,s,old,new),rows,old,new,two)


def publish_reserve(h:Heap,rows:List[Nat],s:Nat,old:Nat,new:Nat,budget:Budget(h,rows))->And[
        OtherCredit(after_displace(h,s,old,new),Give(s,new),Cons(old,rows)),Budget(after_publish(h,s,old,new),Cons(old,rows))]:
    return give_reserved(after_displace(h,s,old,new),Cons(old,rows),s,new,transaction_reserve(h,rows,s,old,new,budget))


def field_swap_private(h:Heap,rows:List[Nat],s:Nat,old:Nat,new:Nat,budget:Budget(h,rows),
        source_live:Eq[h.live(s),True],new_live:Eq[h.live(new),True],old_edge:Member[Ref(s,old),h.edges])->And[
        PrivateRun(h,after_finish(h,s,old,new),rows,field_swap_finish(h,s,old,new,source_live,new_live,old_edge)),
        Budget(after_finish(h,s,old,new),rows)]:
    after=publish_reserve(h,rows,s,old,new,budget)
    # Reserve the incoming credit independently of the displaced one for
    # the weaker original PrivateRun predicate.
    retained=reserve_retain(h,rows,new,budget)
    still:Budget(after_displace(h,s,old,new),Cons(new,rows))=lambda q:other_raise(after_new(h,new),Cons(new,rows),old,q,retained)
    plain=reserve_spare(after_displace(h,s,old,new),rows,new,still)
    done=release_reserved(after_publish(h,s,old,new),rows,old,after.right)
    return Both(Both(Tt(),Both(Tt(),Both(plain,Both(done.left,Tt())))),done.right)


def actual_field_swap_private(h:Heap,k:Layout,m:Memory,d:Nat,o:Nat,source:Nat,old:Nat,new:Nat,
        slots:List[Slot],xs:List[Nat],ys:List[Nat],edit:Rebound[k,m,d,o,old,new,slots,xs,ys],more:List[Edge],
        prior:Pi[Fn[Nat,Bool],lambda batch:Pi[Nat,lambda q:Eq[
            inside(batch,join(from_object(source,xs),more),q),inside(batch,h.edges,q)]]],
        rows:List[Nat],budget:Budget(h,rows),source_live:Eq[h.live(source),True],new_live:Eq[h.live(new),True])->And[
            PrivateRun(h,after_finish(h,source,old,new),rows,field_swap_finish(h,source,old,new,source_live,new_live,
                prior_old_edge(h,k,m,d,o,source,old,new,slots,xs,ys,edit,more,prior))),
            Budget(after_finish(h,source,old,new),rows)]:
    return field_swap_private(h,rows,source,old,new,budget,source_live,new_live,
        prior_old_edge(h,k,m,d,o,source,old,new,slots,xs,ys,edit,more,prior))
