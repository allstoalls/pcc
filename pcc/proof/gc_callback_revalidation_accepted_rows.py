"""Accepted source revalidation rows retain the original object identity.

The saved array pointer, fresh index lookup and current node object
word describe the same row. The accepted zero-finalizer flag update
does not touch those words or any live counted header. The resulting
row is suitable for the actual stable disposal-row witness.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,Bool
from pcc.proof.prelude import Eq,And,Both,trans,sym,cong
from pcc.proof.memory import Memory,At,Link,Flags,same_ptr
from pcc.proof.collector_refinement import Layout
from pcc.proof.callback_hold_ownership_source import Captured,valid
from pcc.proof.callback_hold_ownership import checked_current
from pcc.proof.callback_revalidation_writes_source import revalidate_write
from pcc.proof.gc_callback_revalidation_writes import accepted_word_frame
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.heap_safety import Heap


def accepted_words(m:Memory,k:Layout,desk:Nat,start:Nat,b:Nat,i:Nat,q:Nat,saved:Nat,current:Nat,owner:Nat,
        held:Bool,retire:Bool,zero:Bool,f:Flags,
        accepted:Eq[valid(Captured(q,saved,current,owner,held,retire)),True],
        indexed:Eq[k.node(q),current],row:Eq[m.heap(desk)(start+i*8),Link(At(saved,0))],
        node_owner:Eq[m.heap(current)(0),Link(At(owner,0))],record:Eq[m.heap(b)(i*16),Link(At(q,0))],
        array_apart:Eq[same_ptr(At(desk,start+i*8),At(current,16)),False],
        owner_apart:Eq[same_ptr(At(current,0),At(current,16)),False],
        record_apart:Eq[same_ptr(At(b,i*16),At(current,16)),False])->And[
            Eq[revalidate_write(m,desk,start,b,i,Captured(q,saved,current,owner,held,retire),zero,f).heap(desk)(start+i*8),Link(At(k.node(q),0))],
            And[Eq[revalidate_write(m,desk,start,b,i,Captured(q,saved,current,owner,held,retire),zero,f).heap(current)(0),Link(At(q,0))],
                Eq[revalidate_write(m,desk,start,b,i,Captured(q,saved,current,owner,held,retire),zero,f).heap(b)(i*16),Link(At(q,0))]]]:
    same=checked_current(q,saved,current,owner,held,retire,accepted)
    row_same=trans(sym(same.right.left),sym(indexed))
    owner_same=same.right.right.left
    return Both(trans(accepted_word_frame(m,desk,start,b,i,q,saved,current,owner,held,retire,zero,f,accepted,
        desk,start+i*8,array_apart),trans(row,cong(lambda n:Link(At(n,0)),row_same))),
        Both(trans(accepted_word_frame(m,desk,start,b,i,q,saved,current,owner,held,retire,zero,f,accepted,
            current,0,owner_apart),trans(node_owner,cong(lambda n:Link(At(n,0)),owner_same))),
            trans(accepted_word_frame(m,desk,start,b,i,q,saved,current,owner,held,retire,zero,f,accepted,b,i*16,record_apart),record)))


def accepted_count_frame(h:Heap,m:Memory,desk:Nat,start:Nat,b:Nat,i:Nat,q:Nat,saved:Nat,current:Nat,owner:Nat,
        held:Bool,retire:Bool,zero:Bool,f:Flags,accepted:Eq[valid(Captured(q,saved,current,owner,held,retire)),True],
        words:CountWords(h,m),apart:Pi[Nat,lambda v:Fn[Eq[h.live(v),True],Eq[same_ptr(At(v,0),At(current,16)),False]]])->CountWords(
            h,revalidate_write(m,desk,start,b,i,Captured(q,saved,current,owner,held,retire),zero,f)):
    return lambda v:lambda live:trans(accepted_word_frame(m,desk,start,b,i,q,saved,current,owner,held,retire,zero,f,
        accepted,v,0,apart(v)(live)),words(v)(live))
