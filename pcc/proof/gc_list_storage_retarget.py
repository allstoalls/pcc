"""Allocation-inventory effect of successful raw backing replacement."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,nonneg,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,Maybe,Just,Nothing,Empty,cong,sym,trans
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collector_refinement import differ
from pcc.proof.gc_list_storage_identity import Storage,Inline,External,list_owner,block_of,Backing,InlineBacking,ExternalBacking,publish,published_backing,preserve_other,backing_disjoint


def retire_buffer(raw_owner:Fn[Nat,Maybe[Nat]],s:Storage)->Fn[Nat,Maybe[Nat]]:
    match s:
        case Inline(_):return raw_owner
        case External(_,old):return lambda b:Nothing() if b==old else raw_owner(b)


def retarget(raw_owner:Fn[Nat,Maybe[Nat]],s:Storage,new:Nat)->Fn[Nat,Maybe[Nat]]:
    return retire_buffer(publish(raw_owner,list_owner(s),new),s)


def contradict_owner(raw_owner:Fn[Nat,Maybe[Nat]],old:Nat,new:Nat,owner:Nat,
        owned:Eq[raw_owner(old),Just(owner)],fresh:Eq[raw_owner(new),Nothing()],eq:Eq[new,old])->Empty:
    bad:Eq[Nothing[Nat](),Just(owner)]=trans(sym(fresh),trans(cong(raw_owner,eq),owned))
    return impossible(bad)


def fresh_not_old(raw_owner:Fn[Nat,Maybe[Nat]],old:Nat,new:Nat,owner:Nat,
        owned:Eq[raw_owner(old),Just(owner)],fresh:Eq[raw_owner(new),Nothing()])->Eq[new==old,False]:
    return differ(new,old,lambda eq:contradict_owner(raw_owner,old,new,owner,owned,fresh,eq))




def retargeted_owner(thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],s:Storage,old:Backing[thing,raw_owner,s],
        new:Nat,raw:Eq[thing(new),False],fresh:Eq[raw_owner(new),Nothing()])->Backing[
            thing,retarget(raw_owner,s,new),External(list_owner(s),new)]:
    match s,old:
        case Inline(owner),InlineBacking(_):return published_backing(thing,raw_owner,s,old,new,raw,fresh)
        case External(owner,buf),ExternalBacking(live,_,owns):
            diff=fresh_not_old(raw_owner,buf,new,owner,owns,fresh)
            return ExternalBacking(live,raw,rewrite(diff,rewrite(nat_eq_refl(new),Refl())))


def retired_external(raw_owner:Fn[Nat,Maybe[Nat]],owner:Nat,old:Nat,new:Nat)->Eq[
        retarget(raw_owner,External(owner,old),new)(old),Nothing[Nat]()]:
    return rewrite(nat_eq_refl(old),Refl())


def other_after_retarget(thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],s:Storage,other:Storage,
        left:Backing[thing,raw_owner,s],right:Backing[thing,raw_owner,other],
        different:Eq[list_owner(other)==list_owner(s),False],new:Nat,fresh:Eq[raw_owner(new),Nothing()])->Backing[
            thing,retarget(raw_owner,s,new),other]:
    match s,other,right:
        case Inline(owner),_,_:
            return preserve_other(thing,raw_owner,other,right,owner,new,fresh)
        case External(owner,old),Inline(u),InlineBacking(live):
            return InlineBacking(live)
        case External(owner,old),External(u,p),ExternalBacking(live,raw,owns):
            apart=backing_disjoint(thing,raw_owner,other,s,right,left,different)
            update=preserve_other(thing,raw_owner,other,right,owner,new,fresh)
            match update:
                case ExternalBacking(_,_,kept):
                    return ExternalBacking(live,raw,rewrite(apart,kept))
