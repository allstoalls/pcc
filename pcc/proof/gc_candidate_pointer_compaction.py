"""The compaction preserves the exact pointer words, not just node numbers.

The physical row witnesses the source read. A retained row copies its
Link(At(node,0)) to the current write offset, never writing ahead of
the read offset. The resulting memory has the physical Row needed by
the subsequent flag/hold and disposal proofs.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,suc,linear,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Inl,Inr,absurd,trans
from pcc.proof.memory import Memory,At,Link,Cell,put
from pcc.proof.collector_free import put_same,put_other
from pcc.proof.collector_refinement import Layout,look,differ,and_left_false
from pcc.proof.collector_select import Row,RowEnd,RowNode
from pcc.proof.gc_candidate_compaction import filtered


def compact_memory(k:Layout,m:Memory,array:Nat,base:Nat,read:Nat,write:Nat,us:List[Nat],keep:Fn[Nat,Bool])->Memory:
    match us:
        case Nil():return m
        case Cons(u,rest):
            return compact_memory(k,put(m,At(array,base+write*8),0,Link(At(k.node(u),0))),
                array,base,suc(read),suc(write),rest,keep) if keep(u) else compact_memory(
                    k,m,array,base,suc(read),write,rest,keep)


def offset_apart(base:Nat,a:Nat,b:Nat,less:Eq[a<b,True])->Eq[base+a*8==base+b*8,False]:
    return differ(base+a*8,base+b*8,lambda same:linear(less,same))


def row_after_earlier_write(k:Layout,m:Memory,array:Nat,base:Nat,i:Nat,us:List[Nat],j:Nat,new:Cell,
        row:Row[k,m,array,base,i,us],earlier:Eq[j<i,True])->Row[
            k,put(m,At(array,base+j*8),0,new),array,base,i,us]:
    match us,row:
        case Nil(),RowEnd():return RowEnd()
        case Cons(u,rest),RowNode(word,more):
            different=offset_apart(base,j,i,earlier)
            # put_other tests the queried offset against the written one.
            opposite:Eq[base+i*8==base+j*8,False]=differ(base+i*8,base+j*8,lambda same:linear(earlier,same))
            return RowNode(trans(put_other(m,array,base+j*8,new,array,base+i*8,
                and_left_false(base+i*8==base+j*8,array==array,opposite)),word),
                row_after_earlier_write(k,m,array,base,suc(i),rest,j,new,more,linear(earlier)))


def prefix_preserved(k:Layout,m:Memory,array:Nat,base:Nat,read:Nat,write:Nat,us:List[Nat],keep:Fn[Nat,Bool],
        q:Nat,low:Eq[q<write,True])->Eq[
            compact_memory(k,m,array,base,read,write,us,keep).heap(array)(base+q*8),m.heap(array)(base+q*8)]:
    match us:
        case Nil():return Refl()
        case Cons(u,rest):
            match look(keep(u)):
                case Inr(no):
                    return rewrite(no,prefix_preserved(k,m,array,base,suc(read),write,rest,keep,q,low))
                case Inl(yes):
                    child=Link(At(k.node(u),0))
                    mid=put(m,At(array,base+write*8),0,child)
                    return rewrite(yes,trans(prefix_preserved(k,mid,array,base,suc(read),suc(write),rest,keep,q,linear(low)),
                        put_other(m,array,base+write*8,child,array,base+q*8,
                            and_left_false(base+q*8==base+write*8,array==array,offset_apart(base,q,write,low)))))


def physical_compaction(k:Layout,m:Memory,array:Nat,base:Nat,read:Nat,write:Nat,us:List[Nat],keep:Fn[Nat,Bool],
        row:Row[k,m,array,base,read,us],behind:Eq[write<=read,True])->Row[
            k,compact_memory(k,m,array,base,read,write,us,keep),array,base,write,filtered(us,keep)]:
    match us,row:
        case Nil(),RowEnd():return RowEnd()
        case Cons(u,rest),RowNode(word,more):
            match look(keep(u)):
                case Inr(no):
                    return rewrite(no,physical_compaction(k,m,array,base,suc(read),write,rest,keep,more,linear(behind)))
                case Inl(yes):
                    child=Link(At(k.node(u),0))
                    mid=put(m,At(array,base+write*8),0,child)
                    unread=row_after_earlier_write(k,m,array,base,suc(read),rest,write,child,more,linear(behind))
                    tail=physical_compaction(k,mid,array,base,suc(read),suc(write),rest,keep,unread,linear(behind))
                    head=trans(prefix_preserved(k,mid,array,base,suc(read),suc(write),rest,keep,write,linear()),
                        put_same(m,array,base+write*8,child))
                    return rewrite(yes,RowNode(head,tail))
