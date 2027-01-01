"""Canonical list backing addresses across inline storage and growth.

The items pointer is either owner+40 (the four inline slots) or a
separately allocated buffer. Normalize an interior pointer to its
allocation block and offset before checking physical uniqueness.
An external buffer has one owner in the allocation inventory.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Data,nonneg,linear,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,Maybe,Just,Nothing,Inl,Inr,absurd,cong,sym,trans
from pcc.proof.arithmetic import nat_eq_true,nat_eq_refl
from pcc.proof.collector_refinement import look,differ,true_is_false,bor_left,or_right,and_left_false
from pcc.proof.collector_free import and_no
from pcc.proof.memory import Ptr,At,same_ptr,Field,Slot


class Storage(Data):pass


@dataclass(frozen=True)
class Inline(Storage):
    owner:Nat


@dataclass(frozen=True)
class External(Storage):
    owner:Nat
    buffer:Nat


def list_owner(s:Storage)->Nat:
    match s:
        case Inline(owner):return owner
        case External(owner,_):return owner


def block_of(s:Storage)->Nat:
    match s:
        case Inline(owner):return owner
        case External(_,buffer):return buffer


def items_pointer(s:Storage)->Ptr:
    match s:
        case Inline(owner):return At(owner,40)
        case External(_,buffer):return At(buffer,0)


def slot_pointer(s:Storage,i:Nat)->Ptr:
    match s:
        case Inline(owner):return At(owner,40+i*8)
        case External(_,buffer):return At(buffer,i*8)


def canonical_slot(s:Storage,i:Nat)->Slot:
    return Field(slot_pointer(s,i),nonneg(1))


class Backing[thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],s:Storage](Data):
    pass


@dataclass(frozen=True)
class InlineBacking[thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],owner:Nat](Backing[thing,raw_owner,Inline(owner)]):
    live:Eq[thing(owner),True]


@dataclass(frozen=True)
class ExternalBacking[thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],owner:Nat,buffer:Nat](Backing[thing,raw_owner,External(owner,buffer)]):
    live:Eq[thing(owner),True]
    raw:Eq[thing(buffer),False]
    owned:Eq[raw_owner(buffer),Just(owner)]


def mine(s:Storage,thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],backing:Backing[thing,raw_owner,s])->Eq[
        block_of(s)==list_owner(s) or not thing(block_of(s)),True]:
    match s,backing:
        case Inline(owner),InlineBacking(_):return bor_left(owner==owner,not thing(owner),nat_eq_refl(owner))
        case External(owner,buf),ExternalBacking(_,raw,_):
            return or_right(buf==owner,not thing(buf),rewrite(raw,Refl()))


def object_raw_disjoint(thing:Fn[Nat,Bool],owner:Nat,raw:Nat,live:Eq[thing(owner),True],absent:Eq[thing(raw),False])->Eq[owner==raw,False]:
    return differ(owner,raw,lambda eq:true_is_false(thing(raw),trans(sym(cong(thing,eq)),live),absent))


def same_owner(a:Nat,b:Nat,e:Eq[Just(a),Just(b)])->Eq[a,b]:
    match e:
        case Refl():return Refl()


def nat_eq_refl_after(u:Nat,v:Nat,e:Eq[u,v])->Eq[u==v,True]:
    match e:
        case Refl():return nat_eq_refl(u)


def backing_disjoint(thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],a:Storage,b:Storage,
        left:Backing[thing,raw_owner,a],right:Backing[thing,raw_owner,b],
        different:Eq[list_owner(a)==list_owner(b),False])->Eq[block_of(a)==block_of(b),False]:
    match a,b,left,right:
        case Inline(u),Inline(v),InlineBacking(_),InlineBacking(_):return different
        case Inline(u),External(v,p),InlineBacking(live),ExternalBacking(_,raw,_):
            return object_raw_disjoint(thing,u,p,live,raw)
        case External(u,p),Inline(v),ExternalBacking(_,raw,_),InlineBacking(live):
            return differ(p,v,lambda eq:true_is_false(thing(v),live,trans(cong(thing,sym(eq)),raw)))
        case External(u,p),External(v,q),ExternalBacking(_,_,owns),ExternalBacking(_,_,other):
            return differ(p,q,lambda eq:true_is_false(u==v,nat_eq_refl_after(u,v,same_owner(u,v,
                trans(sym(owns),trans(cong(raw_owner,eq),other)))),different))




def distinct_lists_slots(thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],a:Storage,b:Storage,
        left:Backing[thing,raw_owner,a],right:Backing[thing,raw_owner,b],
        different:Eq[list_owner(a)==list_owner(b),False],i:Nat,j:Nat)->Eq[
            same_ptr(slot_pointer(a,i),slot_pointer(b,j)),False]:
    match a,b:
        case Inline(u),Inline(v):
            return and_no(40+i*8==40+j*8,u==v,backing_disjoint(thing,raw_owner,a,b,left,right,different))
        case Inline(u),External(v,p):
            return and_no(40+i*8==j*8,u==p,backing_disjoint(thing,raw_owner,a,b,left,right,different))
        case External(u,p),Inline(v):
            return and_no(i*8==40+j*8,p==v,backing_disjoint(thing,raw_owner,a,b,left,right,different))
        case External(u,p),External(v,q):
            return and_no(i*8==j*8,p==q,backing_disjoint(thing,raw_owner,a,b,left,right,different))


def publish(raw_owner:Fn[Nat,Maybe[Nat]],owner:Nat,new:Nat)->Fn[Nat,Maybe[Nat]]:
    return lambda b:Just(owner) if b==new else raw_owner(b)


def published_backing(thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],s:Storage,old:Backing[thing,raw_owner,s],
        new:Nat,raw:Eq[thing(new),False],fresh:Eq[raw_owner(new),Nothing()])->Backing[
            thing,publish(raw_owner,list_owner(s),new),External(list_owner(s),new)]:
    match s,old:
        case Inline(owner),InlineBacking(live):
            return ExternalBacking(live,raw,rewrite(nat_eq_refl(new),Refl()))
        case External(owner,buf),ExternalBacking(live,_,_):
            return ExternalBacking(live,raw,rewrite(nat_eq_refl(new),Refl()))


def preserve_other(thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],s:Storage,other:Backing[thing,raw_owner,s],
        owner:Nat,new:Nat,fresh:Eq[raw_owner(new),Nothing()])->Backing[thing,publish(raw_owner,owner,new),s]:
    match s,other:
        case Inline(u),InlineBacking(live):return InlineBacking(live)
        case External(u,p),ExternalBacking(live,raw,own):
            match look(p==new):
                case Inr(no):return ExternalBacking(live,raw,rewrite(no,own))
                case Inl(yes):
                    eq=nat_eq_true(p,new,yes)
                    contradiction:Eq[Just(u),Nothing[Nat]()]=trans(sym(own),trans(cong(raw_owner,eq),fresh))
                    return impossible(contradiction)
