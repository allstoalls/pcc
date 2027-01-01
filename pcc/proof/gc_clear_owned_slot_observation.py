"""One actual role-1 clear removes exactly its observed strong edge.

The same indexed physical field witness used for ordinary replacement
locates the old word and its role. Clearing uses NULL, not a replacement
managed owner. Derive the before/after physical Reads and graph counts
while preserving duplicate edges and every other strong/plain field.
Queue record allocation and publication are separate raw-memory frames.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,nonneg
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,trans,sym
from pcc.proof.memory import Memory,Slot,Field,At,Null,Link,put
from pcc.proof.collection import Edge,Ref,Member,tally,inside
from pcc.proof.heap_safety import Heap,Unlink,perform,tally_swap
from pcc.proof.collector_refinement import Layout,Reads,NoSlots,Weak,Plain,Strong
from pcc.proof.collector_verdict import from_object,join
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.gc_field_reads_publication import FramedSlots,FrameEnd,FrameWeak,FramePlain,FrameStrong,Rebound,RebindHere,RebindWeak,RebindPlain,RebindStrong
from pcc.proof.gc_field_edge_agreement import prior_old_edge,remove_inside,cancel_tally
from pcc.proof.gc_ordinary_physical_history import EdgeWords


def cleared(m:Memory,b:Nat,o:Nat)->Memory:
    return put(m,At(b,o),0,Link(Null()))


def after_fields(k:Layout,m:Memory,b:Nat,o:Nat,slots:List[Slot],refs:List[Nat],
        frame:FramedSlots[k,m,b,o,slots,refs])->Reads[k,cleared(m,b,o),slots,refs]:
    match slots,frame:
        case Nil(),FrameEnd():return NoSlots()
        case Cons(Field(p,role),tail),FrameWeak(weak,more):
            return Weak(weak,after_fields(k,m,b,o,tail,refs,more))
        case Cons(Field(At(d,j),role),tail),FramePlain(value,strong,apart,word,plain,other,more):
            return Plain(value,strong,apart,trans(put_away(m,b,o,Link(Null()),d,j,other),word),plain,
                after_fields(k,m,b,o,tail,refs,more))
        case Cons(Field(At(d,j),role),tail),FrameStrong(strong,apart,word,other,more):
            match refs:
                case Cons(child,kids):
                    return Strong(strong,apart,trans(put_away(m,b,o,Link(Null()),d,j,other),word),
                        after_fields(k,m,b,o,tail,kids,more))


def removed_refs(k:Layout,m:Memory,b:Nat,o:Nat,v:Nat,new:Nat,slots:List[Slot],xs:List[Nat],ys:List[Nat],
        edit:Rebound[k,m,b,o,v,new,slots,xs,ys])->List[Nat]:
    match slots,edit:
        case Cons(_,tail),RebindHere(_,_,_,_):
            match xs:
                case Cons(_,kids):return kids
        case Cons(_,tail),RebindWeak(_,rest):
            return removed_refs(k,m,b,o,v,new,tail,xs,ys,rest)
        case Cons(_,tail),RebindPlain(_,_,_,_,_,_,rest):
            return removed_refs(k,m,b,o,v,new,tail,xs,ys,rest)
        case Cons(_,tail),RebindStrong(_,_,_,_,rest):
            match xs,ys:
                case Cons(child,kids),Cons(_,next_kids):
                    return Cons(child,removed_refs(k,m,b,o,v,new,tail,kids,next_kids,rest))


def old_role(k:Layout,m:Memory,b:Nat,o:Nat,v:Nat,new:Nat,slots:List[Slot],xs:List[Nat],ys:List[Nat],
        edit:Rebound[k,m,b,o,v,new,slots,xs,ys])->Int:
    match slots,edit:
        case Cons(Field(_,role),_),RebindHere(_,_,_,_):return role
        case Cons(_,tail),RebindWeak(_,rest):return old_role(k,m,b,o,v,new,tail,xs,ys,rest)
        case Cons(_,tail),RebindPlain(_,_,_,_,_,_,rest):return old_role(k,m,b,o,v,new,tail,xs,ys,rest)
        case Cons(_,tail),RebindStrong(_,_,_,_,rest):
            match xs,ys:
                case Cons(_,kids),Cons(_,next_kids):return old_role(k,m,b,o,v,new,tail,kids,next_kids,rest)


def old_word(k:Layout,m:Memory,b:Nat,o:Nat,v:Nat,new:Nat,slots:List[Slot],xs:List[Nat],ys:List[Nat],
        edit:Rebound[k,m,b,o,v,new,slots,xs,ys])->Eq[m.heap(b)(o),Link(At(v,0))]:
    match slots,edit:
        case Cons(_,tail),RebindHere(_,_,word,_):return word
        case Cons(_,tail),RebindWeak(_,rest):return old_word(k,m,b,o,v,new,tail,xs,ys,rest)
        case Cons(_,tail),RebindPlain(_,_,_,_,_,_,rest):return old_word(k,m,b,o,v,new,tail,xs,ys,rest)
        case Cons(_,tail),RebindStrong(_,_,_,_,rest):
            match xs,ys:
                case Cons(_,kids),Cons(_,next_kids):return old_word(k,m,b,o,v,new,tail,kids,next_kids,rest)


def cleared_reads(k:Layout,m:Memory,b:Nat,o:Nat,v:Nat,new:Nat,slots:List[Slot],xs:List[Nat],ys:List[Nat],
        edit:Rebound[k,m,b,o,v,new,slots,xs,ys])->Reads[k,cleared(m,b,o),slots,removed_refs(k,m,b,o,v,new,slots,xs,ys,edit)]:
    match slots,edit:
        case Cons(Field(At(b,o),role),tail),RebindHere(strong,apart,word,rest):
            match xs,ys:
                case Cons(_,kids),Cons(_,next_kids):
                    return Plain(Null(),strong,apart,put_here(m,b,o,Link(Null())),Refl(),after_fields(k,m,b,o,tail,kids,rest))
        case Cons(Field(p,role),tail),RebindWeak(weak,rest):
            return Weak(weak,cleared_reads(k,m,b,o,v,new,tail,xs,ys,rest))
        case Cons(Field(At(d,j),role),tail),RebindPlain(value,strong,apart,word,plain,other,rest):
            return Plain(value,strong,apart,trans(put_away(m,b,o,Link(Null()),d,j,other),word),plain,
                cleared_reads(k,m,b,o,v,new,tail,xs,ys,rest))
        case Cons(Field(At(d,j),role),tail),RebindStrong(strong,apart,word,other,rest):
            match xs,ys:
                case Cons(child,kids),Cons(_,next_kids):
                    return Strong(strong,apart,trans(put_away(m,b,o,Link(Null()),d,j,other),word),
                        cleared_reads(k,m,b,o,v,new,tail,kids,next_kids,rest))


def exact_removed(k:Layout,m:Memory,b:Nat,o:Nat,v:Nat,new:Nat,slots:List[Slot],xs:List[Nat],ys:List[Nat],
        edit:Rebound[k,m,b,o,v,new,slots,xs,ys],source:Nat,batch:Fn[Nat,Bool],q:Nat,more:List[Edge])->Eq[
            inside(batch,join(from_object(source,xs),more),q),
            tally(batch(source) and v==q,inside(batch,join(from_object(source,removed_refs(k,m,b,o,v,new,slots,xs,ys,edit)),more),q))]:
    match slots,edit:
        case Cons(_,tail),RebindHere(_,_,_,_):
            match xs:
                case Cons(_,kids):return Refl()
        case Cons(_,tail),RebindWeak(_,rest):return exact_removed(k,m,b,o,v,new,tail,xs,ys,rest,source,batch,q,more)
        case Cons(_,tail),RebindPlain(_,_,_,_,_,_,rest):return exact_removed(k,m,b,o,v,new,tail,xs,ys,rest,source,batch,q,more)
        case Cons(_,tail),RebindStrong(_,_,_,_,rest):
            match xs,ys:
                case Cons(child,kids),Cons(_,next_kids):
                    before=inside(batch,join(from_object(source,kids),more),q)
                    after=inside(batch,join(from_object(source,removed_refs(k,m,b,o,v,new,tail,kids,next_kids,rest)),more),q)
                    return tally_swap(batch(source) and child==q,batch(source) and v==q,before,after,
                        exact_removed(k,m,b,o,v,new,tail,kids,next_kids,rest,source,batch,q,more))


def cleared_graph(h:Heap,k:Layout,m:Memory,b:Nat,o:Nat,v:Nat,new:Nat,slots:List[Slot],xs:List[Nat],ys:List[Nat],
        edit:Rebound[k,m,b,o,v,new,slots,xs,ys],source:Nat,more:List[Edge],
        prior:EdgeWords(h,join(from_object(source,xs),more)),batch:Fn[Nat,Bool],q:Nat)->Eq[
            inside(batch,join(from_object(source,removed_refs(k,m,b,o,v,new,slots,xs,ys,edit)),more),q),
            inside(batch,perform(h,Unlink(source,v)).edges,q)]:
    edge=prior_old_edge(h,k,m,b,o,source,v,new,slots,xs,ys,edit,more,prior)
    actual=exact_removed(k,m,b,o,v,new,slots,xs,ys,edit,source,batch,q,more)
    hit=batch(source) and v==q
    left=inside(batch,join(from_object(source,removed_refs(k,m,b,o,v,new,slots,xs,ys,edit)),more),q)
    right=inside(batch,perform(h,Unlink(source,v)).edges,q)
    return cancel_tally(hit,left,right,trans(sym(actual),trans(prior(batch)(q),remove_inside(h.edges,source,v,batch,q,edge))))


def actual_cleared_graph(h:Heap,k:Layout,m:Memory,b:Nat,o:Nat,v:Nat,new:Nat,slots:List[Slot],xs:List[Nat],ys:List[Nat],
        edit:Rebound[k,m,b,o,v,new,slots,xs,ys],source:Nat,more:List[Edge],
        prior:EdgeWords(h,join(from_object(source,xs),more)))->EdgeWords(perform(h,Unlink(source,v)),
            join(from_object(source,removed_refs(k,m,b,o,v,new,slots,xs,ys,edit)),more)):
    return lambda batch:lambda q:cleared_graph(h,k,m,b,o,v,new,slots,xs,ys,edit,source,more,prior,batch,q)
