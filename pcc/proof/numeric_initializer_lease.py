"""Re-admit a numeric initializer after arbitrary allocator code returns."""
from __future__ import annotations
from pcc.proof.numeric_initializer_lease_source import S,acquire,writer,lookup,retain,unlock,ready_to_invoke
from pcc.proof.counts_word import Words,Off,More,after
from pcc.proof.prelude import Eq,Just,Nothing,Refl
from pcc.proof.runtime import Nat,Bool,suc,rewrite
from pcc.proof.arithmetic import nat_eq_refl


def allocator_can_retire_solo_admission()->Eq[
        after(after(Words(True,True,True,True,True),Off()),More()),
        Words(False,True,True,True,False)]:
    return Refl()

def fresh_shared_admission(t:Nat)->Eq[acquire(False,t),S(False,True,t,0,0)]:
    return Refl()

def sole_path_needs_no_lease(t:Nat)->Eq[acquire(True,t),S(True,False,t,0,0)]:
    return Refl()

def shared_writer_cannot_replace_between_lookup_and_retain(t:Nat,new:Nat)->Eq[
        writer(S(False,True,t,t,0),new),S(False,True,t,t,0)]:
    return Refl()

def sole_writer_not_concurrent(t:Nat,new:Nat)->Eq[
        writer(S(True,False,t,t,0),new),S(True,False,t,t,0)]:
    return Refl()

def shared_lookup_under_lease(t:Nat)->Eq[lookup(acquire(False,t)),Just(S(False,True,t,t,0))]:
    return Refl()

def unguarded_shared_lookup_refused(t:Nat)->Eq[lookup(S(False,False,t,0,0)),Nothing()]:
    return Refl()

def missing_lookup_owns_nothing(t:Nat)->Eq[retain(S(False,True,t,t,0),False),Just(S(False,True,t,t,0))]:
    return Refl()

def retain_selected_positive(t:Nat)->Eq[retain(S(False,True,suc(t),suc(t),0),True),Just(S(False,True,suc(t),suc(t),suc(t)))]:
    return rewrite(nat_eq_refl(t),Refl())

def after_unlock_writer_cannot_take_the_readers_owner(t:Nat,new:Nat)->Eq[
        writer(unlock(S(False,True,suc(t),suc(t),suc(t))),new),
        S(False,False,new,suc(t),suc(t))]:
    return Refl()

def no_invocation_under_graph_lease(t:Nat)->Eq[ready_to_invoke(S(False,True,suc(t),suc(t),suc(t))),False]:
    return Refl()

def owned_method_after_unlock_is_ready(t:Nat,new:Nat)->Eq[
        ready_to_invoke(S(False,False,new,suc(t),suc(t))),True]:
    return Refl()
