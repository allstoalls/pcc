"""A source field publication changes one physical strong-reference word.

The layout-specific walk identifies the changed slot and supplies concrete
word evidence for the scanned addresses. Every other strong/plain address
is disjoint from that word. Weak metadata contributes no owning edge.
The result constructs exact before/after Reads, including repeated children.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Int,Data,nonneg
from pcc.proof.prelude import Eq,List,Nil,Cons,And,Both,trans
from pcc.proof.memory import Memory,Ptr,At,Link,Slot,Field,same_ptr,is_null,is_tagged
from pcc.proof.collector_refinement import Layout,Reads,NoSlots,Weak,Plain,Strong
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.field_rebind_words_source import published_word


class FramedSlots[k:Layout,m:Memory,d:Nat,o:Nat,slots:List[Slot],refs:List[Nat]](Data):
    pass


@dataclass(frozen=True)
class FrameEnd[k:Layout,m:Memory,d:Nat,o:Nat](FramedSlots[k,m,d,o,Nil(),Nil()]):
    pass


@dataclass(frozen=True)
class FrameWeak[k:Layout,m:Memory,d:Nat,o:Nat,p:Ptr,role:Int,tail:List[Slot],kids:List[Nat]](
        FramedSlots[k,m,d,o,Cons(Field(p,role),tail),kids]):
    weak:Eq[role==nonneg(3),True]
    more:FramedSlots[k,m,d,o,tail,kids]


@dataclass(frozen=True)
class FramePlain[k:Layout,m:Memory,d:Nat,o:Nat,b:Nat,q:Nat,role:Int,tail:List[Slot],kids:List[Nat]](
        FramedSlots[k,m,d,o,Cons(Field(At(b,q),role),tail),kids]):
    value:Ptr
    strong:Eq[role==nonneg(3),False]
    apart:Eq[k.is_node(b),False]
    word:Eq[m.heap(b)(q),Link(value)]
    plain:Eq[is_null(value) or is_tagged(value),True]
    other:Eq[same_ptr(At(b,q),At(d,o)),False]
    more:FramedSlots[k,m,d,o,tail,kids]


@dataclass(frozen=True)
class FrameStrong[k:Layout,m:Memory,d:Nat,o:Nat,b:Nat,q:Nat,role:Int,child:Nat,tail:List[Slot],kids:List[Nat]](
        FramedSlots[k,m,d,o,Cons(Field(At(b,q),role),tail),Cons(child,kids)]):
    strong:Eq[role==nonneg(3),False]
    apart:Eq[k.is_node(b),False]
    word:Eq[m.heap(b)(q),Link(At(child,0))]
    other:Eq[same_ptr(At(b,q),At(d,o)),False]
    more:FramedSlots[k,m,d,o,tail,kids]


def frame_reads(k:Layout,m:Memory,d:Nat,o:Nat,new:Nat,slots:List[Slot],refs:List[Nat],
        frame:FramedSlots[k,m,d,o,slots,refs])->And[Reads[k,m,slots,refs],Reads[k,published_word(m,d,o,new),slots,refs]]:
    match slots,frame:
        case Nil(),FrameEnd():return Both(NoSlots(),NoSlots())
        case Cons(Field(p,role),tail),FrameWeak(weak,more):
            match frame_reads(k,m,d,o,new,tail,refs,more):
                case Both(before,after):return Both(Weak(weak,before),Weak(weak,after))
        case Cons(Field(At(b,q),role),tail),FramePlain(value,strong,apart,word,plain,other,more):
            match frame_reads(k,m,d,o,new,tail,refs,more):
                case Both(before,after):
                    return Both(Plain(value,strong,apart,word,plain,before),
                        Plain(value,strong,apart,trans(put_away(m,d,o,Link(At(new,0)),b,q,other),word),plain,after))
        case Cons(Field(At(b,q),role),tail),FrameStrong(strong,apart,word,other,more):
            match refs:
                case Cons(child,kids):
                    match frame_reads(k,m,d,o,new,tail,kids,more):
                        case Both(before,after):
                            return Both(Strong(strong,apart,word,before),
                                Strong(strong,apart,trans(put_away(m,d,o,Link(At(new,0)),b,q,other),word),after))


class Rebound[k:Layout,m:Memory,d:Nat,o:Nat,old:Nat,new:Nat,slots:List[Slot],before:List[Nat],after:List[Nat]](Data):
    pass


@dataclass(frozen=True)
class RebindHere[k:Layout,m:Memory,d:Nat,o:Nat,old:Nat,new:Nat,role:Int,tail:List[Slot],kids:List[Nat]](
        Rebound[k,m,d,o,old,new,Cons(Field(At(d,o),role),tail),Cons(old,kids),Cons(new,kids)]):
    strong:Eq[role==nonneg(3),False]
    apart:Eq[k.is_node(d),False]
    word:Eq[m.heap(d)(o),Link(At(old,0))]
    rest:FramedSlots[k,m,d,o,tail,kids]


@dataclass(frozen=True)
class RebindWeak[k:Layout,m:Memory,d:Nat,o:Nat,old:Nat,new:Nat,p:Ptr,role:Int,tail:List[Slot],xs:List[Nat],ys:List[Nat]](
        Rebound[k,m,d,o,old,new,Cons(Field(p,role),tail),xs,ys]):
    weak:Eq[role==nonneg(3),True]
    rest:Rebound[k,m,d,o,old,new,tail,xs,ys]


@dataclass(frozen=True)
class RebindPlain[k:Layout,m:Memory,d:Nat,o:Nat,old:Nat,new:Nat,b:Nat,q:Nat,role:Int,tail:List[Slot],xs:List[Nat],ys:List[Nat]](
        Rebound[k,m,d,o,old,new,Cons(Field(At(b,q),role),tail),xs,ys]):
    value:Ptr
    strong:Eq[role==nonneg(3),False]
    apart:Eq[k.is_node(b),False]
    word:Eq[m.heap(b)(q),Link(value)]
    plain:Eq[is_null(value) or is_tagged(value),True]
    other:Eq[same_ptr(At(b,q),At(d,o)),False]
    rest:Rebound[k,m,d,o,old,new,tail,xs,ys]


@dataclass(frozen=True)
class RebindStrong[k:Layout,m:Memory,d:Nat,o:Nat,old:Nat,new:Nat,b:Nat,q:Nat,role:Int,child:Nat,tail:List[Slot],xs:List[Nat],ys:List[Nat]](
        Rebound[k,m,d,o,old,new,Cons(Field(At(b,q),role),tail),Cons(child,xs),Cons(child,ys)]):
    strong:Eq[role==nonneg(3),False]
    apart:Eq[k.is_node(b),False]
    word:Eq[m.heap(b)(q),Link(At(child,0))]
    other:Eq[same_ptr(At(b,q),At(d,o)),False]
    rest:Rebound[k,m,d,o,old,new,tail,xs,ys]


def rebound_reads(k:Layout,m:Memory,d:Nat,o:Nat,old:Nat,new:Nat,slots:List[Slot],xs:List[Nat],ys:List[Nat],
        edit:Rebound[k,m,d,o,old,new,slots,xs,ys])->And[Reads[k,m,slots,xs],Reads[k,published_word(m,d,o,new),slots,ys]]:
    match slots,edit:
        case Cons(Field(At(d,o),role),tail),RebindHere(strong,apart,word,rest):
            match xs,ys:
                case Cons(old_head,kids),Cons(new_head,same_kids):
                    match frame_reads(k,m,d,o,new,tail,kids,rest):
                        case Both(before,after):
                            return Both(Strong(strong,apart,word,before),
                                Strong(strong,apart,put_here(m,d,o,Link(At(new,0))),after))
        case Cons(Field(p,role),tail),RebindWeak(weak,rest):
            match rebound_reads(k,m,d,o,old,new,tail,xs,ys,rest):
                case Both(before,after):return Both(Weak(weak,before),Weak(weak,after))
        case Cons(Field(At(b,q),role),tail),RebindPlain(value,strong,apart,word,plain,other,rest):
            match rebound_reads(k,m,d,o,old,new,tail,xs,ys,rest):
                case Both(before,after):
                    return Both(Plain(value,strong,apart,word,plain,before),
                        Plain(value,strong,apart,trans(put_away(m,d,o,Link(At(new,0)),b,q,other),word),plain,after))
        case Cons(Field(At(b,q),role),tail),RebindStrong(strong,apart,word,other,rest):
            match xs,ys:
                case Cons(child,kids),Cons(same_child,next_kids):
                    match rebound_reads(k,m,d,o,old,new,tail,kids,next_kids,rest):
                        case Both(before,after):
                            return Both(Strong(strong,apart,word,before),
                                Strong(strong,apart,trans(put_away(m,d,o,Link(At(new,0)),b,q,other),word),after))


from pcc.proof.runtime import Bool,Fn
from pcc.proof.prelude import Refl,cong,sym
from pcc.proof.collection import Edge,inside,tally
from pcc.proof.collector_verdict import from_object,join
from pcc.proof.heap_safety import tally_swap


def count_rebound(k:Layout,m:Memory,d:Nat,o:Nat,old:Nat,new:Nat,slots:List[Slot],xs:List[Nat],ys:List[Nat],
        edit:Rebound[k,m,d,o,old,new,slots,xs,ys],source:Nat,batch:Fn[Nat,Bool],q:Nat,more:List[Edge])->Eq[
        tally(batch(source) and old==q,inside(batch,join(from_object(source,ys),more),q)),
        tally(batch(source) and new==q,inside(batch,join(from_object(source,xs),more),q))]:
    match slots,edit:
        case Cons(Field(At(d,o),role),tail),RebindHere(_,_,_,rest):
            match xs,ys:
                case Cons(old_head,kids),Cons(new_head,same_kids):
                    base=inside(batch,join(from_object(source,kids),more),q)
                    hit_old=batch(source) and old==q
                    hit_new=batch(source) and new==q
                    return tally_swap(hit_old,hit_new,tally(hit_new,base),base,Refl())
        case Cons(Field(p,role),tail),RebindWeak(_,rest):
            return count_rebound(k,m,d,o,old,new,tail,xs,ys,rest,source,batch,q,more)
        case Cons(Field(At(b,n),role),tail),RebindPlain(_,_,_,_,_,_,rest):
            return count_rebound(k,m,d,o,old,new,tail,xs,ys,rest,source,batch,q,more)
        case Cons(Field(At(b,n),role),tail),RebindStrong(_,_,_,_,rest):
            match xs,ys:
                case Cons(child,kids),Cons(same_child,next_kids):
                    hit_old=batch(source) and old==q
                    hit_new=batch(source) and new==q
                    hit_child=batch(source) and child==q
                    after=inside(batch,join(from_object(source,next_kids),more),q)
                    before=inside(batch,join(from_object(source,kids),more),q)
                    middle=count_rebound(k,m,d,o,old,new,tail,kids,next_kids,rest,source,batch,q,more)
                    return trans(tally_swap(hit_old,hit_child,tally(hit_child,after),after,Refl()),
                        trans(cong(lambda n:tally(hit_child,n),middle),
                            sym(tally_swap(hit_new,hit_child,tally(hit_child,before),before,Refl()))))
