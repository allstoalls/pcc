"""Actual successful private callback-record allocation and full copy.

The source-selected candidate array is carried into the newly carved
raw block unchanged. Its nonnull node identities cannot alias that
fresh block. Count bounds yield every raw record word. The real source
entry therefore returns the fresh pointer with all selected identities
copied; count zero returns null and the failed/overflow path does not
claim successful capture.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Fn,Data,suc,nonneg,linear,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,Both,List,Nil,Cons,Maybe,Just,Nothing,Inl,Inr,trans,sym
from pcc.proof.arithmetic import nat_eq_refl,nat_eq_true
from pcc.proof.memory import Memory,World,At,Null,Raw,Link,Gone,Ptr,Done,Fault,malloc
from pcc.proof.collector_refinement import look,differ
from pcc.proof.collector_ground import Ground,Site
from pcc.proof.collector_hold import Spread,SpreadEnd,SpreadBlank,SpreadGone,SpreadObject
from pcc.proof.collector_batch import length
from pcc.proof.managed_registry_heap import born_memory
from pcc.proof.gc_callback_record_capture import object_ptr,actual_capture,captured_words,Words
from pcc.proof.gc_callback_capture_from_rows import Room,from_selected_rows
from pcc.proof.callback_record_allocation_source import capture_records


def capture_site(s:Ground,n:Nat)->Ground:
    return Site(s.w,s.k,s.thing,s.spot,born_memory(s.base,n*16))


def old_word(m:Memory,size:Nat,b:Nat,o:Nat,apart:Eq[b==m.next,False])->Eq[
        born_memory(m,size).heap(b)(o),m.heap(b)(o)]:
    return rewrite(apart,Refl())


def fresh_raw(m:Memory,size:Nat,o:Nat,within:Eq[o+8<=size,True])->Eq[
        born_memory(m,size).heap(m.next)(o),Raw()]:
    return rewrite(nat_eq_refl(m.next),rewrite(within,Refl()))


def node_not_fresh(m:Memory,n:Nat,p:Ptr,fresh:Eq[m.heap(m.next)(0),Gone()],
        owner:Eq[m.heap(n)(0),Link(p)])->Eq[n==m.next,False]:
    match look(n==m.next):
        case Inr(other):return other
        case Inl(same):
            match nat_eq_true(n,m.next,same):
                case Refl():
                    contradiction:Eq[Gone(),Link(p)]=trans(sym(fresh),owner)
                    return impossible(contradiction)


def allocated_spread(s:Ground,n:Nat,array:Nat,start:Nat,i:Nat,items:List[Maybe[Nat]],
        rows:Spread[s,array,start,i,items],array_apart:Eq[array==s.base.next,False],
        fresh:Eq[s.base.heap(s.base.next)(0),Gone()])->Spread[capture_site(s,n),array,start,i,items]:
    match items,rows:
        case Nil(),SpreadEnd():return SpreadEnd()
        case Cons(Nothing(),rest),SpreadBlank(word,more):
            return SpreadBlank(trans(old_word(s.base,n*16,array,start+i*8,array_apart),word),
                allocated_spread(s,n,array,start,suc(i),rest,more,array_apart,fresh))
        case Cons(Nothing(),rest),SpreadGone(node,word,owner,free,more):
            return SpreadGone(node,trans(old_word(s.base,n*16,array,start+i*8,array_apart),word),
                trans(old_word(s.base,n*16,node,0,node_not_fresh(s.base,node,Null(),fresh,owner)),owner),
                free,allocated_spread(s,n,array,start,suc(i),rest,more,array_apart,fresh))
        case Cons(Just(u),rest),SpreadObject(known,word,owner,more):
            node=s.k.node(u)
            return SpreadObject(known,trans(old_word(s.base,n*16,array,start+i*8,array_apart),word),
                trans(old_word(s.base,n*16,node,0,node_not_fresh(s.base,node,At(u,0),fresh,owner)),owner),
                allocated_spread(s,n,array,start,suc(i),rest,more,array_apart,fresh))


def allocation_room(m:Memory,count:Nat)->Room(born_memory(m,count*16),m.next,0,count):
    return lambda j:lambda above:lambda below:Both(
        fresh_raw(m,count*16,j*16,linear(below)),
        fresh_raw(m,count*16,j*16+8,linear(below)))


def successful_allocation(w:World,m:Memory,count:Nat,success:Eq[w.room(m.next),True])->Eq[
        malloc(w,m,nonneg(count*16)),Done(born_memory(m,count*16),At(m.next,0))]:
    return rewrite(success,Refl())


class Result[s:Ground,array:Nat,start:Nat,items:List[Maybe[Nat]]](Data):pass


@dataclass(frozen=True)
class Captured[s:Ground,array:Nat,start:Nat,items:List[Maybe[Nat]]](Result[s,array,start,items]):
    end:Memory
    actual:Eq[capture_records(s.w,s.base,At(array,start),length(items),length(items)),Done(end,At(s.base.next,0))]
    words:Words[end,s.base.next,0,items]


def capture_selected(s:Ground,array:Nat,start:Nat,items:List[Maybe[Nat]],rows:Spread[s,array,start,0,items],
        array_apart:Eq[array==s.base.next,False],fresh:Eq[s.base.heap(s.base.next)(0),Gone()],
        success:Eq[s.w.room(s.base.next),True],positive:Eq[0<length(items),True],
        bounded:Eq[length(items)<=576460752303423487,True])->Result[s,array,start,items]:
    n=length(items)
    ground=capture_site(s,n)
    newrows=allocated_spread(s,n,array,start,0,items,rows,array_apart,fresh)
    raw= fresh_raw(s.base,n*16,0,linear(positive))
    built=from_selected_rows(ground,array,start,s.base.next,items,newrows,raw,array_apart,allocation_room(s.base,n))
    ran=actual_capture(ground.base,At(array,start),s.base.next,0,n,items,built.end,built.run)
    nozero:Eq[n==0,False]=differ(n,0,lambda same:linear(positive,same))
    within:Eq[576460752303423487<n,False]=linear(bounded)
    actual:Eq[capture_records(s.w,s.base,At(array,start),n,n),Done(built.end,At(s.base.next,0))]=rewrite(nozero,rewrite(within,rewrite(successful_allocation(s.w,s.base,n,success),rewrite(ran,Refl()))))
    return Captured(built.end,actual,captured_words(ground.base,At(array,start),s.base.next,0,n,items,built.end,built.run))
