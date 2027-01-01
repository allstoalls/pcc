"""Only a winning private cache candidate gains immortality and visibility."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both
from pcc.proof.memory import Memory,Cell,At,put
from pcc.proof.private_class_cache_source import Outcome,End,commit,visible,private_listed,private_tracked,private_immortal
from pcc.proof.gc_immortal_header_shadow import Mirror,same_update
from pcc.proof.gc_immortal_shadow_transition import include,widen


def owners(result:Outcome)->Nat:
    match result:
        case End(_,_,_,cache,release):return cache+release


def local_credit(bound:Bool,allocated:Bool)->Eq[owners(commit(bound,allocated)),1]:
    match bound,allocated:
        case True,_:return Refl()
        case False,True:return Refl()
        case False,False:return Refl()


def private_not_discoverable()->And[Eq[visible(private_listed(),private_tracked()),False],Eq[private_immortal(),False]]:
    return Both(Refl(),Refl())


def lost(allocated:Bool)->Eq[commit(True,allocated),End(False,False,False,0,1)]:
    return Refl()


def no_room()->Eq[commit(False,False),End(False,False,False,0,1)]:
    return Refl()


def won()->Eq[commit(False,True),End(True,False,True,1,0)]:
    return Refl()


def next_roster(immortal:Fn[Nat,Bool],q:Nat,win:Bool)->Fn[Nat,Bool]:
    return include(immortal,q) if win else immortal


def next_memory(m:Memory,q:Nat,flag:Cell,win:Bool)->Memory:
    return put(m,At(q,12),0,flag) if win else m


def publish_representation(immortal:Fn[Nat,Bool],real:Memory,ghost:Memory,q:Nat,flag:Cell,win:Bool,
        before:Mirror[immortal,real,ghost])->Mirror[
        next_roster(immortal,q,win),next_memory(real,q,flag,win),next_memory(ghost,q,flag,win)]:
    match win:
        case False:return before
        case True:return widen(immortal,put(real,At(q,12),0,flag),put(ghost,At(q,12),0,flag),q,
            same_update(immortal,real,ghost,q,12,flag,before))
