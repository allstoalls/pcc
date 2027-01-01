"""Replay admitted pointer and count events with actual immortal semantics.

The existing ownership history is interpreted over the ghost heap. Its
logical ownership count includes every strong reference. In real memory
a stable immortal retain/drop does nothing; a mortal count write and a
pointer publication are the same writes as in the ghost memory. This
is a refinement of the admitted ordinary history, not coverage of the
allocator or every mutator entry point.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,rewrite
from pcc.proof.prelude import Eq,And,Both,List,Refl,Inl,Inr,monus
from pcc.proof.memory import Memory,At,Count,Link,put
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap,Acquire,Release,perform
from pcc.proof.collector_verdict import join,from_object
from pcc.proof.collector_refinement import look,branch,otherwise
from pcc.proof.runtime import nonneg,suc
from pcc.proof.refcount_word_history_source import retained_word,dropped_word
from pcc.proof.field_rebind_words_source import published_word
from pcc.proof.root_publication_word_source import published_root
from pcc.proof.gc_field_publish_word_agreement import publish_state
from pcc.proof.gc_ordinary_physical_history import PhysicalHistory,PhysicalEnd,CountRetained,CountDropped,FieldPublished,RootPublished,Observation,observed_history
from pcc.proof.gc_immortal_header_shadow import Mirror,shadow_update,same_update
from pcc.proof.gc_immortal_shadow_source import immortal_retain,immortal_release
from pcc.proof.gc_source_mutator_history import SourceHistory


def real_retain(immortal:Fn[Nat,Bool],m:Memory,q:Nat,n:Nat)->Memory:
    return immortal_retain(m,q) if immortal(q) else retained_word(m,q,n)


def real_drop(immortal:Fn[Nat,Bool],m:Memory,q:Nat,n:Nat)->Memory:
    return immortal_release(m,q) if immortal(q) else dropped_word(m,q,n)


def mirror_retain(immortal:Fn[Nat,Bool],real:Memory,ghost:Memory,q:Nat,n:Nat,
        prior:Mirror[immortal,real,ghost])->Mirror[immortal,real_retain(immortal,real,q,n),retained_word(ghost,q,n)]:
    match look(immortal(q)):
        case Inl(yes):
            return rewrite(yes,shadow_update(immortal,real,ghost,q,nonneg(suc(n)),prior,yes))
        case Inr(no):
            return rewrite(no,same_update(immortal,real,ghost,q,0,Count(nonneg(suc(n))),prior))


def mirror_drop(immortal:Fn[Nat,Bool],real:Memory,ghost:Memory,q:Nat,n:Nat,
        prior:Mirror[immortal,real,ghost])->Mirror[immortal,real_drop(immortal,real,q,n),dropped_word(ghost,q,n)]:
    match look(immortal(q)):
        case Inl(yes):
            return rewrite(yes,shadow_update(immortal,real,ghost,q,nonneg(monus(n,1)),prior,yes))
        case Inr(no):
            return rewrite(no,same_update(immortal,real,ghost,q,0,Count(nonneg(monus(n,1))),prior))


def replay(immortal:Fn[Nat,Bool],real:Memory,h:Heap,ghost:Memory,edges:List[Edge],end:Heap,final:Memory,last:List[Edge],
        history:PhysicalHistory[h,ghost,edges,end,final,last])->Memory:
    match history:
        case PhysicalEnd():return real
        case CountRetained(q,_,_,_,rest):
            return replay(immortal,real_retain(immortal,real,q,h.counts(q)),perform(h,Acquire(q)),retained_word(ghost,q,h.counts(q)),edges,end,final,last,rest)
        case CountDropped(q,_,_,rest):
            return replay(immortal,real_drop(immortal,real,q,h.counts(q)),perform(h,Release(q)),dropped_word(ghost,q,h.counts(q)),edges,end,final,last,rest)
        case RootPublished(k,b,o,old,new,slots,xs,ys,edit,other,ledger,different,apart,rest):
            return replay(immortal,published_root(real,b,o,new),h,published_root(ghost,b,o,new),edges,end,final,last,rest)
        case FieldPublished(s,xs,more,shape,k,b,o,old,new,slots,ys,edit,live,credit,apart,rest):
            match shape:
                case Refl():return replay(immortal,published_word(real,b,o,new),publish_state(h,s,old,new),
                    published_word(ghost,b,o,new),join(from_object(s,ys),more),end,final,last,rest)


def replay_mirror(immortal:Fn[Nat,Bool],real:Memory,h:Heap,ghost:Memory,edges:List[Edge],end:Heap,final:Memory,last:List[Edge],
        history:PhysicalHistory[h,ghost,edges,end,final,last],prior:Mirror[immortal,real,ghost])->Mirror[
        immortal,replay(immortal,real,h,ghost,edges,end,final,last,history),final]:
    match history:
        case PhysicalEnd():return prior
        case CountRetained(q,_,_,_,rest):
            return replay_mirror(immortal,real_retain(immortal,real,q,h.counts(q)),perform(h,Acquire(q)),retained_word(ghost,q,h.counts(q)),
                edges,end,final,last,rest,mirror_retain(immortal,real,ghost,q,h.counts(q),prior))
        case CountDropped(q,_,_,rest):
            return replay_mirror(immortal,real_drop(immortal,real,q,h.counts(q)),perform(h,Release(q)),dropped_word(ghost,q,h.counts(q)),
                edges,end,final,last,rest,mirror_drop(immortal,real,ghost,q,h.counts(q),prior))
        case RootPublished(k,b,o,old,new,slots,xs,ys,edit,other,ledger,different,apart,rest):
            return replay_mirror(immortal,published_root(real,b,o,new),h,published_root(ghost,b,o,new),edges,end,final,last,rest,
                same_update(immortal,real,ghost,b,o,Link(At(new,0)),prior))
        case FieldPublished(s,xs,more,shape,k,b,o,old,new,slots,ys,edit,live,credit,apart,rest):
            match shape:
                case Refl():return replay_mirror(immortal,published_word(real,b,o,new),publish_state(h,s,old,new),
                    published_word(ghost,b,o,new),join(from_object(s,ys),more),end,final,last,rest,
                    same_update(immortal,real,ghost,b,o,Link(At(new,0)),prior))


def both_observed(immortal:Fn[Nat,Bool],real:Memory,h:Heap,ghost:Memory,edges:List[Edge],end:Heap,final:Memory,last:List[Edge],
        history:PhysicalHistory[h,ghost,edges,end,final,last],prior:Mirror[immortal,real,ghost],
        observed:Observation[h,ghost,edges])->And[
            Mirror[immortal,replay(immortal,real,h,ghost,edges,end,final,last,history),final],
            And[Observation[end,final,last],SourceHistory[h,end]]]:
    return Both(replay_mirror(immortal,real,h,ghost,edges,end,final,last,history,prior),observed_history(h,ghost,edges,end,final,last,observed,history))
