"""Count conservation for public tuple replacement, including alias and rejection."""
from __future__ import annotations
from pcc.proof.gc_tuple_replacement_source import replace_distinct,replace_alias,fill_empty,reject
from pcc.proof.gc_private_scan_source import stopped_request
from pcc.proof.runtime import Nat,Bool,suc
from pcc.proof.prelude import Both,Eq,Refl,And


def replacement_distinct(old_extra:Nat,new_extra:Nat)->Eq[
        replace_distinct(suc(old_extra),suc(new_extra)),Both(old_extra,suc(new_extra))]:
    return Refl()


def replacement_alias(extra:Nat)->Eq[replace_alias(suc(suc(extra))),suc(extra)]:
    return Refl()


def empty_publication(extra:Nat)->Eq[fill_empty(suc(extra)),suc(extra)]:
    return Refl()


def rejected_steal(old:Nat,new_extra:Nat)->Eq[reject(old,suc(new_extra)),Both(old,new_extra)]:
    return Refl()


def replacement_requires_stop(flag:Bool)->Eq[stopped_request(7,flag,False,True,True),True]:
    return Refl()

# At the publication boundary the displaced raw pointer is still counted
# as a temporary owner, no longer an edge. Its release may enter arbitrary
# callbacks; both before and after that release Sound is preserved.
from pcc.proof.heap_safety import (Heap,Sound,Take,Link,Release,perform,
    take_good,link_good,release_good,raised,lowered,lower)
from pcc.proof.collection import Ref,Member,tally,tally_hit
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.runtime import rewrite


def published(h:Heap,t:Nat,old:Nat,new:Nat)->Heap:
    return perform(perform(h,Take(t,old)),Link(t,new))


def publication_sound(h:Heap,t:Nat,old:Nat,new:Nat,good:Sound[h],
        edge:Member[Ref(t,old),h.edges],tl:Eq[h.live(t),True],nl:Eq[h.live(new),True])->Sound[published(h,t,old,new)]:
    return link_good(perform(h,Take(t,old)),t,new,take_good(h,t,old,good,edge),tl,nl)


def release_displaced(h:Heap,t:Nat,old:Nat,new:Nat)->Heap:
    return perform(published(h,t,old,new),Release(old))


def retained_displaced(h:Heap,t:Nat,old:Nat,new:Nat)->Eq[1<=published(h,t,old,new).owners(old),True]:
    return tally_hit(old==old,h.owners(old),nat_eq_refl(old))


def released_sound(h:Heap,t:Nat,old:Nat,new:Nat,good:Sound[h],
        edge:Member[Ref(t,old),h.edges],tl:Eq[h.live(t),True],nl:Eq[h.live(new),True])->Sound[release_displaced(h,t,old,new)]:
    return release_good(published(h,t,old,new),old,publication_sound(h,t,old,new,good,edge,tl,nl),retained_displaced(h,t,old,new))


def take_release_count(hit:Bool,n:Nat)->Eq[lower(hit,tally(hit,n)),n]:
    match hit:
        case True:
            return Refl()
        case False:
            return Refl()


def original_external_owners(h:Heap,t:Nat,old:Nat,new:Nat,x:Nat)->Eq[release_displaced(h,t,old,new).owners(x),h.owners(x)]:
    return take_release_count(old==x,h.owners(x))


def public_replacement_sound(h:Heap,t:Nat,old:Nat,new:Nat,good:Sound[h],
        edge:Member[Ref(t,old),h.edges],tl:Eq[h.live(t),True],nl:Eq[h.live(new),True],
        caller:Eq[1<=h.owners(new),True])->Sound[perform(release_displaced(h,t,old,new),Release(new))]:
    return release_good(release_displaced(h,t,old,new),new,released_sound(h,t,old,new,good,edge,tl,nl),
                        rewrite(original_external_owners(h,t,old,new,new),caller))
