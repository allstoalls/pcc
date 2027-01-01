"""Rejected exact registration cannot release caller-supplied storage."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,nonneg
from pcc.proof.prelude import And,Both,Eq,Refl
from pcc.proof.memory import Memory,Done,Null
from pcc.proof.allocator_hash_probe_source import Probe,Vacancy
from pcc.proof.managed_pointer_insert import failed_growth_does_not_insert
from pcc.proof.managed_pointer_insert_source import admission,final_word,final_count
from pcc.proof.gc_external_admission_source import external_reject,static_publish_allowed

def initial_table_failure(m:Memory,read:Fn[Nat,Nat],key:Nat,q:Nat,count:Nat,initial:Probe,after:Probe)->And[
        Eq[external_reject(m,0-nonneg(1)),Done(m,Null())],
        And[Eq[final_word(read,admission(True,False,initial,False,False,after),key,q),read(q)],
            Eq[final_count(count,admission(True,False,initial,False,False,after)),count]]]:
    return Both(Refl(),Both(Refl(),Refl()))

def growth_failure(m:Memory,read:Fn[Nat,Nat],key:Nat,q:Nat,count:Nat,slot:Nat,after:Probe)->And[
        Eq[external_reject(m,0-nonneg(1)),Done(m,Null())],
        And[Eq[final_word(read,admission(True,True,Vacancy(slot),True,False,after),key,q),read(q)],
            Eq[final_count(count,admission(True,True,Vacancy(slot),True,False,after)),count]]]:
    return Both(Refl(),failed_growth_does_not_insert(slot,after,read,key,q,count))

def static_rejection_not_published()->Eq[static_publish_allowed(0-nonneg(1)),False]:
    return Refl()

def static_duplicate_is_admitted()->Eq[static_publish_allowed(nonneg(0)),True]:
    return Refl()
