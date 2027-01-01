"""At extension unlock the managed NEW owner is a registered root word."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,nonneg,linear
from pcc.proof.prelude import Eq,And,Both,Cons,Nil,Just,trans
from pcc.proof.memory import Memory,Ptr,At,Link,Count,same_ptr
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.gc_root_owner_witnesses import RootSlots,RootNamed,RootEnd,CountedCredit,protected_live
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.capi_method_result_root_source import at_unlock,managed_slot,owner_slots


def result_is_registered()->Eq[managed_slot()<owner_slots(),True]:
    return linear()


def managed_result(h:Heap,m:Memory,b:Nat,o:Nat,raw:Ptr,q:Nat,good:Sound[h],
        owner:Eq[1<=h.owners(q),True])->And[
            Eq[at_unlock(m,At(b,o),raw,At(q,0),False).heap(b)(o),Link(At(q,0))],
            And[RootSlots[h,Cons(Just(q),Nil())],Eq[h.live(q),True]]]:
    credit=CountedCredit(owner)
    return Both(put_here(m,b,o,Link(At(q,0))),Both(RootNamed(credit,RootEnd()),protected_live(h,q,good,credit)))


def header_frame(h:Heap,m:Memory,b:Nat,o:Nat,raw:Ptr,q:Nat,words:CountWords(h,m),
        apart:Pi[Nat,lambda v:Fn[Eq[h.live(v),True],Eq[same_ptr(At(v,0),At(b,o)),False]]])->CountWords(
            h,at_unlock(m,At(b,o),raw,At(q,0),False)):
    return lambda v:lambda live:trans(put_away(m,b,o,Link(At(q,0)),v,0,apart(v)(live)),words(v)(live))


def raw_result(m:Memory,b:Nat,o:Nat,r:Nat,t:Nat,value:Ptr,apart:Eq[same_ptr(At(b,o),At(r,t)),False])->And[
        Eq[at_unlock(m,At(b,o),At(r,t),value,True).heap(r)(t),Link(value)],
        Eq[at_unlock(m,At(b,o),At(r,t),value,True).heap(b)(o),m.heap(b)(o)]]:
    return Both(put_here(m,r,t,Link(value)),put_away(m,r,t,Link(value),b,o,apart))
