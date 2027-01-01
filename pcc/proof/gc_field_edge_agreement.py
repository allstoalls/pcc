"""Connect replacement of a physical owning word to model edge multiplicities.

Counts are compared for every source predicate, including singleton sources,
not only total incoming counts. Repeated edges remain counted separately.
The before graph agreement is supplied by the previous physical state.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,impossible,rewrite,linear
from pcc.proof.prelude import Eq,List,Nil,Cons,Refl,Inl,Inr,trans,cong,sym,absurd,monus
from pcc.proof.arithmetic import nat_eq_true,nat_eq_refl,band_left,band_right,both
from pcc.proof.memory import Memory,Slot
from pcc.proof.collector_refinement import Layout,look,true_is_false,otherwise
from pcc.proof.collection import Edge,Ref,Member,First,Later,inside,tally
from pcc.proof.heap_safety import Heap,remove,tally_swap
from pcc.proof.collector_verdict import from_object,join
from pcc.proof.gc_field_publish_word_agreement import publish_state
from pcc.proof.gc_field_reads_publication import Rebound,count_rebound


def remove_inside(edges:List[Edge],s:Nat,v:Nat,batch:Fn[Nat,Bool],q:Nat,here:Member[Ref(s,v),edges])->Eq[
        inside(batch,edges,q),tally(batch(s) and v==q,inside(batch,remove(edges,s,v),q))]:
    match edges:
        case Nil():return impossible(here)
        case Cons(Ref(a,b),rest):
            match look(a==s and b==v):
                case Inl(yes):
                    match nat_eq_true(a,s,band_left(a==s,b==v,yes)),nat_eq_true(b,v,band_right(a==s,b==v,yes)):
                        case Refl(),Refl():
                            return rewrite(yes,Refl())
                case Inr(no):
                    match here:
                        case First():
                            return absurd(true_is_false(s==s and v==v,both(nat_eq_refl(s),nat_eq_refl(v)),no))
                        case Later(below):
                            return rewrite(no,tally_swap(batch(a) and b==q,batch(s) and v==q,
                                inside(batch,rest,q),inside(batch,remove(rest,s,v),q),
                                remove_inside(rest,s,v,batch,q,below)))


def cancel_tally(hit:Bool,a:Nat,b:Nat,same:Eq[tally(hit,a),tally(hit,b)])->Eq[a,b]:
    match hit:
        case False:return same
        case True:return cong(lambda n:monus(n,1),same)


def publish_agrees(h:Heap,k:Layout,m:Memory,d:Nat,o:Nat,source:Nat,old:Nat,new:Nat,
        slots:List[Slot],xs:List[Nat],ys:List[Nat],edit:Rebound[k,m,d,o,old,new,slots,xs,ys],
        more:List[Edge],old_member:Member[Ref(source,old),h.edges],
        prior:Pi[Fn[Nat,Bool],lambda batch:Pi[Nat,lambda q:Eq[
            inside(batch,join(from_object(source,xs),more),q),inside(batch,h.edges,q)]]],
        batch:Fn[Nat,Bool],q:Nat)->Eq[
            inside(batch,join(from_object(source,ys),more),q),
            inside(batch,publish_state(h,source,old,new).edges,q)]:
    hit_old=batch(source) and old==q
    hit_new=batch(source) and new==q
    physical=count_rebound(k,m,d,o,old,new,slots,xs,ys,edit,source,batch,q,more)
    before=prior(batch)(q)
    removed=remove_inside(h.edges,source,old,batch,q,old_member)
    remaining=inside(batch,remove(h.edges,source,old),q)
    physical_after=inside(batch,join(from_object(source,ys),more),q)
    abstract_after=inside(batch,publish_state(h,source,old,new).edges,q)
    same=trans(physical,trans(cong(lambda n:tally(hit_new,n),trans(before,removed)),
        tally_swap(hit_new,hit_old,tally(hit_old,remaining),remaining,Refl())))
    return cancel_tally(hit_old,physical_after,abstract_after,same)


from pcc.proof.collection import tally_hit,tally_more
from pcc.proof.gc_field_reads_publication import RebindHere,RebindWeak,RebindPlain,RebindStrong


def physical_displaced_edge(k:Layout,m:Memory,d:Nat,o:Nat,source:Nat,old:Nat,new:Nat,
        slots:List[Slot],xs:List[Nat],ys:List[Nat],edit:Rebound[k,m,d,o,old,new,slots,xs,ys],
        more:List[Edge])->Member[Ref(source,old),join(from_object(source,xs),more)]:
    match slots,edit:
        case Cons(_,tail),RebindHere(_,_,_,rest):
            return First()
        case Cons(_,tail),RebindWeak(_,rest):
            return physical_displaced_edge(k,m,d,o,source,old,new,tail,xs,ys,rest,more)
        case Cons(_,tail),RebindPlain(_,_,_,_,_,_,rest):
            return physical_displaced_edge(k,m,d,o,source,old,new,tail,xs,ys,rest,more)
        case Cons(_,tail),RebindStrong(_,_,_,_,rest):
            match xs,ys:
                case Cons(child,kids),Cons(same_child,next_kids):
                    return Later(physical_displaced_edge(k,m,d,o,source,old,new,tail,kids,next_kids,rest,more))


def positive_edge_count(edges:List[Edge],s:Nat,v:Nat,here:Member[Ref(s,v),edges])->Eq[
        1<=inside(lambda u:u==s,edges,v),True]:
    match edges,here:
        case Cons(_,rest),First():
            return tally_hit(s==s and v==v,inside(lambda u:u==s,rest,v),both(nat_eq_refl(s),nat_eq_refl(v)))
        case Cons(Ref(a,b),rest),Later(below):
            return tally_more(a==s and b==v,inside(lambda u:u==s,rest,v),positive_edge_count(rest,s,v,below))


def member_from_positive(edges:List[Edge],s:Nat,v:Nat,positive:Eq[1<=inside(lambda u:u==s,edges,v),True])->Member[Ref(s,v),edges]:
    match edges:
        case Nil():return impossible(positive)
        case Cons(Ref(a,b),rest):
            match look(a==s and b==v):
                case Inl(yes):
                    match nat_eq_true(a,s,band_left(a==s,b==v,yes)),nat_eq_true(b,v,band_right(a==s,b==v,yes)):
                        case Refl(),Refl():return First()
                case Inr(no):
                    same:Eq[tally(a==s and b==v,inside(lambda u:u==s,rest,v)),inside(lambda u:u==s,rest,v)]=otherwise(no,Refl())
                    return Later(member_from_positive(rest,s,v,trans(sym(cong(lambda n:1<=n,same)),positive)))


def prior_old_edge(h:Heap,k:Layout,m:Memory,d:Nat,o:Nat,source:Nat,old:Nat,new:Nat,
        slots:List[Slot],xs:List[Nat],ys:List[Nat],edit:Rebound[k,m,d,o,old,new,slots,xs,ys],more:List[Edge],
        prior:Pi[Fn[Nat,Bool],lambda batch:Pi[Nat,lambda q:Eq[
            inside(batch,join(from_object(source,xs),more),q),inside(batch,h.edges,q)]]])->Member[Ref(source,old),h.edges]:
    physical=join(from_object(source,xs),more)
    here=physical_displaced_edge(k,m,d,o,source,old,new,slots,xs,ys,edit,more)
    positive=positive_edge_count(physical,source,old,here)
    return member_from_positive(h.edges,source,old,trans(sym(cong(lambda n:1<=n,prior(lambda u:u==source)(old))),positive))


def actual_graph_publication(h:Heap,k:Layout,m:Memory,d:Nat,o:Nat,source:Nat,old:Nat,new:Nat,
        slots:List[Slot],xs:List[Nat],ys:List[Nat],edit:Rebound[k,m,d,o,old,new,slots,xs,ys],more:List[Edge],
        prior:Pi[Fn[Nat,Bool],lambda batch:Pi[Nat,lambda q:Eq[
            inside(batch,join(from_object(source,xs),more),q),inside(batch,h.edges,q)]]])->Pi[
                Fn[Nat,Bool],lambda batch:Pi[Nat,lambda q:Eq[
                    inside(batch,join(from_object(source,ys),more),q),inside(batch,publish_state(h,source,old,new).edges,q)]]]:
    return lambda batch:lambda q:publish_agrees(h,k,m,d,o,source,old,new,slots,xs,ys,edit,more,
        prior_old_edge(h,k,m,d,o,source,old,new,slots,xs,ys,edit,more,prior),prior,batch,q)
