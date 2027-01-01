"""A deferred FIFO debit shares the combined outstanding private-credit budget.

The raw queue row's two words are read before returning its counted
owner. Each other queue row and every survivor credit remain budgeted.
The current raw row is not freed yet: callbacks execute between the
count cut and the subsequent private free, while disjoint header
updates preserve its physical words.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg,linear,rewrite
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,And,Both,Tt,monus,cong,trans
from pcc.proof.memory import Memory,At,Count,Done,bind,release,same_ptr
from pcc.proof.collection import into
from pcc.proof.collector_refinement import and_false
from pcc.proof.collector_clear import can_pay,releases
from pcc.proof.collector_yard import every
from pcc.proof.heap_safety import Heap,Sound,Release,perform
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.checked_count_words_source import checked_drop
from pcc.proof.gc_checked_count_word_agreement import actual_checked_drop
from pcc.proof.gc_drop_owner_rows import owner_budget_next
from pcc.proof.gc_private_tail_count_step import header_positive
from pcc.proof.gc_private_tail_credit_history import Budget,to_pays
from pcc.proof.callback_hold_ownership import append
from pcc.proof.root_transfer import put_away
from pcc.proof.gc_deferred_queue_physical_rows import (QueueRow,Row,QueueWords,QueueApart,QueueFrame,queue_framed,queue_read,owner_rows,head)


def header_queue_frame(m:Memory,u:Nat,count:Nat,rows:List[QueueRow],apart:QueueApart(u,rows))->QueueFrame(m,checked_drop(m,u,count),rows):
    match rows:
        case Nil():return Tt()
        case Cons(Row(cell,_),rest):return Both(lambda o:put_away(m,u,0,Count(nonneg(monus(count,1))),cell,o,
            rewrite(apart.left,and_false(o==0))),header_queue_frame(m,u,count,rest,apart.right))


def debit_queue(h:Heap,m:Memory,cell:Nat,u:Nat,rest:List[QueueRow],survivors:List[Nat],
        queue:QueueWords[m,Cons(Row(cell,u),rest)],away:QueueApart(u,Cons(Row(cell,u),rest)),good:Sound[h],words:CountWords(h,m),
        budget:Budget(h,append(owner_rows(Cons(Row(cell,u),rest)),survivors)))->And[
        Eq[release(m,At(u,0)),Done(checked_drop(m,u,h.counts(u)),Tt())],
        And[Sound[perform(h,Release(u))],And[CountWords(perform(h,Release(u)),checked_drop(m,u,h.counts(u))),
            And[Budget(perform(h,Release(u)),append(owner_rows(rest),survivors)),
                QueueWords[checked_drop(m,u,h.counts(u)),Cons(Row(cell,u),rest)]]]]]:
    tail=append(owner_rows(rest),survivors)
    pay=to_pays(h,Cons(u,tail),budget)
    owned:Eq[1<=h.owners(u),True]=linear(can_pay(lambda v:every(v),h.owners,u,tail,pay,Refl()))
    positive=header_positive(h.counts(u),h.owners(u),into(h.edges,u),h.held(u),owned,good.exact(u))
    actual=actual_checked_drop(h,m,u,words,good,owned,positive)
    cut=releases(m,u,h.counts(u),words(u)(good.owned(u)(owned)),linear(positive))
    next_budget=owner_budget_next(h,u,tail,pay)
    next_words=queue_framed(m,checked_drop(m,u,h.counts(u)),Cons(Row(cell,u),rest),queue,
        header_queue_frame(m,u,h.counts(u),Cons(Row(cell,u),rest),away))
    return Both(cut,Both(actual.left,Both(actual.right,Both(lambda q:next_budget(q)(Refl()),next_words))))
