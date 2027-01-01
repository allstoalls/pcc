"""Physical revalidation writes preserve the captured object and counts.

A revalidated accepted node still names exactly the saved object.
The record object word is unchanged even when the row is rejected.
Source geometry separates raw candidate/record writes and node flags
from all live object header words. Ownership reclassification can
therefore be applied to the same counted memory after these writes.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,Bool,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,trans
from pcc.proof.memory import Memory,At,Null,Link,Count,State,Flags,Bits,flags_or,Cell,same_ptr
from pcc.proof.callback_hold_ownership_source import Record,Captured,EmptyRecord,valid
from pcc.proof.callback_hold_ownership import checked_current
from pcc.proof.callback_revalidation_writes_source import blank,dropped,finalized_zero,revalidate_write
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.gc_callback_record_identity_words import separate
from pcc.proof.heap_safety import Heap
from pcc.proof.gc_refcount_word_agreement import CountWords


def blank_word(m:Memory,desk:Nat,start:Nat,i:Nat)->Eq[blank(m,desk,start,i).heap(desk)(start+i*8),Link(Null())]:
    return put_here(m,desk,start+i*8,Link(Null()))


def dropped_word(m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat,
        apart:Eq[same_ptr(At(desk,start+i*8),At(b,i*16+8)),False])->Eq[
            dropped(m,desk,start,b,i).heap(desk)(start+i*8),Link(Null())]:
    return trans(put_away(blank(m,desk,start,i),b,i*16+8,Count(nonneg(2)),desk,start+i*8,apart),
        blank_word(m,desk,start,i))


def dropped_state(m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat)->Eq[
        dropped(m,desk,start,b,i).heap(b)(i*16+8),Count(nonneg(2))]:
    return put_here(blank(m,desk,start,i),b,i*16+8,Count(nonneg(2)))


def dropped_object(m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat,q:Nat,
        apart:Eq[same_ptr(At(b,i*16),At(desk,start+i*8)),False],word:Eq[m.heap(b)(i*16),Link(At(q,0))])->Eq[
            dropped(m,desk,start,b,i).heap(b)(i*16),Link(At(q,0))]:
    state_apart:Eq[same_ptr(At(b,i*16),At(b,i*16+8)),False]=rewrite(separate(i,i),Refl())
    return trans(put_away(blank(m,desk,start,i),b,i*16+8,Count(nonneg(2)),b,i*16,state_apart),
        trans(put_away(m,desk,start+i*8,Link(Null()),b,i*16,apart),word))


def rejected_words(m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat,q:Nat,saved:Nat,current:Nat,owner:Nat,held:Bool,retire:Bool,
        zero:Bool,f:Flags,rejected:Eq[valid(Captured(q,saved,current,owner,held,retire)),False],
        array_apart:Eq[same_ptr(At(desk,start+i*8),At(b,i*16+8)),False],
        object_apart:Eq[same_ptr(At(b,i*16),At(desk,start+i*8)),False],object_word:Eq[m.heap(b)(i*16),Link(At(q,0))])->And[
            Eq[revalidate_write(m,desk,start,b,i,Captured(q,saved,current,owner,held,retire),zero,f).heap(desk)(start+i*8),Link(Null())],
            And[Eq[revalidate_write(m,desk,start,b,i,Captured(q,saved,current,owner,held,retire),zero,f).heap(b)(i*16+8),Count(nonneg(2))],
                Eq[revalidate_write(m,desk,start,b,i,Captured(q,saved,current,owner,held,retire),zero,f).heap(b)(i*16),Link(At(q,0))]]]:
    return rewrite(rejected,Both(dropped_word(m,desk,start,b,i,array_apart),Both(dropped_state(m,desk,start,b,i),
        dropped_object(m,desk,start,b,i,q,object_apart,object_word))))


def zero_flag_frame(m:Memory,node:Nat,f:Flags,b:Nat,o:Nat,apart:Eq[same_ptr(At(b,o),At(node,16)),False])->Eq[
        finalized_zero(m,node,f).heap(b)(o),m.heap(b)(o)]:
    return put_away(m,node,16,State(flags_or(f,Bits(False,False,False,True,False,False,False))),b,o,apart)


def accepted_word_frame(m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat,q:Nat,saved:Nat,current:Nat,owner:Nat,held:Bool,retire:Bool,
        zero:Bool,f:Flags,accepted:Eq[valid(Captured(q,saved,current,owner,held,retire)),True],
        at:Nat,o:Nat,apart:Eq[same_ptr(At(at,o),At(current,16)),False])->Eq[
            revalidate_write(m,desk,start,b,i,Captured(q,saved,current,owner,held,retire),zero,f).heap(at)(o),m.heap(at)(o)]:
    match zero:
        case False:return rewrite(accepted,Refl())
        case True:return rewrite(accepted,zero_flag_frame(m,current,f,at,o,apart))


def rejected_count_frame(h:Heap,m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat,words:CountWords(h,m),
        arrays:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[same_ptr(At(q,0),At(desk,start+i*8)),False]]],
        records:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],Eq[same_ptr(At(q,0),At(b,i*16+8)),False]]])->CountWords(
            h,dropped(m,desk,start,b,i)):
    return lambda q:lambda live:trans(
        put_away(blank(m,desk,start,i),b,i*16+8,Count(nonneg(2)),q,0,records(q)(live)),
        trans(put_away(m,desk,start+i*8,Link(Null()),q,0,arrays(q)(live)),words(q)(live)))
