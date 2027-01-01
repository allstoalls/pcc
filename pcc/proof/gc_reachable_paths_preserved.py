"""Stable disposal preserves complete strong-reference paths.

The actual checked marking verdict excludes every pre-disposal reachable
source from the doomed set. The abstract graph clearing changes only
doomed sources, and physical retirement removes only freed sources.
Consequently the exact pre-disposal root/owner path is still a path in
the settled graph, not merely a surviving endpoint with an unrelated
remaining reference.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Nothing,Just,Inl,Inr,Both,sym,trans,cong,subst
from pcc.proof.collection import Edge,Ref,Member,First,Later
from pcc.proof.collector_refinement import look
from pcc.proof.collector_verdict import graph,join,from_object,listed
from pcc.proof.collector_recheck import own_edge
from pcc.proof.collector_settle import left_with,kept_all
from pcc.proof.collector_safety import Marked
from pcc.proof.collector_dispose import Deal,before,after,doomed
from pcc.proof.collector_progress import seen
from pcc.proof.heap_safety import Heap,Sound,Reach,Owned,Borrowed,Through,surviving
from pcc.proof.gc_physical_reachability import pre_reachable_kept,pre_reachable_not_freed


def member_left(a:List[Edge],b:List[Edge],e:Edge,member:Member[e,a])->Member[e,join(a,b)]:
    match a,member:
        case Nil(),_:return impossible(member)
        case Cons(_,rest),First():return First()
        case Cons(_,rest),Later(more):return Later(member_left(rest,b,e,more))


def member_right(a:List[Edge],b:List[Edge],e:Edge,member:Member[e,b])->Member[e,join(a,b)]:
    match a:
        case Nil():return member
        case Cons(_,rest):return Later(member_right(rest,b,e,member))


def object_member(u:Nat,refs:List[Nat],v:Nat,member:Member[v,refs])->Member[Ref(u,v),from_object(u,refs)]:
    match refs,member:
        case Nil(),_:return impossible(member)
        case Cons(_,rest),First():return First()
        case Cons(_,rest),Later(more):return Later(object_member(u,rest,v,more))


def graph_kept_edge(dead:Fn[Nat,Bool],refs:Fn[Nat,List[Nat]],bases:Fn[Nat,List[Nat]],items:List[Maybe[Nat]],
        other:List[Edge],s:Nat,v:Nat,edge:Member[Ref(s,v),graph(refs,items,other)],
        kept:Eq[dead(s),False])->Member[Ref(s,v),graph(lambda u:left_with(dead,bases,refs,u),items,other)]:
    match items:
        case Nil():return edge
        case Cons(Nothing(),rest):return graph_kept_edge(dead,refs,bases,rest,other,s,v,edge,kept)
        case Cons(Just(u),rest):
            current:Fn[Nat,List[Nat]]=lambda q:left_with(dead,bases,refs,q)
            match own_edge(u,refs(u),graph(refs,rest,other),s,v,edge):
                case Inl(Both(same,target)):
                    no=trans(cong(dead,sym(same)),kept)
                    word=subst(lambda xs:Member[v,xs],sym(kept_all(dead,bases,refs,u,no)),target)
                    in_group=member_left(from_object(u,current(u)),graph(current,rest,other),Ref(u,v),
                        object_member(u,current(u),v,word))
                    return subst(lambda q:Member[Ref(q,v),graph(current,Cons(Just(u),rest),other)],sym(same),in_group)
                case Inr(more):
                    return member_right(from_object(u,current(u)),graph(current,rest,other),Ref(s,v),
                        graph_kept_edge(dead,refs,bases,rest,other,s,v,more,kept))


def surviving_kept(freed:Fn[Nat,Bool],edges:List[Edge],s:Nat,v:Nat,edge:Member[Ref(s,v),edges],
        kept:Eq[freed(s),False])->Member[Ref(s,v),surviving(freed,edges)]:
    match edges,edge:
        case Nil(),_:return impossible(edge)
        case Cons(Ref(_, _),rest),First():return rewrite(kept,First())
        case Cons(Ref(a,b),rest),Later(more):
            match look(freed(a)):
                case Inl(gone):return rewrite(gone,surviving_kept(freed,rest,s,v,more,kept))
                case Inr(stays):return rewrite(stays,Later(surviving_kept(freed,rest,s,v,more,kept)))


def reachable_edge_preserved(d:Deal,s:Nat,v:Nat,reach:Reach[before(d),s],edge:Member[Ref(s,v),before(d).edges],
        good:Sound[before(d)],marked:Marked[lambda q:listed(q,d.items),graph(d.refs,d.items,d.others),d.counts,
            lambda q:listed(q,d.items),d.rooted,d.finalized,lambda q:seen(d.g(q))],
        less:Pi[Nat,lambda q:Fn[Eq[d.j.freed(q),True],Eq[doomed(d,q),True]]])->Member[Ref(s,v),after(d).edges]:
    dead:Fn[Nat,Bool]=lambda q:doomed(d,q)
    kept=pre_reachable_kept(d,s,reach,good,marked)
    not_freed=pre_reachable_not_freed(d,s,reach,good,marked,less)
    remaining=graph(lambda q:left_with(dead,d.j.bases,d.refs,q),d.items,d.others)
    return surviving_kept(d.j.freed,remaining,s,v,graph_kept_edge(dead,d.refs,d.j.bases,d.items,d.others,s,v,edge,kept),not_freed)


def reach_preserved(d:Deal,v:Nat,reach:Reach[before(d),v],good:Sound[before(d)],
        marked:Marked[lambda q:listed(q,d.items),graph(d.refs,d.items,d.others),d.counts,
            lambda q:listed(q,d.items),d.rooted,d.finalized,lambda q:seen(d.g(q))],
        less:Pi[Nat,lambda q:Fn[Eq[d.j.freed(q),True],Eq[doomed(d,q),True]]])->Reach[after(d),v]:
    match reach:
        case Owned(some):return Owned(some)
        case Borrowed(root):return Borrowed(root)
        case Through(s,path,edge):return Through(s,reach_preserved(d,s,path,good,marked,less),
            reachable_edge_preserved(d,s,v,path,edge,good,marked,less))
