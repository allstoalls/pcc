"""Compositional physical link witnesses for the admitted list operations."""
from __future__ import annotations
from pcc.proof.weak_reciprocal_links_source import bypass,insert,direct_relocate,restore_forward
from pcc.proof.allocator_rehash_source import word
from pcc.proof.allocator_rehash import word_here,word_other
from pcc.proof.collector_rings import Chain,Arrive,Through,leave_from,go_on,joined,Agree
from pcc.proof.collection import Member
from pcc.proof.prelude import Eq,Refl,And,Both,List,Cons,Nil,trans,sym,cong,Inl,Inr
from pcc.proof.runtime import Nat,Fn,Pi,rewrite
from pcc.proof.loops import known

def bypass_at_pred(old:Fn[Nat,Nat],pred:Nat,node:Nat,apart:Eq[pred==node,False])->Eq[
        bypass(old,pred,node,pred),old(node)]:
    return trans(word_other(lambda q:word(old,pred,old(node),q),node,0,pred,apart),
        word_here(old,pred,old(node)))

def bypass_other(old:Fn[Nat,Nat],pred:Nat,node:Nat,q:Nat,away_pred:Eq[q==pred,False],
        away_node:Eq[q==node,False])->Eq[bypass(old,pred,node,q),old(q)]:
    return trans(word_other(lambda i:word(old,pred,old(node),i),node,0,q,away_node),
        word_other(old,pred,old(node),q,away_pred))

def bypass_both(old:Fn[Nat,Nat],pred:Nat,node:Nat,q:Nat,
        away:And[Eq[q==pred,False],Eq[q==node,False]])->Eq[bypass(old,pred,node,q),old(q)]:
    match away:
        case Both(p,n): return bypass_other(old,pred,node,q,p,n)

def bypass_suffix(old:Fn[Nat,Nat],pred:Nat,node:Nat,items:List[Nat],z:Nat,
        apart:Eq[pred==node,False],
        distinct:Pi[Nat,lambda q:Fn[Member[q,items],And[Eq[q==pred,False],Eq[q==node,False]]]],
        after:Chain[old,node,items,z])->Chain[lambda q:bypass(old,pred,node,q),pred,items,z]:
    new:Fn[Nat,Nat]=lambda q:bypass(old,pred,node,q)
    return leave_from(old,new,node,pred,items,z,bypass_at_pred(old,pred,node,apart),
        lambda q:lambda member:bypass_both(old,pred,node,q,distinct(q)(member)),after)

def insert_at_node(old:Fn[Nat,Nat],pred:Nat,node:Nat,apart:Eq[node==pred,False])->Eq[
        insert(old,pred,node,node),old(pred)]:
    return trans(word_other(lambda q:word(old,node,old(pred),q),pred,node,node,apart),
        word_here(old,node,old(pred)))

def insert_other(old:Fn[Nat,Nat],pred:Nat,node:Nat,q:Nat,
        away:And[Eq[q==pred,False],Eq[q==node,False]])->Eq[insert(old,pred,node,q),old(q)]:
    match away:
        case Both(p,n): return trans(word_other(lambda i:word(old,node,old(pred),i),pred,node,q,p),
            word_other(old,node,old(pred),q,n))

def insert_suffix(old:Fn[Nat,Nat],pred:Nat,node:Nat,items:List[Nat],z:Nat,
        apart:Eq[node==pred,False],
        distinct:Pi[Nat,lambda q:Fn[Member[q,items],And[Eq[q==pred,False],Eq[q==node,False]]]],
        after:Chain[old,pred,items,z])->Chain[lambda q:insert(old,pred,node,q),pred,Cons(node,items),z]:
    new:Fn[Nat,Nat]=lambda q:insert(old,pred,node,q)
    return Through(word_here(lambda q:word(old,node,old(pred),q),pred,node),
        leave_from(old,new,pred,node,items,z,insert_at_node(old,pred,node,apart),
            lambda q:lambda member:insert_other(old,pred,node,q,distinct(q)(member)),after))

def bypass_detached(old:Fn[Nat,Nat],pred:Nat,node:Nat)->Eq[bypass(old,pred,node,node),0]:
    return word_here(lambda q:word(old,pred,old(node),q),node,0)

def prefix_cut(old:Fn[Nat,Nat],new:Fn[Nat,Nat],first:Nat,items:List[Nat],pred:Nat,
        head:Eq[new(first),old(first)],agree:Agree(old,new,items),
        before:Chain[old,first,items,pred])->Chain[new,first,items,pred]:
    return leave_from(old,new,first,first,items,pred,head,agree,before)

def unlink_interior(old:Fn[Nat,Nat],first:Nat,left:List[Nat],pred:Nat,node:Nat,right:List[Nat],z:Nat,
        apart:Eq[pred==node,False],first_clear:And[Eq[first==pred,False],Eq[first==node,False]],
        left_clear:Pi[Nat,lambda q:Fn[Member[q,left],And[Eq[q==pred,False],Eq[q==node,False]]]],
        right_clear:Pi[Nat,lambda q:Fn[Member[q,right],And[Eq[q==pred,False],Eq[q==node,False]]]],
        before:Chain[old,first,left,pred],after:Chain[old,node,right,z])->Chain[
        lambda q:bypass(old,pred,node,q),first,joined(left,pred,right),z]:
    new:Fn[Nat,Nat]=lambda q:bypass(old,pred,node,q)
    prefix=prefix_cut(old,new,first,left,pred,bypass_both(old,pred,node,first,first_clear),
        lambda q:lambda m:bypass_both(old,pred,node,q,left_clear(q)(m)),before)
    suffix=bypass_suffix(old,pred,node,right,z,apart,right_clear,after)
    return go_on(new,first,left,pred,right,z,prefix,suffix)

def insert_interior(old:Fn[Nat,Nat],first:Nat,left:List[Nat],pred:Nat,node:Nat,right:List[Nat],z:Nat,
        apart:Eq[node==pred,False],first_clear:And[Eq[first==pred,False],Eq[first==node,False]],
        left_clear:Pi[Nat,lambda q:Fn[Member[q,left],And[Eq[q==pred,False],Eq[q==node,False]]]],
        right_clear:Pi[Nat,lambda q:Fn[Member[q,right],And[Eq[q==pred,False],Eq[q==node,False]]]],
        before:Chain[old,first,left,pred],after:Chain[old,pred,right,z])->Chain[
        lambda q:insert(old,pred,node,q),first,joined(left,pred,Cons(node,right)),z]:
    new:Fn[Nat,Nat]=lambda q:insert(old,pred,node,q)
    prefix=prefix_cut(old,new,first,left,pred,insert_other(old,pred,node,first,first_clear),
        lambda q:lambda m:insert_other(old,pred,node,q,left_clear(q)(m)),before)
    suffix=insert_suffix(old,pred,node,right,z,apart,right_clear,after)
    return go_on(new,first,left,pred,Cons(node,right),z,prefix,suffix)

def unlink_neighbours(forward:Fn[Nat,Nat],backward:Fn[Nat,Nat],pred:Nat,node:Nat,succ:Nat,
        left:Eq[pred==node,False],right:Eq[succ==node,False],
        old_next:Eq[forward(node),succ],old_prev:Eq[backward(node),pred])->And[
        Eq[bypass(forward,pred,node,pred),succ],
        And[Eq[bypass(backward,succ,node,succ),pred],
            And[Eq[bypass(forward,pred,node,node),0],Eq[bypass(backward,succ,node,node),0]]]]:
    return Both(trans(bypass_at_pred(forward,pred,node,left),old_next),
        Both(trans(bypass_at_pred(backward,succ,node,right),old_prev),
            Both(bypass_detached(forward,pred,node),bypass_detached(backward,succ,node))))

def insert_neighbours(forward:Fn[Nat,Nat],backward:Fn[Nat,Nat],pred:Nat,node:Nat,succ:Nat,
        left:Eq[node==pred,False],right:Eq[node==succ,False],
        old_next:Eq[forward(pred),succ],old_prev:Eq[backward(succ),pred])->And[
        Eq[insert(forward,pred,node,pred),node],
        And[Eq[insert(forward,pred,node,node),succ],
            And[Eq[insert(backward,succ,node,succ),node],Eq[insert(backward,succ,node,node),pred]]]]:
    return Both(word_here(lambda q:word(forward,node,forward(pred),q),pred,node),
        Both(trans(insert_at_node(forward,pred,node,left),old_next),
            Both(word_here(lambda q:word(backward,node,backward(succ),q),succ,node),
                trans(insert_at_node(backward,succ,node,right),old_prev))))

def overwrite(old:Fn[Nat,Nat],at:Nat,v:Nat,w:Nat,q:Nat)->Eq[
        word(lambda i:word(old,at,v,i),at,w,q),word(old,at,w,q)]:
    match known(q==at):
        case Inl(yes): return rewrite(yes,Refl())
        case Inr(no): return rewrite(no,rewrite(no,Refl()))

def direct_relocation_equivalent(old:Fn[Nat,Nat],a:Nat,node:Nat,b:Nat,q:Nat,
        b_a:Eq[b==a,False],b_node:Eq[b==node,False])->Eq[
        insert(lambda i:bypass(old,a,node,i),b,node,q),direct_relocate(old,a,node,b,q)]:
    base:Fn[Nat,Nat]=lambda j:word(old,a,old(node),j)
    value=bypass_other(old,a,node,b,b_a,b_node)
    match known(q==b):
        case Inl(yes): return rewrite(yes,Refl())
        case Inr(no):
            return rewrite(no,rewrite(value,overwrite(base,node,0,old(b),q)))

def restored_main_start(old:Fn[Nat,Nat],main:Nat,late:Nat,tail:Nat,
        apart:Eq[main==late,False])->Eq[restore_forward(old,main,late,tail,main),old(late)]:
    base:Fn[Nat,Nat]=lambda j:word(old,tail,old(main),j)
    return trans(word_other(lambda i:word(base,main,old(late),i),late,0,main,apart),
        word_here(base,main,old(late)))

def restored_tail(old:Fn[Nat,Nat],main:Nat,late:Nat,tail:Nat,
        no_main:Eq[tail==main,False],no_late:Eq[tail==late,False])->Eq[
        restore_forward(old,main,late,tail,tail),old(main)]:
    base:Fn[Nat,Nat]=lambda j:word(old,tail,old(main),j)
    return trans(word_other(lambda i:word(base,main,old(late),i),late,0,tail,no_late),
        trans(word_other(base,main,old(late),tail,no_main),word_here(old,tail,old(main))))

def restored_late_empty(old:Fn[Nat,Nat],main:Nat,late:Nat,tail:Nat)->Eq[
        restore_forward(old,main,late,tail,late),0]:
    return word_here(lambda i:word(lambda j:word(old,tail,old(main),j),main,old(late),i),late,0)

def restored_other(old:Fn[Nat,Nat],main:Nat,late:Nat,tail:Nat,q:Nat,
        away:And[Eq[q==tail,False],And[Eq[q==main,False],Eq[q==late,False]]])->Eq[
        restore_forward(old,main,late,tail,q),old(q)]:
    base:Fn[Nat,Nat]=lambda j:word(old,tail,old(main),j)
    match away:
        case Both(t,Both(m,l)):
            return trans(word_other(lambda i:word(base,main,old(late),i),late,0,q,l),
                trans(word_other(base,main,old(late),q,m),word_other(old,tail,old(main),q,t)))

def restore_chain(old:Fn[Nat,Nat],main:Nat,late:Nat,tail:Nat,left:List[Nat],right:List[Nat],z:Nat,
        distinct:Eq[main==late,False],tail_main:Eq[tail==main,False],tail_late:Eq[tail==late,False],
        left_clear:Pi[Nat,lambda q:Fn[Member[q,left],And[Eq[q==tail,False],And[Eq[q==main,False],Eq[q==late,False]]]]],
        right_clear:Pi[Nat,lambda q:Fn[Member[q,right],And[Eq[q==tail,False],And[Eq[q==main,False],Eq[q==late,False]]]]],
        before:Chain[old,late,left,tail],after:Chain[old,main,right,z])->And[
        Chain[lambda q:restore_forward(old,main,late,tail,q),main,joined(left,tail,right),z],
        Eq[restore_forward(old,main,late,tail,late),0]]:
    new:Fn[Nat,Nat]=lambda q:restore_forward(old,main,late,tail,q)
    prefix=leave_from(old,new,late,main,left,tail,restored_main_start(old,main,late,tail,distinct),
        lambda q:lambda m:restored_other(old,main,late,tail,q,left_clear(q)(m)),before)
    suffix=leave_from(old,new,main,tail,right,z,restored_tail(old,main,late,tail,tail_main,tail_late),
        lambda q:lambda m:restored_other(old,main,late,tail,q,right_clear(q)(m)),after)
    return Both(go_on(new,main,left,tail,right,z,prefix,suffix),restored_late_empty(old,main,late,tail))

from pcc.proof.weak_reciprocal_links_source import linearize,chain_size,walk,walk_end
from pcc.proof.collection import First,Later

def walk_observes_chain(next:Fn[Nat,Nat],start:Nat,items:List[Nat],
        chain:Chain[next,start,items,0],
        live:Pi[Nat,lambda q:Fn[Member[q,items],Eq[q==0,False]]])->And[
        Eq[walk(next,start,chain_size(items)),linearize(items)],
        Eq[walk_end(next,start,chain_size(items)),0]]:
    match items,chain:
        case Nil(),Arrive(end):
            return Both(Refl(),end)
        case Cons(node,rest),Through(edge,more):
            match walk_observes_chain(next,node,rest,more,lambda q:lambda m:live(q)(Later(m))):
                case Both(rows,end):
                    return rewrite(edge,rewrite(live(node)(First()),rewrite(edge,Both(cong(lambda tail:[node,*tail],rows),end))))

def relocation_chain(old:Fn[Nat,Nat],a:Nat,node:Nat,b:Nat,start:Nat,items:List[Nat],z:Nat,
        b_a:Eq[b==a,False],b_node:Eq[b==node,False],
        composed:Chain[lambda q:insert(lambda i:bypass(old,a,node,i),b,node,q),start,items,z])->Chain[
        lambda q:direct_relocate(old,a,node,b,q),start,items,z]:
    before:Fn[Nat,Nat]=lambda q:insert(lambda i:bypass(old,a,node,i),b,node,q)
    after:Fn[Nat,Nat]=lambda q:direct_relocate(old,a,node,b,q)
    return leave_from(before,after,start,start,items,z,sym(direct_relocation_equivalent(old,a,node,b,start,b_a,b_node)),
        lambda q:lambda _:sym(direct_relocation_equivalent(old,a,node,b,q,b_a,b_node)),composed)

from pcc.proof.weak_reciprocal_links_source import restore_backward

def restore_backward_empty(prev:Fn[Nat,Nat],tail:Nat,q:Nat)->Eq[restore_backward(prev,0,tail,q),prev(q)]:
    return Refl()

def restore_backward_edge(prev:Fn[Nat,Nat],head:Nat,tail:Nat,live:Eq[head==0,False])->Eq[
        restore_backward(prev,head,tail,head),tail]:
    return rewrite(live,word_here(prev,head,tail))

def restore_backward_other(prev:Fn[Nat,Nat],head:Nat,tail:Nat,q:Nat,live:Eq[head==0,False],
        apart:Eq[q==head,False])->Eq[restore_backward(prev,head,tail,q),prev(q)]:
    return rewrite(live,word_other(prev,head,tail,q,apart))

from pcc.proof.weak_reciprocal_links_source import initial_head

def empty_initialized_head(next:Fn[Nat,Nat],start:Nat,
        initialized:Eq[next(start),initial_head()])->Chain[next,start,Nil(),0]:
    return Arrive(initialized)
