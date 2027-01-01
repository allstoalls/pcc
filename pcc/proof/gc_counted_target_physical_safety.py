"""Physical survivor closure when immortal targets do not participate in counts.

An excluded target can never be a retired batch member. Conversely, every
physical reference to a retired (counted) target is present in the counted
multiset. Thus counted-graph closure protects *all* physical references to
retired storage, without pretending references to immortals are null.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,impossible
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Inl,Inr,subst,absurd,sym
from pcc.proof.arithmetic import band_left
from pcc.proof.collection import Edge,Ref,Member,First,Later,Exact,reclaimed,clash
from pcc.proof.collector_refinement import look,branch,otherwise
from pcc.proof.collector_safety import Marked,closed
from pcc.proof.gc_counted_target_projection import counted_edges,counted_marked


def retained_member(counted:Fn[Nat,Bool],edges:List[Edge],u:Nat,v:Nat,
        member:Member[Ref(u,v),edges],keep:Eq[counted(v),True])->Member[Ref(u,v),counted_edges(counted,edges)]:
    match edges:
        case Nil():return impossible(member)
        case Cons(Ref(s,t),rest):
            match member:
                case First():
                    return subst(lambda xs:Member[Ref(u,v),xs],
                        sym(branch(keep,Refl())),First())
                case Later(more):
                    retained=retained_member(counted,rest,u,v,more,keep)
                    match look(counted(t)):
                        case Inl(yes):
                            return subst(lambda xs:Member[Ref(u,v),xs],sym(branch(yes,Refl())),Later(retained))
                        case Inr(no):
                            return subst(lambda xs:Member[Ref(u,v),xs],sym(otherwise(no,Refl())),retained)


def physical_closed(batch:Fn[Nat,Bool],counted:Fn[Nat,Bool],edges:List[Edge],owners:Fn[Nat,Nat],counts:Fn[Nat,Nat],
        held:Fn[Nat,Bool],roots:Fn[Nat,Bool],finalized:Fn[Nat,Bool],marked:Fn[Nat,Bool],
        mortal_batch:Pi[Nat,lambda q:Fn[Eq[batch(q),True],Eq[counted(q),True]]],
        exact:Exact(counted_edges(counted,edges),owners,counts,held),
        prior:Marked[batch,edges,counts,held,roots,finalized,marked],u:Nat,v:Nat,
        actual:Member[Ref(u,v),edges],gone:Eq[reclaimed(batch,marked,v),True])->Eq[reclaimed(batch,marked,u),True]:
    target=mortal_batch(v)(band_left(batch(v),not marked(v),gone))
    return closed(batch,counted_edges(counted,edges),owners,counts,held,roots,finalized,marked,exact,
        counted_marked(batch,counted,edges,counts,held,roots,finalized,marked,mortal_batch,prior),
        u,v,retained_member(counted,edges,u,v,actual,target),gone)


def excluded_stays(batch:Fn[Nat,Bool],counted:Fn[Nat,Bool],marked:Fn[Nat,Bool],
        mortal_batch:Pi[Nat,lambda q:Fn[Eq[batch(q),True],Eq[counted(q),True]]],
        q:Nat,excluded:Eq[counted(q),False])->Eq[reclaimed(batch,marked,q),False]:
    match look(reclaimed(batch,marked,q)):
        case Inr(no):return no
        case Inl(gone):return absurd(clash(counted(q),
            mortal_batch(q)(band_left(batch(q),not marked(q),gone)),excluded))
