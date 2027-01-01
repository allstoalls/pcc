"""Keep physical reference reads distinct from counted ownership.

Immortal targets still occupy physical slots but retain/release does not
change their header count. The collector's stopped batch contains mortal
objects. Removing only edges *to* non-counted targets leaves incoming
multiplicities and the mark closure unchanged for each batch member.
Edges from immortal owners to mortal targets are retained.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Inl,Inr,cong,trans,subst,sym,absurd
from pcc.proof.arithmetic import nat_eq_true,band_left,band_right
from pcc.proof.collection import Edge,Ref,Member,First,Later,inside,tally,clash
from pcc.proof.collector_refinement import look,branch,otherwise
from pcc.proof.collector_safety import Marked,Marks
from pcc.proof.gc_mark_graph_transport import same_seed


def counted_edges(counted:Fn[Nat,Bool],edges:List[Edge])->List[Edge]:
    match edges:
        case Nil():return Nil()
        case Cons(Ref(s,t),rest):
            return Cons(Ref(s,t),counted_edges(counted,rest)) if counted(t) else counted_edges(counted,rest)


def counted_member(counted:Fn[Nat,Bool],edges:List[Edge],edge:Edge,
        member:Member[edge,counted_edges(counted,edges)])->Member[edge,edges]:
    match edges:
        case Nil():return impossible(member)
        case Cons(Ref(s,t),rest):
            match look(counted(t)):
                case Inl(yes):
                    actual:Member[edge,Cons(Ref(s,t),counted_edges(counted,rest))]=subst(
                        lambda xs:Member[edge,xs],branch(yes,Refl()),member)
                    match actual:
                        case First():return First()
                        case Later(more):return Later(counted_member(counted,rest,edge,more))
                case Inr(no):
                    remain:Member[edge,counted_edges(counted,rest)]=subst(
                        lambda xs:Member[edge,xs],otherwise(no,Refl()),member)
                    return Later(counted_member(counted,rest,edge,remain))


def uncounted_not_target(counted:Fn[Nat,Bool],t:Nat,q:Nat,skip:Eq[counted(t),False],
        keep:Eq[counted(q),True])->Eq[t==q,False]:
    match look(t==q):
        case Inr(no):return no
        case Inl(yes):
            impossible_eq:Eq[counted(q),False]=trans(cong(counted,sym(nat_eq_true(t,q,yes))),skip)
            return absurd(clash(counted(q),keep,impossible_eq))


def same_incoming(batch:Fn[Nat,Bool],counted:Fn[Nat,Bool],edges:List[Edge],q:Nat,keep:Eq[counted(q),True])->Eq[
        inside(batch,edges,q),inside(batch,counted_edges(counted,edges),q)]:
    match edges:
        case Nil():return Refl()
        case Cons(Ref(s,t),rest):
            more=same_incoming(batch,counted,rest,q,keep)
            match look(counted(t)):
                case Inl(yes):return rewrite(yes,cong(lambda n:tally(batch(s) and t==q,n),more))
                case Inr(no):
                    different=uncounted_not_target(counted,t,q,no,keep)
                    match look(batch(s)):
                        case Inl(in_batch):return rewrite(no,rewrite(different,rewrite(in_batch,more)))
                        case Inr(outside):return rewrite(no,rewrite(different,rewrite(outside,more)))


def counted_marked(batch:Fn[Nat,Bool],counted:Fn[Nat,Bool],edges:List[Edge],counts:Fn[Nat,Nat],
        held:Fn[Nat,Bool],roots:Fn[Nat,Bool],finalized:Fn[Nat,Bool],marked:Fn[Nat,Bool],
        mortal_batch:Pi[Nat,lambda q:Fn[Eq[batch(q),True],Eq[counted(q),True]]],
        prior:Marked[batch,edges,counts,held,roots,finalized,marked])->Marked[
        batch,counted_edges(counted,edges),counts,held,roots,finalized,marked]:
    match prior:
        case Marks(seeds,spreads):
            return Marks(lambda q:lambda in_batch:lambda seed:seeds(q)(in_batch)(
                trans(same_seed(batch,edges,counted_edges(counted,edges),counts,held,roots,finalized,q,
                    same_incoming(batch,counted,edges,q,mortal_batch(q)(in_batch))),seed)),
                lambda u:lambda v:lambda edge:lambda from_batch:lambda to_batch:lambda already:
                    spreads(u)(v)(counted_member(counted,edges,Ref(u,v),edge))(from_batch)(to_batch)(already))
