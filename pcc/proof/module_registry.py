"""One winner for registry cache and exact-name namespace publication."""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat,linear
from pcc.proof.prelude import And,Both,Eq,Refl
from pcc.proof.collector_refinement import differ
from pcc.proof.module_registry_source import (
    choose,cache_next,transfer_cache,local_after_publish,published_owner,
    losing_drop,retained_result,borrowed_result,rooted_retry_matches,insert_allowed,
)

def cache_keep(old:Nat,candidate:Nat,registered:Bool)->And[
    Eq[cache_next(True,registered,old,candidate),old],
    Eq[transfer_cache(True,registered),False]]:
    return Both(Refl(),Refl())

def register_before_first(old:Nat,candidate:Nat)->And[
    Eq[cache_next(False,True,old,candidate),candidate],
    Eq[transfer_cache(False,True),True]]:
    return Both(Refl(),Refl())

def no_publication_if_unregistered(old:Nat,candidate:Nat)->And[
    Eq[cache_next(False,False,old,candidate),0],
    Eq[transfer_cache(False,False),False]]:
    return Both(Refl(),Refl())

def transfer_one_owner(transferred:Bool)->Eq[
    local_after_publish(transferred)+published_owner(transferred),1]:
    match transferred:
        case True:
            return Refl()
        case False:
            return Refl()

def winner_not_dropped()->And[Eq[losing_drop(True),0],Eq[published_owner(True),1]]:
    return Both(Refl(),Refl())

def loser_dropped()->And[Eq[losing_drop(False),1],Eq[published_owner(False),0]]:
    return Both(Refl(),Refl())

def namespace_first(old:Nat,candidate:Nat)->Eq[choose(False,old,candidate),candidate]:
    return Refl()

def namespace_already_present(old:Nat,candidate:Nat)->Eq[choose(True,old,candidate),old]:
    return Refl()

def second_caller_uses_first(old:Nat,first:Nat,second:Nat)->Eq[
    choose(True,choose(False,old,first),second),first]:
    return Refl()

def drop_temporary_keep_permanent(outside:Nat)->Eq[
    retained_result(outside),borrowed_result(outside)+1]:
    return linear()

def present_entry_never_replaced(tables:Bool,same_used:Bool,free:Bool)->Eq[
    insert_allowed(True,tables,same_used,free),False]:
    return Refl()

def stale_insert_retries(tables:Bool,free:Bool)->Eq[
    insert_allowed(False,tables,False,free),False]:
    match tables:
        case True:
            return Refl()
        case False:
            return Refl()

def used_increment_excludes_stale_snapshot(used:Nat)->Eq[rooted_retry_matches(used,used+1),False]:
    return differ(used,used+1,lambda eq:linear(eq))

def cached_name_winner_stable(first:Nat,second:Nat)->Eq[choose(True,first,second),first]:
    return Refl()
