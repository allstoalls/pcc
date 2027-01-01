"""The source append loop constructs the exact release-array suffix.

Each skipped source row reads a non-dropped state. Each copied row
reads a dropped state and its original object pointer, and writes the
next available survivor word. A full run has the source count as its
end cursor. Later writes cannot change an earlier survivor word. The
record block stays disjoint from the survivor array and is freed once.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Fn,Pi,Data,linear,nonneg,suc,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Nothing,Just,And,Both,Tt,cong,trans,sym
from pcc.proof.memory import Memory,Ptr,Cell,At,Link,Count,Done,put,store,free,is_gone,same_ptr
from pcc.proof.collector_refinement import reads_count,reads_ptr,differ
from pcc.proof.arithmetic import zero_add
from pcc.proof.collector_free import Named,NamedEnd,NamedNext
from pcc.proof.collector_batch import length
from pcc.proof.collector_finish import size_of
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.managed_registry_heap import retired_memory
from pcc.proof.callback_append_release_source import append_loop,append_one,append_records
from pcc.proof.callback_hold_ownership import append


def copied(items:List[Maybe[Nat]])->List[Nat]:
    match items:
        case Nil():return Nil()
        case Cons(Nothing(),rest):return copied(rest)
        case Cons(Just(q),rest):return Cons(q,copied(rest))


def pushed(m:Memory,bag:Nat,index:Nat,obj:Nat)->Memory:
    return put(m,At(bag,index*8),0,Link(At(obj,0)))


class Run[m:Memory,b:Nat,count:Nat,i:Nat,bag:Nat,index:Nat,items:List[Maybe[Nat]],end:Memory,final:Nat](Data):pass


@dataclass(frozen=True)
class End[m:Memory,b:Nat,i:Nat,bag:Nat,index:Nat](Run[m,b,i,i,bag,index,Nil(),m,index]):pass


@dataclass(frozen=True)
class Skip[m:Memory,b:Nat,count:Nat,i:Nat,bag:Nat,index:Nat,rest:List[Maybe[Nat]],end:Memory,final:Nat](
        Run[m,b,count,i,bag,index,Cons(Nothing(),rest),end,final]):
    room:Eq[i<count,True]
    state:Nat
    state_word:Eq[m.heap(b)(i*16+8),Count(nonneg(state))]
    not_dropped:Eq[nonneg(state)==nonneg(2),False]
    tail:Run[m,b,count,suc(i),bag,index,rest,end,final]


@dataclass(frozen=True)
class Copy[m:Memory,b:Nat,count:Nat,i:Nat,bag:Nat,index:Nat,q:Nat,rest:List[Maybe[Nat]],end:Memory,final:Nat](
        Run[m,b,count,i,bag,index,Cons(Just(q),rest),end,final]):
    room:Eq[i<count,True]
    state_word:Eq[m.heap(b)(i*16+8),Count(nonneg(2))]
    owner:Eq[m.heap(b)(i*16),Link(At(q,0))]
    stored:Eq[store(m,At(bag,index*8),0,Link(At(q,0))),Done(pushed(m,bag,index,q),Tt())]
    tail:Run[pushed(m,bag,index,q),b,count,suc(i),bag,suc(index),rest,end,final]


def actual_loop(m:Memory,b:Nat,count:Nat,i:Nat,bag:Nat,index:Nat,items:List[Maybe[Nat]],end:Memory,final:Nat,
        run:Run[m,b,count,i,bag,index,items,end,final])->Eq[append_loop(length(items),m,b,count,i,bag,index),Done(end,final)]:
    match items,run:
        case Nil(),End():
            no:Eq[i<i,False]=linear()
            return rewrite(no,Refl())
        case Cons(Nothing(),rest),Skip(room,state,state_word,not_dropped,tail):
            one:Eq[append_one(m,b,i,bag,index),Done(m,index)]=rewrite(
                reads_count(m,At(b,i*16),8,nonneg(state),state_word),rewrite(not_dropped,Refl()))
            return rewrite(room,rewrite(one,actual_loop(m,b,count,suc(i),bag,index,rest,end,final,tail)))
        case Cons(Just(q),rest),Copy(room,state_word,owner,stored,tail):
            one:Eq[append_one(m,b,i,bag,index),Done(pushed(m,bag,index,q),suc(index))]=rewrite(
                reads_count(m,At(b,i*16),8,nonneg(2),state_word),
                rewrite(reads_ptr(m,At(b,i*16),0,At(q,0),owner),rewrite(stored,Refl())))
            return rewrite(room,rewrite(one,actual_loop(pushed(m,bag,index,q),b,count,suc(i),bag,suc(index),rest,end,final,tail)))


def before_word(m:Memory,b:Nat,count:Nat,i:Nat,bag:Nat,index:Nat,items:List[Maybe[Nat]],end:Memory,final:Nat,
        run:Run[m,b,count,i,bag,index,items,end,final],j:Nat,earlier:Eq[j<index,True])->Eq[end.heap(bag)(j*8),m.heap(bag)(j*8)]:
    match items,run:
        case Nil(),End():return Refl()
        case Cons(Nothing(),rest),Skip(_,_,_,_,tail):
            return before_word(m,b,count,suc(i),bag,index,rest,end,final,tail,j,earlier)
        case Cons(Just(q),rest),Copy(_,_,_,_,tail):
            apart:Eq[same_ptr(At(bag,j*8),At(bag,index*8)),False]=rewrite(
                differ(j*8,index*8,lambda same:linear(earlier,same)),Refl())
            return trans(before_word(pushed(m,bag,index,q),b,count,suc(i),bag,suc(index),rest,end,final,tail,j,linear(earlier)),
                put_away(m,bag,index*8,Link(At(q,0)),bag,j*8,apart))


def named_suffix(m:Memory,b:Nat,count:Nat,i:Nat,bag:Nat,index:Nat,items:List[Maybe[Nat]],end:Memory,final:Nat,
        run:Run[m,b,count,i,bag,index,items,end,final])->Named[end,bag,0,index,copied(items)]:
    match items,run:
        case Nil(),End():return NamedEnd()
        case Cons(Nothing(),rest),Skip(_,_,_,_,tail):return named_suffix(m,b,count,suc(i),bag,index,rest,end,final,tail)
        case Cons(Just(q),rest),Copy(_,_,_,_,tail):
            nxt=pushed(m,bag,index,q)
            word=trans(before_word(nxt,b,count,suc(i),bag,suc(index),rest,end,final,tail,index,linear()),
                put_here(m,bag,index*8,Link(At(q,0))))
            named_word=trans(cong(lambda o:end.heap(bag)(o),zero_add(index*8)),word)
            return NamedNext(named_word,named_suffix(nxt,b,count,suc(i),bag,suc(index),rest,end,final,tail))


def survivor_size(m:Memory,b:Nat,count:Nat,i:Nat,bag:Nat,index:Nat,items:List[Maybe[Nat]],end:Memory,final:Nat,
        run:Run[m,b,count,i,bag,index,items,end,final])->And[Eq[index+size_of(copied(items)),final],Eq[i+length(items),count]]:
    match items,run:
        case Nil(),End():return Both(linear(),linear())
        case Cons(Nothing(),rest),Skip(_,_,_,_,tail):
            got=survivor_size(m,b,count,suc(i),bag,index,rest,end,final,tail)
            return Both(got.left,linear(got.right))
        case Cons(Just(q),rest),Copy(_,_,_,_,tail):
            got=survivor_size(pushed(m,bag,index,q),b,count,suc(i),bag,suc(index),rest,end,final,tail)
            return Both(linear(got.left),linear(got.right))


def prior_named(m:Memory,b:Nat,count:Nat,i:Nat,bag:Nat,index:Nat,items:List[Maybe[Nat]],end:Memory,final:Nat,
        run:Run[m,b,count,i,bag,index,items,end,final],j:Nat,front:List[Nat],old:Named[m,bag,0,j,front],
        size:Eq[j+size_of(front),index])->Named[end,bag,0,j,front]:
    match front,old:
        case Nil(),NamedEnd():return NamedEnd()
        case Cons(q,rest),NamedNext(word,more):
            frame=trans(cong(lambda o:end.heap(bag)(o),zero_add(j*8)),
                trans(before_word(m,b,count,i,bag,index,items,end,final,run,j,linear(size)),
                    sym(cong(lambda o:m.heap(bag)(o),zero_add(j*8)))))
            return NamedNext(trans(frame,word),prior_named(m,b,count,i,bag,index,items,end,final,run,suc(j),rest,more,linear(size)))


def named_append(m:Memory,bag:Nat,j:Nat,index:Nat,front:List[Nat],tail:List[Nat],first:Named[m,bag,0,j,front],
        more:Named[m,bag,0,index,tail],size:Eq[j+size_of(front),index])->Named[m,bag,0,j,append(front,tail)]:
    match front,first:
        case Nil(),NamedEnd():
            same:Eq[j,index]=linear(size)
            match same:
                case Refl():return more
        case Cons(q,rest),NamedNext(word,following):
            return NamedNext(word,named_append(m,bag,suc(j),index,rest,tail,following,more,linear(size)))


def retire_named(m:Memory,b:Nat,bag:Nat,j:Nat,items:List[Nat],prior:Named[m,bag,0,j,items],apart:Eq[bag==b,False])->Named[
        retired_memory(m,b),bag,0,j,items]:
    match items,prior:
        case Nil(),NamedEnd():return NamedEnd()
        case Cons(q,rest),NamedNext(word,more):
            keep:Eq[retired_memory(m,b).heap(bag)(0+j*8),m.heap(bag)(0+j*8)]=rewrite(apart,Refl())
            return NamedNext(trans(keep,word),retire_named(m,b,bag,suc(j),rest,more,apart))


def complete_append(m:Memory,b:Nat,count:Nat,bag:Nat,index:Nat,items:List[Maybe[Nat]],end:Memory,final:Nat,
        run:Run[m,b,count,0,bag,index,items,end,final],front:List[Nat],prefix:Named[m,bag,0,0,front],
        size:Eq[size_of(front),index],apart:Eq[bag==b,False],record_live:Eq[is_gone(end.heap(b)(0)),False])->And[
            Eq[append_records(length(items),m,At(b,0),count,bag,index),Done(retired_memory(end,b),final)],
            Named[retired_memory(end,b),bag,0,0,append(front,copied(items))]]:
    first=prior_named(m,b,count,0,bag,index,items,end,final,run,0,front,prefix,linear(size))
    last=named_suffix(m,b,count,0,bag,index,items,end,final,run)
    named=named_append(end,bag,0,index,front,copied(items),first,last,linear(size))
    actual:Eq[append_records(length(items),m,At(b,0),count,bag,index),Done(retired_memory(end,b),final)]=rewrite(
        actual_loop(m,b,count,0,bag,index,items,end,final,run),rewrite(record_live,Refl()))
    return Both(actual,retire_named(end,b,bag,0,append(front,copied(items)),named,apart))
