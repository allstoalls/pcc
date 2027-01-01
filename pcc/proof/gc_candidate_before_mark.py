"""The actual _collect allocates its candidate array before whole marking.

The fresh raw array must remain unchanged through recomputation. Its
identity is outside the materialized node set, not necessarily above
the after-allocation layout's bound.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,Pi,Type,nonneg,suc,linear,rewrite
from pcc.proof.prelude import Eq,Refl,List,Maybe,And,Both,Cons,Nil,Just,Inl,Inr,cong,sym,trans,absurd
from pcc.proof.memory import Memory,Mem,World,Ptr,At,Cell,Raw,Gone,Flags,State,Out,Done,carved,malloc,is_gone
from pcc.proof.collector_refinement import Layout,Indexed,look,otherwise,branch,true_is_false,differ,scratch_word,and_left_false
from pcc.proof.collector_walk import Line,LineEnd,LineNode
from pcc.proof.collector_select import Walk,WalkEnd,WalkNode,Opened,Open,Room,Fresh,Picked,picked,picks_line
from pcc.proof.collector_disposal_source import collect_select_loop2
from pcc.proof.collector_batch import length
from pcc.proof.materialized_census import View,Valid,Registry,Materialized,Complete,Duplicate,Added,insert_new,is_node
from pcc.proof.memory import flags_zero
from pcc.proof.arithmetic import nat_eq_refl,zero_add


def allocated(early:Memory,cap:Nat)->Memory:
    return Mem(carved(early.heap,early.next,cap*8),early.globals,suc(early.next))


def allocation_succeeds(w:World,early:Memory,cap:Nat,space:Eq[w.room(early.next),True])->Eq[
        malloc(w,early,nonneg(cap*8)),Done(allocated(early,cap),At(early.next,0))]:
    return branch(space,Refl())


def wider_valid(v:View,limit:Nat,valid:Valid[v,limit])->Valid[v,suc(limit)]:
    match valid:
        case Registry(zero,node_zero,inverse,forward,plain,bound,exact):
            return Registry(zero,node_zero,inverse,forward,plain,lambda n:lambda live:linear(bound(n)(live)),exact)


def wider_materialization(v:View,rows:list[Nat],limit:Nat,result:View,
        run:Materialized[v,rows,limit,result])->Materialized[v,rows,suc(limit),result]:
    match rows,run:
        case [],Complete():return Complete()
        case [obj,*rest],Duplicate(found,more):
            return Duplicate(found,wider_materialization(v,rest,limit,result,more))
        case [obj,*rest],Added(node,absent,obj_live,node_live,vacant,inside,no_obj,no_node,apart,more):
            return Added(node,absent,obj_live,node_live,vacant,linear(inside),no_obj,no_node,apart,
                wider_materialization(insert_new(v,obj,node),rest,limit,result,more))


def next_is_not_materialized_node(v:View,limit:Nat,valid:Valid[v,limit])->Eq[is_node(v,limit),False]:
    match look(is_node(v,limit)):
        case Inl(yes):return absurd(true_is_false(limit<limit,valid.bound(limit)(yes),linear()))
        case Inr(no):return no


def walk_from_line(w:World,k:Layout,m:Memory,refs:Fn[Nat,List[Nat]],total:Fn[Nat,Nat],p:Ptr,
        items:List[Maybe[Nat]],line:Line[w,k,m,refs,total,p,items])->Walk[k,m,total,p,items]:
    match items,line:
        case Nil(),LineEnd():return WalkEnd()
        case Cons(Just(u),rest),LineNode(known,owner,plain,counted,slots,next,link,more):
            return WalkNode(known,owner,plain,counted,next,link,walk_from_line(w,k,m,refs,total,next,rest,more))


def ClearBeyond(m:Memory)->Type:
    return Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[m.next<=b,True],Eq[m.heap(b)(o),Gone()]]]]


def old_below(early:Memory,b:Nat,o:Nat,c:Cell,clear:ClearBeyond(early),
        some:Eq[is_gone(c),False],word:Eq[early.heap(b)(o),c])->Eq[b<early.next,True]:
    match look(b<early.next):
        case Inl(yes):return yes
        case Inr(no):
            beyond:Eq[early.next<=b,True]=linear(no)
            gone=trans(sym(word),clear(b)(o)(beyond))
            return absurd(true_is_false(is_gone(c),cong(lambda x:is_gone(x),gone),some))


def allocation_keeps_old(early:Memory,cap:Nat,b:Nat,o:Nat,below:Eq[b<early.next,True])->Eq[
        allocated(early,cap).heap(b)(o),early.heap(b)(o)]:
    apart=differ(b,early.next,lambda same:linear(below,same))
    return otherwise(apart,Refl())


def raw_word(early:Memory,cap:Nat,j:Nat,inside:Eq[j<cap,True])->Eq[allocated(early,cap).heap(early.next)(j*8),Raw()]:
    bounds:Eq[j*8+8<=cap*8,True]=linear(inside)
    return rewrite(nat_eq_refl(early.next),branch(bounds,Refl()))


def MarkFrame(k:Layout,before:Memory,after:Memory)->Type:
    return Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[
        Eq[b<before.next,True],Eq[k.is_node(b) and scratch_word(o),False],Eq[after.heap(b)(o),before.heap(b)(o)]]]]


def opened_after_mark(k:Layout,early:Memory,cap:Nat,after:Memory,g:Fn[Nat,Flags],
        clear:ClearBeyond(early),kept:MarkFrame(k,allocated(early,cap),after),
        states:Pi[Nat,lambda v:Fn[Eq[k.tracked(v),True],Eq[after.heap(k.node(v))(16),State(g(v))]]],
        names:Pi[Nat,lambda x:Eq[after.globals(x),k.words(x)]] )->Opened[k,early,g,after]:
    return Open(lambda b:lambda o:lambda c:lambda apart:lambda some:lambda word:
        trans(kept(b)(o)(linear(old_below(early,b,o,c,clear,some,word)))(apart),
              trans(allocation_keeps_old(early,cap,b,o,old_below(early,b,o,c,clear,some,word)),word)),
        states,names)


def room_after_mark(k:Layout,early:Memory,cap:Nat,after:Memory,nonnode:Eq[k.is_node(early.next),False],
        kept:MarkFrame(k,allocated(early,cap),after))->Room(after,early.next,0,0,cap):
    return lambda j:lambda lo:lambda inside:trans(
        cong(lambda o:after.heap(early.next)(o),zero_add(j*8)),
        trans(kept(early.next)(j*8)(linear())(and_left_false(k.is_node(early.next),scratch_word(j*8),nonnode)),
              raw_word(early,cap,j,inside)))


def selected_after_actual_mark(w:World,k:Layout,early:Memory,cap:Nat,after:Memory,g:Fn[Nat,Flags],
        refs:Fn[Nat,List[Nat]],total:Fn[Nat,Nat],p:Ptr,items:List[Maybe[Nat]],spare:Nat,
        index:Indexed[w,k],line:Line[w,k,early,refs,total,p,items],clear:ClearBeyond(early),
        nonnode:Eq[k.is_node(early.next),False],kept:MarkFrame(k,allocated(early,cap),after),
        states:Pi[Nat,lambda v:Fn[Eq[k.tracked(v),True],Eq[after.heap(k.node(v))(16),State(g(v))]]],
        names:Pi[Nat,lambda x:Eq[after.globals(x),k.words(x)]],
        fits:Eq[length(items)<=cap,True])->Picked[k,after,early.next,0,0,picked(lambda f:flags_zero(f),g,total,items),
            collect_select_loop2(spare+suc(length(items)),w,after,At(early.next,0),nonneg(0),p)]:
    return picks_line(w,k,early,g,total,after,early.next,0,0,cap,p,items,spare,index,
        walk_from_line(w,k,early,refs,total,p,items,line),lambda o:clear(early.next)(o)(linear()),nonnode,
        opened_after_mark(k,early,cap,after,g,clear,kept,states,names),
        room_after_mark(k,early,cap,after,nonnode,kept),trans(cong(lambda n:n<=cap,zero_add(length(items))),fits))


from pcc.proof.materialized_census import as_batch,empty,full_count_is_nodes,step_codes
from pcc.proof.materialized_census_source import added_count
from pcc.proof.collector_root_model import many


def batch_length(items:List[Nat])->Eq[length(as_batch(items)),many(items)]:
    match items:
        case Nil():return Refl()
        case Cons(q,rest):return cong(lambda n:suc(n),batch_length(rest))


def fresh_materialized_capacity(rows:list[Nat],limit:Nat,result:View,
        run:Materialized[empty(),rows,limit,result])->Eq[
        length(as_batch(result.items)),added_count(step_codes(empty(),rows,limit,result,run),0)]:
    return trans(batch_length(result.items),sym(full_count_is_nodes(empty(),rows,limit,result,run)))
