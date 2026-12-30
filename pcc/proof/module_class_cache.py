"""One stable class identity and balanced unpublished-owner retirement."""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat
from pcc.proof.prelude import And,Both,Eq,Refl
from pcc.proof.module_class_cache_source import (
    selected,cache_owner,retired_owner,candidate_immortal,local_owner_after,published_after,
)

def first(old:Nat,candidate:Nat)->Eq[selected(False,old,candidate),candidate]:
    return Refl()

def second(old:Nat,first:Nat,second:Nat)->Eq[selected(True,selected(False,old,first),second),first]:
    return Refl()

def later(old:Nat,candidate:Nat)->Eq[selected(True,old,candidate),old]:
    return Refl()

def one_owner(won:Bool)->Eq[cache_owner(won)+retired_owner(won),1]:
    match won:
        case True:
            return Refl()
        case False:
            return Refl()

def winner()->And[Eq[candidate_immortal(True),True],Eq[cache_owner(True),1]]:
    return Both(Refl(),Refl())

def loser()->And[Eq[candidate_immortal(False),False],Eq[retired_owner(False),1]]:
    return Both(Refl(),Refl())

def no_local_owner(won:Bool)->Eq[local_owner_after(won),0]:
    return Refl()

def no_incomplete_publication()->Eq[published_after(False,False),False]:
    return Refl()

def completed_publication()->Eq[published_after(False,True),True]:
    return Refl()

def never_reset(complete:Bool)->Eq[published_after(True,complete),True]:
    return Refl()
