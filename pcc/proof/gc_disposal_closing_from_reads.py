"""Build the terminal Closing witness from the same physical mark Reads.

The geometry and role witness records only the physical address,
ownership and type facts. The pointer word, null/tagged classification
and exact ordered base list come from Reads, not a second traversal
postulate.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Int,Fn,Pi,Data,nonneg,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,And,Both,cong,sym,trans
from pcc.proof.integer import int_eq_true
from pcc.proof.memory import At,Ptr,Field,Slot,Link
from pcc.proof.collector_refinement import Reads,NoSlots,Weak,Plain,Strong,or_right,true_is_false
from pcc.proof.collector_ground import touched
from pcc.proof.collector_disposal_kind import deferred_kind
from pcc.proof.collector_plan import Job,Closing,ClosingNil,ClosingBorrowed,ClosingCut,ClosingBlank,ClosingClass
from pcc.proof.gc_disposal_slot_partition import base_words


def own_role(role:Int)->Bool:return role==nonneg(1)

def base_role(role:Int)->Bool:return role==nonneg(2)


def weak_not_owned(role:Int,h:Eq[role==nonneg(3),True])->Eq[role==nonneg(1),False]:
    return trans(cong(own_role,int_eq_true(role,nonneg(3),h)),Refl())


def weak_not_base(role:Int,h:Eq[role==nonneg(3),True])->Eq[role==nonneg(2),False]:
    return trans(cong(base_role,int_eq_true(role,nonneg(3),h)),Refl())


def base_not_owned(role:Int,h:Eq[role==nonneg(2),True])->Eq[role==nonneg(1),False]:
    return trans(cong(own_role,int_eq_true(role,nonneg(2),h)),Refl())


class PhysicalRoles[j:Job,u:Nat,slots:List[Slot]](Data):
    """Role/address assertions for the object's actual visitor sequence."""


@dataclass(frozen=True)
class RolesEnd[j:Job,u:Nat](PhysicalRoles[j,u,Nil()]):
    pass


@dataclass(frozen=True)
class RoleBorrowed[j:Job,u:Nat,p:Ptr,role:Int,rest:List[Slot]](PhysicalRoles[j,u,Cons(Field(p,role),rest)]):
    weak:Eq[role==nonneg(3),True]
    more:PhysicalRoles[j,u,rest]


@dataclass(frozen=True)
class RoleOwned[j:Job,u:Nat,b:Nat,o:Nat,role:Int,rest:List[Slot]](PhysicalRoles[j,u,Cons(Field(At(b,o),role),rest)]):
    owned:Eq[role==nonneg(1),True]
    here:Eq[j.s.spot(b)(o) and j.cleared(b)(o),True]
    mine:Eq[b==u or not j.s.thing(b),True]
    apart:Eq[(j.s.thing(b) and o==0) or (b==j.desk or b==j.bag),False]
    more:PhysicalRoles[j,u,rest]


@dataclass(frozen=True)
class RoleBase[j:Job,u:Nat,b:Nat,o:Nat,role:Int,rest:List[Slot]](PhysicalRoles[j,u,Cons(Field(At(b,o),role),rest)]):
    base:Eq[role==nonneg(2),True]
    mine:Eq[b==u or not j.s.thing(b),True]
    apart:Eq[(j.s.thing(b) and o==0) or (b==j.desk or b==j.bag),False]
    stays:Eq[touched(j.s,b,o),False]
    child:Pi[Nat,lambda c:Fn[Eq[j.s.base.heap(b)(o),Link(At(c,0))],And[Eq[j.s.thing(c),True],Eq[deferred_kind(j.kind(c)),True]]]]
    more:PhysicalRoles[j,u,rest]


def wrong_role(role:Bool,yes:Eq[role,True],no:Eq[role,False])->Eq[False,True]:
    return trans(sym(no),yes)


def closing_from_reads(j:Job,u:Nat,slots:List[Slot],refs:List[Nat],
        reads:Reads[j.s.k,j.s.base,slots,refs],roles:PhysicalRoles[j,u,slots])->Closing[
            j,u,slots,base_words(j.s.k,j.s.base,slots,refs,reads)]:
    match slots,reads,roles:
        case Nil(),NoSlots(),RolesEnd():return ClosingNil()
        case Cons(Field(p,role),rest),Weak(weak,more),RoleBorrowed(_,tail):
            return ClosingBorrowed(weak_not_owned(role,weak),weak_not_base(role,weak),
                closing_from_reads(j,u,rest,refs,more,tail))
        case Cons(Field(At(b,o),role),rest),Weak(weak,more),RoleOwned(owned,_,_,_,tail):
            contradiction=wrong_role(role==nonneg(1),owned,weak_not_owned(role,weak))
            return impossible(contradiction)
        case Cons(Field(At(b,o),role),rest),Weak(weak,more),RoleBase(base,_,_,_,_,tail):
            contradiction=wrong_role(role==nonneg(2),base,weak_not_base(role,weak))
            return impossible(contradiction)
        case Cons(Field(At(b,o),role),rest),Plain(_,strong,_,_,_,more),RoleBorrowed(weak,tail):
            contradiction=wrong_role(role==nonneg(3),weak,strong)
            return impossible(contradiction)
        case Cons(Field(At(b,o),role),rest),Strong(strong,_,_,more),RoleBorrowed(weak,tail):
            contradiction=wrong_role(role==nonneg(3),weak,strong)
            return impossible(contradiction)
        case Cons(Field(At(b,o),role),rest),Plain(q,_,_,word,plain,more),RoleOwned(owned,here,mine,apart,tail):
            return ClosingCut(owned,here,mine,apart,closing_from_reads(j,u,rest,refs,more,tail))
        case Cons(Field(At(b,o),role),rest),Plain(q,_,_,word,plain,more),RoleBase(base,mine,apart,stays,child,tail):
            return ClosingBlank(q,or_right(role==nonneg(1),role==nonneg(2),base),mine,apart,stays,word,plain,
                closing_from_reads(j,u,rest,refs,more,tail))
        case Cons(Field(At(b,o),role),rest),Strong(_,_,word,more),RoleOwned(owned,here,mine,apart,tail):
            match refs:
                case Cons(child,rest_refs):
                    return rewrite(owned,ClosingCut(owned,here,mine,apart,closing_from_reads(j,u,rest,rest_refs,more,tail)))
        case Cons(Field(At(b,o),role),rest),Strong(_,_,word,more),RoleBase(base,mine,apart,stays,child,tail):
            match refs:
                case Cons(c,rest_refs):
                    match child(c)(word):
                        case Both(thing,tag):
                            no=base_not_owned(role,base)
                            return rewrite(no,ClosingClass(no,base,mine,apart,stays,word,thing,tag,
                                closing_from_reads(j,u,rest,rest_refs,more,tail)))
