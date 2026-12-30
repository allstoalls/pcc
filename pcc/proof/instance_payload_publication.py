"""Same-stripe publication and no loss of counted ownership at replacement."""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat, rewrite, linear, impossible
from pcc.proof.prelude import And, Both, Eq, Refl, trans
from pcc.proof.instance_payload_publication_source import (
    writer_route, uses_stripe, units, total, prepared_new, published_new, mode_after,
    before_old, displaced_old, finished_old, prepared_alias, finished_alias,
)
from pcc.proof.counts_word import Words, stands
from pcc.proof.gc_scan_boundary_source import route, takes_stripe
from pcc.proof.gc_scan_boundary import successful_concurrent_visit,user_class_stripe
from pcc.proof.gc_private_scan_source import requires_stop
from pcc.proof.lone_transaction import takes_unless_alone
from pcc.proof.lone_transaction_source import takes

def no_sole_shortcut_with_other_thread(counted:Bool,quiet:Bool,unchecked:Bool,word:Bool,
        established:Eq[stands(Words(False,counted,quiet,unchecked,word)),True])->Eq[word,False]:
    match word:
        case True:
            return impossible(established)
        case False:
            return Refl()

def worker_writer_uses_stripe(shortcut:Bool,fast:Bool)->Eq[uses_stripe(writer_route(False,shortcut,True,fast)),True]:
    return Refl()

def ordinary_instance_same_stripe(shortcut:Bool,fast:Bool)->And[
        Eq[uses_stripe(writer_route(False,shortcut,True,fast)),True],
        Eq[takes_stripe(route(11,False,False,True,True,1)),True]]:
    return Both(worker_writer_uses_stripe(shortcut,fast),Refl())

def dynamic_instance_same_stripe(tag:Nat,shortcut:Bool,fast:Bool,
        within:Eq[104<=tag,True],admissible:Eq[requires_stop(tag,False,False),False])->And[
        Eq[uses_stripe(writer_route(False,shortcut,True,fast)),True],
        Eq[takes_stripe(route(tag,False,False,True,True,1)),True]]:
    read=successful_concurrent_visit(tag,False,False,admissible).right.left
    return Both(worker_writer_uses_stripe(shortcut,fast),trans(read,user_class_stripe(tag,within)))

def actual_stripe_not_elided()->Eq[takes(False),True]:
    return takes_unless_alone(False).left

def retained_owner_transferred(outside:Nat,new:Bool)->Eq[
        prepared_new(outside,new),published_new(outside,new)]:
    return linear()

def displaced_owner_preserved(outside:Nat,old:Bool)->Eq[
        before_old(outside,old),displaced_old(outside,old)]:
    return linear()

def displaced_owner_released_once(outside:Nat,old:Bool)->Eq[
        finished_old(outside)+units(old),displaced_old(outside,old)]:
    return linear()

def identical_owner_retain_and_release(outside:Nat)->And[
        Eq[prepared_alias(outside),finished_alias(outside)+1],
        Eq[finished_alias(outside),before_old(outside,True)]]:
    return Both(linear(),Refl())

def mode_never_reverts(frozen:Bool,probe:Bool)->Eq[mode_after(frozen,probe,True),True]:
    match frozen:
        case True:
            return Refl()
        case False:
            match probe:
                case True:
                    return Refl()
                case False:
                    return Refl()

def frozen_mode_preserved(mode:Bool,probe:Bool)->Eq[mode_after(True,probe,mode),mode]:
    return Refl()
