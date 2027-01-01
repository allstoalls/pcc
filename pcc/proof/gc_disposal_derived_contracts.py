"""Derive disposal side conditions from the classified edge inventory.

The split of counted references into owned slots and base references
already entails base membership. Base type admission and the actual
freeing predicate imply that a base is not directly freed. The exterior
edge roster can be constructed by filtering the complete observed graph,
so it cannot contribute another internal edge to the disposal equation.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,impossible,linear,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Inl,Inr,trans,sym,cong
from pcc.proof.arithmetic import nat_eq_true,nat_eq_refl
from pcc.proof.collection import Edge,Ref,Member,First,Later,inside
from pcc.proof.collector_refinement import look,branch,otherwise
from pcc.proof.collector_clear import refs_to,frees,dead
from pcc.proof.collector_disposal_kind import deferred_kind
from pcc.proof.collector_settle import Split,Fewer,Spares,into_object
from pcc.proof.collector_dispose import Deal
from pcc.proof.collector_verdict import listed,from_object


def member_positive(v:Nat,rows:List[Nat],m:Member[v,rows])->Eq[1<=refs_to(v,rows),True]:
    match rows,m:
        case Cons(v,rest),First():
            return rewrite(nat_eq_refl(v),linear())
        case Cons(x,rest),Later(more):
            match look(v==x):
                case Inl(yes):
                    return rewrite(yes,linear())
                case Inr(no):
                    return rewrite(no,member_positive(v,rest,more))


def positive_member(v:Nat,rows:List[Nat],p:Eq[1<=refs_to(v,rows),True])->Member[v,rows]:
    match rows:
        case Nil():
            return impossible(p)
        case Cons(x,rest):
            match look(v==x):
                case Inl(yes):
                    match nat_eq_true(v,x,yes):
                        case Refl():
                            return First()
                case Inr(no):
                    same:Eq[refs_to(v,Cons(x,rest)),refs_to(v,rest)]=otherwise(no,Refl())
                    smaller:Eq[1<=refs_to(v,rest),True]=trans(sym(cong(lambda n:1<=n,same)),p)
                    return Later(positive_member(v,rest,smaller))


def split_implies_fewer(refs:Fn[Nat,List[Nat]],owned:Fn[Nat,List[Nat]],bases:Fn[Nat,List[Nat]],
        split:Split(refs,owned,bases))->Fewer(bases,refs):
    return lambda u:lambda v:lambda m:positive_member(v,refs(u),linear(
        sym(into_object(u,refs(u),v)),split(u)(v),member_positive(v,bases(u),m)))


def deferred_not_freed(d:Deal,v:Nat,tag:Eq[deferred_kind(d.j.kind(v)),True],
        dies:Eq[frees(d.j.s.k,d.active,d.g,d.j.kind,v),d.j.freed(v)])->Eq[d.j.freed(v),False]:
    match dead(d.j.s.k,d.active,d.g,v):
        case False:return sym(dies)
        case True:return trans(sym(dies),rewrite(tag,Refl()))


def base_types_imply_spares(d:Deal,
        tags:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[v,d.j.bases(u)],Eq[deferred_kind(d.j.kind(v)),True]]]],
        dies:Pi[Nat,lambda v:Eq[frees(d.j.s.k,d.active,d.g,d.j.kind,v),d.j.freed(v)]])->Spares(d.j.bases,d.j.freed):
    return lambda u:lambda v:lambda m:deferred_not_freed(d,v,tags(u)(v)(m),dies(v))


def exterior(batch:Fn[Nat,Bool],edges:List[Edge])->List[Edge]:
    match edges:
        case Nil():return Nil()
        case Cons(Ref(s,t),rest):
            return exterior(batch,rest) if batch(s) else Cons(Ref(s,t),exterior(batch,rest))


def exterior_no_internal(batch:Fn[Nat,Bool],edges:List[Edge],v:Nat)->Eq[inside(batch,exterior(batch,edges),v),0]:
    match edges:
        case Nil():return Refl()
        case Cons(Ref(s,t),rest):
            match look(batch(s)):
                case Inl(yes):
                    return trans(cong(lambda es:inside(batch,es,v),branch(yes,Refl())),exterior_no_internal(batch,rest,v))
                case Inr(no):
                    tail_zero:Eq[inside(batch,Cons(Ref(s,t),exterior(batch,rest)),v),0]=rewrite(no,exterior_no_internal(batch,rest,v))
                    return trans(cong(lambda es:inside(batch,es,v),otherwise(no,Refl())),tail_zero)


def deal_exterior_none(d:Deal,whole:List[Edge],
        derived:Eq[d.others,exterior(lambda q:listed(q,d.items),whole)])->Pi[Nat,lambda q:Eq[
            inside(lambda u:listed(u,d.items),d.others,q),0]]:
    return lambda q:trans(cong(lambda es:inside(lambda u:listed(u,d.items),es,q),derived),
        exterior_no_internal(lambda u:listed(u,d.items),whole,q))
