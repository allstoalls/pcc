"""Construct the actual clear-list contract from the marking slot Reads.

FreshCover records the physical order and freshness of each owned slot,
including empty ones. It supplies no child list: the owned children are
derived from the same Reads used for the mark and the reference split.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Int,Fn,Pi,Data,rewrite,nonneg,impossible
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Maybe,Just,Nothing,sym,trans
from pcc.proof.collection import Member,First,Later
from pcc.proof.integer import int_eq_true
from pcc.proof.memory import At,Field,Ptr,Slot
from pcc.proof.collector_ground import Ground
from pcc.proof.collector_refinement import Reads,NoSlots,Weak,Plain,Strong
from pcc.proof.collector_clear import Cuts,CutEnd,CutOther,CutPlain,CutChild,plus,Lists,ListsEnd,ListsNothing,ListsAlive,ListsDead
from pcc.proof.gc_disposal_slot_partition import owned_words


class FreshCover[s:Ground,done:Fn[Nat,Nat,Bool],slots:List[Slot],end:Fn[Nat,Nat,Bool]](Data):
    """Each owned physical address is a new clearable slot."""


@dataclass(frozen=True)
class FreshEnd[s:Ground,done:Fn[Nat,Nat,Bool]](FreshCover[s,done,Nil(),done]):
    pass


@dataclass(frozen=True)
class FreshOther[s:Ground,done:Fn[Nat,Nat,Bool],p:Ptr,role:Int,rest:List[Slot],end:Fn[Nat,Nat,Bool]](
        FreshCover[s,done,Cons(Field(p,role),rest),end]):
    other:Eq[role==nonneg(1),False]
    more:FreshCover[s,done,rest,end]


@dataclass(frozen=True)
class FreshOwned[s:Ground,done:Fn[Nat,Nat,Bool],b:Nat,o:Nat,role:Int,rest:List[Slot],end:Fn[Nat,Nat,Bool]](
        FreshCover[s,done,Cons(Field(At(b,o),role),rest),end]):
    owned:Eq[role==nonneg(1),True]
    spot:Eq[s.spot(b)(o),True]
    fresh:Eq[done(b)(o),False]
    more:FreshCover[s,plus(done,b,o),rest,end]


def different_role(role:Int,weak:Eq[role==nonneg(3),True],owned:Eq[role==nonneg(1),True])->Eq[False,True]:
    contradiction:Eq[nonneg(3),nonneg(1)]=trans(sym(int_eq_true(role,nonneg(3),weak)),int_eq_true(role,nonneg(1),owned))
    return impossible(contradiction)


def cuts_from_reads(s:Ground,done:Fn[Nat,Nat,Bool],slots:List[Slot],refs:List[Nat],end:Fn[Nat,Nat,Bool],
        reads:Reads[s.k,s.base,slots,refs],fresh:FreshCover[s,done,slots,end],
        targets:Pi[Nat,lambda v:Fn[Member[v,refs],Eq[s.thing(v),True]]])->Cuts[
        s,done,slots,owned_words(s.k,s.base,slots,refs,reads),end]:
    match slots,reads,fresh:
        case Nil(),NoSlots(),FreshEnd():return CutEnd()
        case Cons(Field(p,role),rest),Weak(_,more),FreshOther(other,next):
            return CutOther(other,cuts_from_reads(s,done,rest,refs,end,more,next,targets))
        case Cons(Field(At(b,o),role),rest),Weak(weak,more),FreshOwned(owned,spot,free,next):
            contradiction=different_role(role,weak,owned)
            return impossible(contradiction)
        case Cons(Field(At(b,o),role),rest),Plain(q,_,_,word,plain,more),FreshOther(other,next):
            return CutOther(other,cuts_from_reads(s,done,rest,refs,end,more,next,targets))
        case Cons(Field(At(b,o),role),rest),Plain(q,_,_,word,plain,more),FreshOwned(owned,spot,free,next):
            return CutPlain(q,owned,spot,free,word,plain,
                cuts_from_reads(s,plus(done,b,o),rest,refs,end,more,next,targets))
        case Cons(Field(At(b,o),role),rest),Strong(_,_,word,more),FreshOther(other,next):
            match refs:
                case Cons(child,kids):
                    return rewrite(other,CutOther(other,cuts_from_reads(s,done,rest,kids,end,more,next,
                        lambda v:lambda m:targets(v)(Later(m)))))
        case Cons(Field(At(b,o),role),rest),Strong(_,_,word,more),FreshOwned(owned,spot,free,next):
            match refs:
                case Cons(child,kids):
                    return rewrite(owned,CutChild(owned,spot,free,word,targets(child)(First()),
                        cuts_from_reads(s,plus(done,b,o),rest,kids,end,more,next,
                            lambda v:lambda m:targets(v)(Later(m)))))


class FreshRows[s:Ground,dead:Fn[Nat,Bool],done:Fn[Nat,Nat,Bool],items:List[Maybe[Nat]],end:Fn[Nat,Nat,Bool]](Data):
    """Ordered physical clear addresses, independently of counted children."""


@dataclass(frozen=True)
class RowsEnd[s:Ground,dead:Fn[Nat,Bool],done:Fn[Nat,Nat,Bool]](FreshRows[s,dead,done,Nil(),done]):
    pass


@dataclass(frozen=True)
class RowsBlank[s:Ground,dead:Fn[Nat,Bool],done:Fn[Nat,Nat,Bool],rest:List[Maybe[Nat]],end:Fn[Nat,Nat,Bool]](
        FreshRows[s,dead,done,Cons(Nothing(),rest),end]):
    more:FreshRows[s,dead,done,rest,end]


@dataclass(frozen=True)
class RowsAlive[s:Ground,dead:Fn[Nat,Bool],done:Fn[Nat,Nat,Bool],u:Nat,rest:List[Maybe[Nat]],end:Fn[Nat,Nat,Bool]](
        FreshRows[s,dead,done,Cons(Just(u),rest),end]):
    alive:Eq[dead(u),False]
    more:FreshRows[s,dead,done,rest,end]


@dataclass(frozen=True)
class RowsDead[s:Ground,dead:Fn[Nat,Bool],done:Fn[Nat,Nat,Bool],u:Nat,rest:List[Maybe[Nat]],end:Fn[Nat,Nat,Bool]](
        FreshRows[s,dead,done,Cons(Just(u),rest),end]):
    gone:Eq[dead(u),True]
    middle:Fn[Nat,Nat,Bool]
    fresh:FreshCover[s,done,s.w.slots_of(At(u,0)),middle]
    more:FreshRows[s,dead,middle,rest,end]


def lists_from_same_reads(s:Ground,dead:Fn[Nat,Bool],done:Fn[Nat,Nat,Bool],items:List[Maybe[Nat]],end:Fn[Nat,Nat,Bool],
        refs:Fn[Nat,List[Nat]],reads:Pi[Nat,lambda u:Reads[s.k,s.base,s.w.slots_of(At(u,0)),refs(u)]],
        targets:Pi[Nat,lambda u:Pi[Nat,lambda v:Fn[Member[v,refs(u)],Eq[s.thing(v),True]]]],
        rows:FreshRows[s,dead,done,items,end])->Lists[s,
            lambda u:owned_words(s.k,s.base,s.w.slots_of(At(u,0)),refs(u),reads(u)),dead,done,items,end]:
    match items,rows:
        case Nil(),RowsEnd():return ListsEnd()
        case Cons(Nothing(),rest),RowsBlank(more):
            return ListsNothing(lists_from_same_reads(s,dead,done,rest,end,refs,reads,targets,more))
        case Cons(Just(u),rest),RowsAlive(alive,more):
            return ListsAlive(alive,lists_from_same_reads(s,dead,done,rest,end,refs,reads,targets,more))
        case Cons(Just(u),rest),RowsDead(gone,middle,fresh,more):
            return ListsDead(gone,middle,cuts_from_reads(s,done,s.w.slots_of(At(u,0)),refs(u),middle,
                reads(u),fresh,targets(u)),lists_from_same_reads(s,dead,middle,rest,end,refs,reads,targets,more))
