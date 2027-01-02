"""A successful actual weak-candidate lookup, not an abstract hit oracle."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,trans,cong
from pcc.proof.memory import World,Memory,Ptr,At,Null,Link,Count,State,Flags,Bits,Done,Out,bind,cell,as_count,load_number,load_ptr,load_i32,flags_and,flags_zero,same_ptr,is_null
from pcc.proof.collector_refinement import Indexed,Layout,step,reads_ptr,reads_flags,one_if
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.gc_weak_candidate_query_source import weak_candidate_query


def weak_bit(f:Flags)->Bool:
    match f:
        case Bits(_,_,_,_,weak,_,_):return weak


def flag_test(m:Memory,f:Flags)->Eq[Done(m,nonneg(0) if flags_zero(flags_and(f,Bits(False,False,False,False,True,False,False))) else nonneg(1)),Done(m,one_if(weak_bit(f)))]:
    match f:
        case Bits(_,_,_,_,True,_,_):return Refl()
        case Bits(_,_,_,_,False,_,_):return Refl()


def owner_query(m:Memory,n:Nat,v:Nat,f:Flags,owner:Eq[m.heap(n)(0),Link(At(v,0))],state:Eq[m.heap(n)(16),State(f)])->Eq[
        bind(load_ptr(m,At(n,0),0),lambda image:lambda who:Done(image,nonneg(0)) if not same_ptr(who,At(v,0)) else
            bind(load_i32(image,At(n,0),16),lambda image:lambda flags:Done(image,nonneg(0) if flags_zero(flags_and(flags,Bits(False,False,False,False,True,False,False))) else nonneg(1)))),
        Done(m,one_if(weak_bit(f)))]:
    flag_run:Eq[
        bind(load_i32(m,At(n,0),16),lambda image:lambda flags:Done(image,nonneg(0) if flags_zero(flags_and(flags,Bits(False,False,False,False,True,False,False))) else nonneg(1))),
        Done(m,one_if(weak_bit(f)))]=step(reads_flags(m,At(n,0),16,f,state),flag_test(m,f))
    after_owner:Eq[Done(m,nonneg(0)) if not same_ptr(At(v,0),At(v,0)) else
        bind(load_i32(m,At(n,0),16),lambda image:lambda flags:Done(image,nonneg(0) if flags_zero(flags_and(flags,Bits(False,False,False,False,True,False,False))) else nonneg(1))),
        Done(m,one_if(weak_bit(f)))]=rewrite(nat_eq_refl(v),flag_run)
    return step(reads_ptr(m,At(n,0),0,At(v,0),owner),after_owner)


def query_node(w:World,m:Memory,v:Nat)->Out[Int]:
    return bind(Done(m,w.node_of(At(v,0))),lambda image:lambda node:
        Done(image,nonneg(0)) if is_null(node) else bind(load_ptr(image,node,0),lambda image:lambda owner:
            Done(image,nonneg(0)) if not same_ptr(owner,At(v,0)) else bind(load_i32(image,node,16),lambda image:lambda flags:
                Done(image,nonneg(0) if flags_zero(flags_and(flags,Bits(False,False,False,False,True,False,False))) else nonneg(1)))))


def actual_candidate_word(w:World,m:Memory,k:Layout,collecting:Ptr,active:Int,v:Nat,f:Flags,index:Indexed[w,k],tracked:Eq[k.tracked(v),True],
        collecting_word:Eq[cell(m,collecting,0),Count(active)],running:Eq[active==nonneg(0),False],owner:Eq[m.heap(k.node(v))(0),Link(At(v,0))],
        state:Eq[m.heap(k.node(v))(16),State(f)])->Eq[weak_candidate_query(w,m,collecting,At(v,0)),Done(m,one_if(weak_bit(f)))]:
    read:Eq[load_number(m,collecting,0),Done(m,active)]=cong(lambda c:as_count(m,c),collecting_word)
    found:Eq[query_node(w,m,v),Done(m,one_if(weak_bit(f)))]=rewrite(index.find(v)(tracked),owner_query(m,k.node(v),v,f,owner,state))
    taken:Eq[Done(m,nonneg(0)) if active==nonneg(0) else query_node(w,m,v),Done(m,one_if(weak_bit(f)))]=rewrite(running,found)
    return step(read,taken)


def actual_hit_selected(w:World,m:Memory,k:Layout,collecting:Ptr,active:Int,v:Nat,f:Flags,index:Indexed[w,k],tracked:Eq[k.tracked(v),True],
        collecting_word:Eq[cell(m,collecting,0),Count(active)],running:Eq[active==nonneg(0),False],owner:Eq[m.heap(k.node(v))(0),Link(At(v,0))],
        state:Eq[m.heap(k.node(v))(16),State(f)],marked:Eq[weak_bit(f),True])->Eq[weak_candidate_query(w,m,collecting,At(v,0)),Done(m,nonneg(1))]:
    return trans(actual_candidate_word(w,m,k,collecting,active,v,f,index,tracked,collecting_word,running,owner,state),rewrite(marked,Refl()))
