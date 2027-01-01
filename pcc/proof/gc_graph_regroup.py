"""Regroup physical graph edges without changing multiplicities or ownership.

A source-group extraction removes precisely those edges from the input;
their order is retained within the group. Repeating this for selected
owners leaves all incoming counts unchanged and introduces no edge.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,linear,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Nothing,Just,Or,Inl,Inr,cong,trans,sym,subst
from pcc.proof.collection import Edge,Ref,Member,First,Later,inside,tally
from pcc.proof.collector_verdict import join,tally_add
from pcc.proof.collector_refinement import look,branch,otherwise
from pcc.proof.gc_disposal_derived_contracts import exterior


def pick(filter_:Fn[Nat,Bool],edges:List[Edge])->List[Edge]:
    match edges:
        case Nil():return Nil()
        case Cons(Ref(s,t),rest):
            return Cons(Ref(s,t),pick(filter_,rest)) if filter_(s) else pick(filter_,rest)


def tally_right(a:Bool,x:Nat,y:Nat)->Eq[tally(a,x+y),x+tally(a,y)]:
    match a:
        case False:return Refl()
        case True:return linear()


def inside_join(batch:Fn[Nat,Bool],a:List[Edge],b:List[Edge],q:Nat)->Eq[
        inside(batch,join(a,b),q),inside(batch,a,q)+inside(batch,b,q)]:
    match a:
        case Nil():return linear()
        case Cons(Ref(s,t),rest):
            hit=batch(s) and t==q
            return trans(cong(lambda n:tally(hit,n),inside_join(batch,rest,b,q)),
                tally_add(hit,inside(batch,rest,q),inside(batch,b,q)))


def partition_inside(batch:Fn[Nat,Bool],filter_:Fn[Nat,Bool],edges:List[Edge],q:Nat)->Eq[
        inside(batch,edges,q),inside(batch,pick(filter_,edges),q)+inside(batch,exterior(filter_,edges),q)]:
    match edges:
        case Nil():return Refl()
        case Cons(Ref(s,t),rest):
            hit=batch(s) and t==q
            exact=cong(lambda n:tally(hit,n),partition_inside(batch,filter_,rest,q))
            match look(filter_(s)):
                case Inl(yes):
                    return rewrite(yes,trans(exact,tally_add(hit,inside(batch,pick(filter_,rest),q),
                        inside(batch,exterior(filter_,rest),q))))
                case Inr(no):
                    return rewrite(no,trans(exact,tally_right(hit,inside(batch,pick(filter_,rest),q),
                        inside(batch,exterior(filter_,rest),q))))


def picked_member(filter_:Fn[Nat,Bool],edges:List[Edge],e:Edge,member:Member[e,pick(filter_,edges)])->Member[e,edges]:
    match edges:
        case Nil():return impossible(member)
        case Cons(Ref(s,t),rest):
            match look(filter_(s)):
                case Inl(yes):
                    selected:Member[e,Cons(Ref(s,t),pick(filter_,rest))]=subst(lambda xs:Member[e,xs],branch(yes,Refl()),member)
                    match selected:
                        case First():return First()
                        case Later(more):return Later(picked_member(filter_,rest,e,more))
                case Inr(no):
                    remaining:Member[e,pick(filter_,rest)]=subst(lambda xs:Member[e,xs],otherwise(no,Refl()),member)
                    return Later(picked_member(filter_,rest,e,remaining))


def exterior_member(filter_:Fn[Nat,Bool],edges:List[Edge],e:Edge,member:Member[e,exterior(filter_,edges)])->Member[e,edges]:
    match edges:
        case Nil():return impossible(member)
        case Cons(Ref(s,t),rest):
            match look(filter_(s)):
                case Inl(yes):
                    remaining:Member[e,exterior(filter_,rest)]=subst(lambda xs:Member[e,xs],branch(yes,Refl()),member)
                    return Later(exterior_member(filter_,rest,e,remaining))
                case Inr(no):
                    selected:Member[e,Cons(Ref(s,t),exterior(filter_,rest))]=subst(lambda xs:Member[e,xs],otherwise(no,Refl()),member)
                    match selected:
                        case First():return First()
                        case Later(more):return Later(exterior_member(filter_,rest,e,more))


def join_members(a:List[Edge],b:List[Edge],e:Edge,member:Member[e,join(a,b)])->Or[Member[e,a],Member[e,b]]:
    match a:
        case Nil():return Inr(member)
        case Cons(x,rest):
            match member:
                case First():return Inl(First())
                case Later(more):
                    match join_members(rest,b,e,more):
                        case Inl(left):return Inl(Later(left))
                        case Inr(right):return Inr(right)


def regroup(items:List[Maybe[Nat]],edges:List[Edge])->List[Edge]:
    match items:
        case Nil():return edges
        case Cons(Nothing(),rest):return regroup(rest,edges)
        case Cons(Just(u),rest):
            return join(pick(lambda s:s==u,edges),regroup(rest,exterior(lambda s:s==u,edges)))


def regroup_inside(batch:Fn[Nat,Bool],items:List[Maybe[Nat]],edges:List[Edge],q:Nat)->Eq[
        inside(batch,regroup(items,edges),q),inside(batch,edges,q)]:
    match items:
        case Nil():return Refl()
        case Cons(Nothing(),rest):return regroup_inside(batch,rest,edges,q)
        case Cons(Just(u),rest):
            group:Fn[Nat,Bool]=lambda s:s==u
            first=pick(group,edges)
            tail=exterior(group,edges)
            return trans(inside_join(batch,first,regroup(rest,tail),q),trans(
                cong(lambda n:inside(batch,first,q)+n,regroup_inside(batch,rest,tail,q)),
                sym(partition_inside(batch,group,edges,q))))


def regroup_member(items:List[Maybe[Nat]],edges:List[Edge],e:Edge,member:Member[e,regroup(items,edges)])->Member[e,edges]:
    match items:
        case Nil():return member
        case Cons(Nothing(),rest):return regroup_member(rest,edges,e,member)
        case Cons(Just(u),rest):
            group:Fn[Nat,Bool]=lambda s:s==u
            tail=exterior(group,edges)
            match join_members(pick(group,edges),regroup(rest,tail),e,member):
                case Inl(first):return picked_member(group,edges,e,first)
                case Inr(later):return exterior_member(group,edges,e,regroup_member(rest,tail,e,later))
