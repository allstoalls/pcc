"""A unique acquired callback roster needs at most one dropped credit per identity.

Revalidation can only partition the captured identities. The saved-record
suffix cannot duplicate any originally acquired hold. A live reclassified
private owner for each dropped object therefore pays the entire suffix.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,linear,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Inl,Inr,cong,trans,sym
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collector_refinement import look,branch,otherwise
from pcc.proof.collector_clear import refs_to,Pays,head_false,rest_false
from pcc.proof.collector_yard import every
from pcc.proof.collector_settle import Once
from pcc.proof.collector_verdict import listed
from pcc.proof.collection import below_one
from pcc.proof.heap_safety import Heap
from pcc.proof.callback_hold_ownership_source import Record,EmptyRecord,Captured,outcomes
from pcc.proof.callback_hold_ownership import owners,identities,survivors,dropped,consumed,count_partition,preserved_identities
from pcc.proof.gc_revalidated_batch_once import original_objects


def original_absent_count(records:List[Record],q:Nat,absent:Eq[listed(q,original_objects(records)),False])->Eq[
        refs_to(q,owners(records)),0]:
    match records:
        case Nil():return Refl()
        case Cons(EmptyRecord(),rest):return original_absent_count(rest,q,absent)
        case Cons(Captured(obj,_,_,_,_,_),rest):
            other=head_false(q==obj,listed(q,original_objects(rest)),absent)
            return rewrite(other,original_absent_count(rest,q,rest_false(q==obj,listed(q,original_objects(rest)),absent)))


def original_count_exact(records:List[Record],q:Nat,unique:Once(original_objects(records)))->Eq[
        refs_to(q,owners(records)),1 if listed(q,original_objects(records)) else 0]:
    match records:
        case Nil():return Refl()
        case Cons(EmptyRecord(),rest):return original_count_exact(rest,q,unique)
        case Cons(Captured(obj,_,_,_,_,_),rest):
            match look(q==obj):
                case Inr(other):
                    return rewrite(other,original_count_exact(rest,q,unique.right))
                case Inl(same):
                    rest_absent=trans(cong(lambda v:listed(v,original_objects(rest)),nat_eq_true(q,obj,same)),unique.left)
                    return rewrite(same,rewrite(original_absent_count(rest,q,rest_absent),Refl()))


def original_count_bound(records:List[Record],q:Nat,unique:Once(original_objects(records)))->Eq[
        refs_to(q,owners(records))<=1,True]:
    exact=original_count_exact(records,q,unique)
    match look(listed(q,original_objects(records))):
        case Inl(yes):
            same=trans(exact,branch(yes,Refl()))
            return linear(same)
        case Inr(no):
            same=trans(exact,otherwise(no,Refl()))
            return linear(same)


def dropped_count_bound(records:List[Record],q:Nat,unique:Once(original_objects(records)))->Eq[
        refs_to(q,dropped(outcomes(records)))<=1,True]:
    exact=trans(cong(lambda xs:refs_to(q,xs),sym(preserved_identities(records))),count_partition(outcomes(records),q))
    return linear(original_count_bound(records,q,unique),exact)


def credit_pays(h:Heap,records:List[Record],unique:Once(original_objects(records)),
        credits:Pi[Nat,lambda q:Fn[Eq[1<=refs_to(q,dropped(outcomes(records))),True],Eq[1<=h.owners(q),True]]],
        q:Nat)->Eq[refs_to(q,dropped(outcomes(records)))<=h.owners(q),True]:
    match look(1<=refs_to(q,dropped(outcomes(records)))):
        case Inl(some):return linear(dropped_count_bound(records,q,unique),credits(q)(some))
        case Inr(none):return linear(below_one(refs_to(q,dropped(outcomes(records))),none))


def dropped_private_budget(h:Heap,records:List[Record],unique:Once(original_objects(records)),
        credits:Pi[Nat,lambda q:Fn[Eq[1<=refs_to(q,dropped(outcomes(records))),True],Eq[1<=h.owners(q),True]]])->Pays(
        lambda q:every(q),h.owners,dropped(outcomes(records))):
    return lambda q:lambda _:credit_pays(h,records,unique,credits,q)
