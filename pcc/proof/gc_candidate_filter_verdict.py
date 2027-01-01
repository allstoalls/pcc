"""Initial compaction retains exactly the new unreachable verdict."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,impossible
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Inl,Inr,cong,trans
from pcc.proof.collector_refinement import look,branch,otherwise
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_selection import joined_in,left_out
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.materialized_census import as_batch
from pcc.proof.gc_candidate_compaction import filtered


def filter_members_exact(rows:List[Nat],keep:Fn[Nat,Bool],q:Nat)->Eq[
        listed(q,as_batch(filtered(rows,keep))),listed(q,as_batch(rows)) and keep(q)]:
    match rows:
        case Nil():return Refl()
        case Cons(node,rest):
            match look(keep(node)):
                case Inl(yes):
                    return trans(cong(lambda xs:listed(q,as_batch(xs)),branch(yes,Refl())),
                        joined_in(q==node,listed(q,as_batch(rest)),keep(q),listed(q,as_batch(filtered(rest,keep))),
                            filter_members_exact(rest,keep,q),
                            lambda eq:trans(cong(keep,nat_eq_true(q,node,eq)),yes)))
                case Inr(no):
                    return trans(cong(lambda xs:listed(q,as_batch(xs)),otherwise(no,Refl())),
                        left_out(q==node,listed(q,as_batch(rest)),keep(q),listed(q,as_batch(filtered(rest,keep))),
                            filter_members_exact(rest,keep,q),
                            lambda eq:trans(cong(keep,nat_eq_true(q,node,eq)),no)))


def additional_mark_filter(batch:Bool,old:Bool,new:Bool,
        monotone:Fn[Eq[old,True],Eq[new,True]])->Eq[
            (batch and not old) and not new,batch and not new]:
    match batch,old,new:
        case False,_,_:return Refl()
        case True,False,_:return Refl()
        case True,True,True:return Refl()
        case True,True,False:
            contradiction:Eq[False,True]=monotone(Refl())
            return impossible(contradiction)


def filtered_verdict_exact(rows:List[Nat],batch:Fn[Nat,Bool],old:Fn[Nat,Bool],new:Fn[Nat,Bool],q:Nat,
        selected:Eq[listed(q,as_batch(rows)),batch(q) and not old(q)],
        monotone:Fn[Eq[old(q),True],Eq[new(q),True]])->Eq[
        listed(q,as_batch(filtered(rows,lambda v:not new(v)))),batch(q) and not new(q)]:
    return trans(filter_members_exact(rows,lambda v:not new(v),q),
        trans(cong(lambda b:b and not new(q),selected),additional_mark_filter(batch(q),old(q),new(q),monotone)))
