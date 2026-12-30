"""A finalizer borrows and owns its selected method before allowing a writer."""
from __future__ import annotations
from pcc.proof.finalizer_method_owner_source import H,O,mark,revive,finish_header,begin,claim,class_replace,unlock,can_invoke,method_credits,release_method,release_self
from pcc.proof.prelude import Eq,Just,Nothing,Refl,And,Both
from pcc.proof.runtime import Bool,Nat


def finalized_is_not_claimed_again(managed:Bool)->Eq[begin(managed,True),Nothing()]:
    return Refl()

def writer_cannot_remove_before_retain()->Eq[class_replace(O(True,True,True,False,False,False)),O(True,True,True,False,False,False)]:
    return Refl()

def managed_claim_holds_both_owners()->Eq[claim(O(True,True,True,False,False,False)),Just(O(True,True,True,True,True,True))]:
    return Refl()

def raw_claim_takes_no_method_credit()->Eq[claim(O(True,False,False,False,False,False)),Just(O(True,False,False,False,True,True))]:
    return Refl()

def no_borrowed_method_claim_without_lease()->Eq[claim(O(False,True,True,False,False,False)),Nothing()]:
    return Refl()

def not_ready_until_unlock()->Eq[can_invoke(O(True,True,True,True,True,True)),False]:
    return Refl()

def class_removal_after_unlock_keeps_callback_alive()->And[
        Eq[method_credits(class_replace(unlock(O(True,True,True,True,True,True)))),1],
        Eq[can_invoke(class_replace(unlock(O(True,True,True,True,True,True)))),True]]:
    return Both(Refl(),Refl())

def raw_native_callback_has_no_method_credit()->And[
        Eq[method_credits(unlock(O(True,False,False,False,True,True))),0],
        Eq[can_invoke(unlock(O(True,False,False,False,True,True))),True]]:
    return Both(Refl(),Refl())

def marked_claim_cannot_repeat()->Eq[claim(O(True,True,True,True,True,True)),Nothing()]:
    return Refl()

def callback_cleanup_returns_only_temporary_owners()->Eq[
        release_self(release_method(class_replace(unlock(O(True,True,True,True,True,True))))),
        O(False,True,False,False,False,True)]:
    return Refl()

def claim_and_revive_preserve_unrelated_bits(f:Bool,d:Bool,other:Nat)->Eq[revive(mark(H(f,d,other))),H(True,False,other)]:
    return Refl()

def dead_terminal_restores_dying(other:Nat)->Eq[finish_header(H(True,False,other),True,False),H(True,True,other)]:
    return Refl()

def resurrection_keeps_dying_clear(other:Nat)->Eq[finish_header(H(True,False,other),True,True),H(True,False,other)]:
    return Refl()
